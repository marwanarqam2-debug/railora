"""Crew payroll: versioned role rates, payslips from rostered duties.

Pay is derived from the roster, never typed in: a payslip prices every
duty the member worked in the period at the rate in force on the duty
date. Minutes beyond forty hours in an ISO week earn the overtime
percentage of the hourly rate; the split is computed per duty in
chronological order so a duty straddling the threshold is part base,
part overtime. Rates are versioned by effective date and never edited
in place, so regenerating an old draft after a pay rise still prices
old duties at the old rate. A payslip moves draft -> approved -> paid,
approved by someone other than its generator; only drafts regenerate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import crew, records, values
from railora.errors import ConflictError, StateError
from railora.records import get_one
from railora.store import Store, utc_now_iso

PAYSLIP_STATUSES = ("draft", "approved", "paid", "void")
BASE_WEEKLY_MIN = 40 * 60


@dataclass(frozen=True)
class PayRate(records.Record):
    id: int
    role: str
    hourly_cents: int
    overtime_percent: int
    effective_from: str
    created_by: str

    presentation_drop = ("id", "hourly_cents")

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(hourly=self.hourly_cents)


@dataclass(frozen=True)
class Payslip(records.Record):
    id: int
    crew_code: str
    role: str
    period_start: str
    period_end: str
    status: str
    duty_minutes: int
    overtime_minutes: int
    gross_cents: int
    generated_by: str
    approved_by: str | None
    paid_by: str | None

    presentation_drop = ("id", "gross_cents")

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(gross=self.gross_cents)


_rate_from_row = records.row_factory(PayRate)
_payslip_from_row = records.row_factory(Payslip)


def add_rate(
    store: Store,
    actor: str | None,
    role: str,
    *,
    hourly_cents: int,
    overtime_percent: int = 150,
    effective_from: str,
) -> PayRate:
    """Add a versioned hourly rate for a crew role from a date."""
    chosen_role = values.require_choice(role, crew.CREW_ROLES, field="role")
    hourly = values.require_int_range(hourly_cents, field="hourly_cents", minimum=1, maximum=10**9)
    overtime = values.require_int_range(
        overtime_percent, field="overtime_percent", minimum=100, maximum=400
    )
    effective = values.parse_date(effective_from, field="effective date")
    with store.mutation(actor) as who:
        clash = store.fetchone(
            "SELECT id FROM crew_pay_rates WHERE role = ? AND effective_from = ?",
            (chosen_role, effective.isoformat()),
        )
        if clash is not None:
            raise ConflictError(
                f"a {chosen_role} rate already takes effect on {effective}",
                code="pay_rate_exists",
            )
        rate_id = store.insert_id(
            "INSERT INTO crew_pay_rates(role, hourly_cents, overtime_percent, "
            "effective_from, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (chosen_role, hourly, overtime, effective.isoformat(), who, utc_now_iso()),
        )
        store.audit(
            who,
            "crew.pay_rate_add",
            "crew_role",
            chosen_role,
            f"{values.format_money(hourly)}/h from {effective}",
        )
    return get_one(
        store, "SELECT * FROM crew_pay_rates WHERE id = ?", rate_id, _rate_from_row, "pay rate"
    )


def list_rates(store: Store, *, role: str | None = None) -> list[PayRate]:
    wanted = values.require_choice(role, crew.CREW_ROLES, field="role") if role else None
    return store.query(
        "SELECT * FROM crew_pay_rates WHERE (? IS NULL OR role = ?) ORDER BY role, effective_from",
        (wanted, wanted),
        _rate_from_row,
    )


def rate_on(store: Store, role: str, day: date) -> PayRate:
    """The rate in force for a role on a date, or a typed refusal."""
    row = store.fetchone(
        "SELECT * FROM crew_pay_rates WHERE role = ? AND effective_from <= ? "
        "ORDER BY effective_from DESC LIMIT 1",
        (role, day.isoformat()),
    )
    if row is None:
        raise ConflictError(f"no {role} pay rate is in force on {day}", code="pay_rate_missing")
    return _rate_from_row(row)


def get_payslip(store: Store, payslip_id: int) -> Payslip:
    return get_one(
        store, "SELECT * FROM crew_payslips WHERE id = ?", payslip_id, _payslip_from_row, "payslip"
    )


def _minutes_cents(hourly_cents: int, minutes: int) -> int:
    """Price minutes at an hourly rate, rounding half up to a cent."""
    return (hourly_cents * minutes + 30) // 60


def _priced_duties(
    store: Store, member: crew.CrewMember, start: date, end: date
) -> list[dict[str, object]]:
    """Duty lines with base/overtime split, chronological per ISO week."""
    duties = sorted(
        (
            (service, window)
            for service, window in crew.duties_for(store, member)
            if start.isoformat() <= service.service_date <= end.isoformat()
        ),
        key=lambda item: item[1][0],
    )
    weekly_seen: dict[tuple[int, int], int] = {}
    lines: list[dict[str, object]] = []
    for service, window in duties:
        minutes = window[1] - window[0]
        day = date.fromisoformat(service.service_date)
        week = crew.week_key(day)
        seen = weekly_seen.get(week, 0)
        base_minutes = max(min(BASE_WEEKLY_MIN - seen, minutes), 0)
        overtime_minutes = minutes - base_minutes
        weekly_seen[week] = seen + minutes
        rate = rate_on(store, member.role, day)
        base_cents = _minutes_cents(rate.hourly_cents, base_minutes)
        overtime_hourly = values.percent_of(rate.hourly_cents, rate.overtime_percent)
        overtime_cents = _minutes_cents(overtime_hourly, overtime_minutes)
        lines.append(
            {
                "service": service.code,
                "date": service.service_date,
                "minutes": minutes,
                "base_minutes": base_minutes,
                "overtime_minutes": overtime_minutes,
                "hourly_cents": rate.hourly_cents,
                "overtime_percent": rate.overtime_percent,
                "amount_cents": base_cents + overtime_cents,
            }
        )
    return lines


def generate_payslip(
    store: Store, actor: str | None, crew_code: str, period_start: str, period_end: str
) -> Payslip:
    """Generate or regenerate the draft payslip for one crew period."""
    start, end = values.parse_date_range(period_start, period_end, max_days=92)
    with store.mutation(actor) as who:
        member = crew.get_member(store, crew_code)
        lines = _priced_duties(store, member, start, end)
        if not lines:
            raise ConflictError(
                f"{member.code} worked no duties {start} to {end}", code="payslip_no_duties"
            )
        existing = store.fetchone(
            "SELECT id, status FROM crew_payslips WHERE crew_code = ? "
            "AND period_start = ? AND period_end = ?",
            (member.code, start.isoformat(), end.isoformat()),
        )
        if existing is not None and existing["status"] != "draft":
            raise StateError(
                f"payslip {existing['id']} is {existing['status']}; it cannot regenerate",
                code="payslip_not_draft",
            )
        duty_minutes = sum(records.as_int(line["minutes"]) for line in lines)
        overtime_minutes = sum(records.as_int(line["overtime_minutes"]) for line in lines)
        gross = sum(records.as_int(line["amount_cents"]) for line in lines)
        if existing is None:
            payslip_id = store.insert_id(
                "INSERT INTO crew_payslips(crew_code, role, period_start, period_end, "
                "status, duty_minutes, overtime_minutes, gross_cents, generated_by, "
                "generated_at) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?)",
                (
                    member.code,
                    member.role,
                    start.isoformat(),
                    end.isoformat(),
                    duty_minutes,
                    overtime_minutes,
                    gross,
                    who,
                    utc_now_iso(),
                ),
            )
        else:
            payslip_id = int(existing["id"])
            store.execute(
                "UPDATE crew_payslips SET duty_minutes = ?, overtime_minutes = ?, "
                "gross_cents = ?, generated_by = ?, generated_at = ? WHERE id = ?",
                (duty_minutes, overtime_minutes, gross, who, utc_now_iso(), payslip_id),
            )
            store.execute("DELETE FROM crew_payslip_lines WHERE payslip_id = ?", (payslip_id,))
        for line in lines:
            store.execute(
                "INSERT INTO crew_payslip_lines(payslip_id, service_code, service_date, "
                "minutes, base_minutes, overtime_minutes, hourly_cents, "
                "overtime_percent, amount_cents) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    payslip_id,
                    line["service"],
                    line["date"],
                    line["minutes"],
                    line["base_minutes"],
                    line["overtime_minutes"],
                    line["hourly_cents"],
                    line["overtime_percent"],
                    line["amount_cents"],
                ),
            )
        store.audit(
            who,
            "crew.payslip_generate",
            "crew_member",
            member.code,
            f"{start}..{end} {values.format_money(gross)}",
        )
    return get_payslip(store, payslip_id)


def _transition_payslip(store: Store, actor: str | None, payslip_id: int, target: str) -> Payslip:
    with store.mutation(actor) as who:
        slip = get_payslip(store, payslip_id)
        allowed = {"approved": "draft", "paid": "approved", "void": "draft"}
        if slip.status != allowed[target]:
            raise StateError(
                f"a {slip.status} payslip cannot become {target}", code="payslip_bad_transition"
            )
        if target == "approved" and who == slip.generated_by:
            raise ConflictError(
                "the generator cannot approve their own payslip",
                code="segregation_of_duties",
            )
        updates = {
            "approved": "UPDATE crew_payslips SET status = 'approved', approved_by = ? "
            "WHERE id = ?",
            "paid": "UPDATE crew_payslips SET status = 'paid', paid_by = ? WHERE id = ?",
            "void": "UPDATE crew_payslips SET status = 'void', voided_by = ? WHERE id = ?",
        }
        store.execute(updates[target], (who, slip.id))
        store.audit(
            who,
            f"crew.payslip_{target}",
            "crew_member",
            slip.crew_code,
            values.format_money(slip.gross_cents),
        )
    return get_payslip(store, payslip_id)


def approve_payslip(store: Store, actor: str | None, payslip_id: int) -> Payslip:
    return _transition_payslip(store, actor, payslip_id, "approved")


def pay_payslip(store: Store, actor: str | None, payslip_id: int) -> Payslip:
    return _transition_payslip(store, actor, payslip_id, "paid")


def void_payslip(store: Store, actor: str | None, payslip_id: int) -> Payslip:
    return _transition_payslip(store, actor, payslip_id, "void")


def payslip_detail(store: Store, payslip_id: int) -> dict[str, object]:
    slip = get_payslip(store, payslip_id)
    rows = store.fetchall(
        "SELECT service_code AS service, service_date AS date, minutes, base_minutes, "
        "overtime_minutes, hourly_cents, overtime_percent, amount_cents "
        "FROM crew_payslip_lines WHERE payslip_id = ? ORDER BY service_date, service_code",
        (slip.id,),
    )
    return {**slip.to_dict(), "lines": [dict(row) for row in rows]}


def list_payslips(
    store: Store, *, crew_code: str | None = None, status: str | None = None
) -> list[Payslip]:
    wanted = values.require_choice(status, PAYSLIP_STATUSES, field="status") if status else None
    return store.query(
        "SELECT * FROM crew_payslips WHERE (? IS NULL OR crew_code = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY period_start, crew_code",
        (crew_code, crew_code, wanted, wanted),
        _payslip_from_row,
    )


def payroll_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Payslips starting in a range by role and status, with gross totals."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    slips = [
        slip
        for slip in list_payslips(store)
        if start.isoformat() <= slip.period_start <= end.isoformat()
    ]
    groups: dict[tuple[str, str], dict[str, object]] = {}
    for slip in slips:
        key = (slip.role, slip.status)
        group = groups.setdefault(
            key,
            {
                "role": slip.role,
                "status": slip.status,
                "payslips": 0,
                "duty_minutes": 0,
                "overtime_minutes": 0,
                "gross_cents": 0,
            },
        )
        group["payslips"] = records.as_int(group["payslips"]) + 1
        group["duty_minutes"] = records.as_int(group["duty_minutes"]) + slip.duty_minutes
        group["overtime_minutes"] = (
            records.as_int(group["overtime_minutes"]) + slip.overtime_minutes
        )
        group["gross_cents"] = records.as_int(group["gross_cents"]) + slip.gross_cents
    return {
        **values.range_fields(start, end),
        "groups": [groups[key] for key in sorted(groups)],
        "payslips": len(slips),
        "gross_cents": sum(slip.gross_cents for slip in slips),
        "paid_cents": sum(slip.gross_cents for slip in slips if slip.status == "paid"),
        "partial": any(slip.status in ("draft", "approved") for slip in slips),
    }

"""Penalty fares for travelling without a valid ticket.

A penalty notice is priced from the leg the passenger actually travelled:
the fare for that leg, multiplied per reason, with a published floor so
short hops are not cheaper to evade than to pay for. The amount is frozen
at issue. The passenger has fourteen days to appeal; an appeal is decided
by someone other than the issuer, and upholding it extends the payment
deadline. Paying after the due date adds a fifty-percent late fee, frozen
at payment, and a large payment needs a second person at the till -- the
same segregation of duties as large refunds, run in reverse.

Notices are attributed to the service date in revenue, like tickets, so a
day's commercial picture includes the penalties it generated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, tickets, timetable
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.records import get_one
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    parse_date,
    parse_date_range,
    percent_of,
    require_choice,
    require_text,
)

# reason -> (floor cents, multiple of the leg fare), the greater applies.
PENALTY_RULES: dict[str, tuple[int, int]] = {
    "no_ticket": (2000, 2),
    "invalid_ticket": (2000, 2),
    "expired_pass": (1500, 2),
    "wrong_class": (1000, 1),
    "overstay": (1000, 1),
}
PENALTY_REASONS = tuple(PENALTY_RULES)
PENALTY_STATUSES = ("issued", "appealed", "upheld", "cancelled", "paid")
_TRANSITIONS: Transitions = {
    "issued": ("appealed", "paid"),
    "appealed": ("upheld", "cancelled"),
    "upheld": ("paid",),
    "cancelled": (),
    "paid": (),
}
APPEAL_WINDOW_DAYS = 14
PAYMENT_WINDOW_DAYS = 21
UPHELD_EXTENSION_DAYS = 14
LATE_FEE_PERCENT = 50


def penalty_amount_cents(reason: str, fare_cents: int) -> int:
    """Published penalty for a reason: floor or fare multiple, greater wins."""
    floor, multiple = PENALTY_RULES[reason]
    return max(floor, fare_cents * multiple)


@dataclass(frozen=True)
class PenaltyNotice(records.Record):
    id: int
    reference: str
    service_code: str
    service_date: str
    station_code: str
    fare_code: str
    origin_code: str
    destination_code: str
    travel_class: str
    reason: str
    passenger_name: str
    fare_cents: int
    amount_cents: int
    late_fee_cents: int
    status: str
    issued_on: str
    due_on: str
    issued_by: str
    appeal_reason: str | None = None
    appealed_on: str | None = None
    decided_by: str | None = None
    decided_on: str | None = None
    decision_note: str | None = None
    paid_by: str | None = None
    paid_on: str | None = None

    @property
    def total_cents(self) -> int:
        """Amount payable: frozen penalty plus any frozen late fee."""
        return self.amount_cents + self.late_fee_cents

    presentation_drop = ("id", "fare_cents", "amount_cents", "late_fee_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "fare": format_money(self.fare_cents),
            "fare_cents": self.fare_cents,
            "amount": format_money(self.amount_cents),
            "amount_cents": self.amount_cents,
            "late_fee": format_money(self.late_fee_cents),
            "late_fee_cents": self.late_fee_cents,
            "total": format_money(self.total_cents),
            "total_cents": self.total_cents,
        }


_PENALTY_SELECT = (
    "SELECT p.*, s.code AS service_code, s.service_date AS service_date, "
    "f.code AS fare_code FROM penalty_notices p "
    "JOIN services s ON s.id = p.service_id "
    "JOIN fare_products f ON f.id = p.fare_id "
)
_from_row = records.row_factory(PenaltyNotice)


def get_notice(store: Store, reference: str) -> PenaltyNotice:
    return get_one(
        store,
        _PENALTY_SELECT + "WHERE p.reference = ?",
        reference.strip().upper(),
        _from_row,
        "penalty notice",
        "penalty_not_found",
    )


def _audit(store: Store, who: str, action: str, notice: PenaltyNotice, detail: str) -> None:
    store.audit(who, f"penalty.{action}", "penalty_notice", notice.reference, detail)


def issue_notice(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    fare_code: str,
    origin: str,
    destination: str,
    *,
    station: str,
    reason: str,
    passenger_name: str,
    travel_class: str = "standard",
    on_date: str | None = None,
) -> PenaltyNotice:
    chosen_reason = require_choice(reason, PENALTY_REASONS, field="reason")
    chosen_class = require_choice(travel_class, tickets.TRAVEL_CLASSES, field="class")
    passenger = require_text(passenger_name, field="passenger_name", max_length=120)
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        tickets.require_published_passenger(service, "penalty notices")
        fare = tickets.get_fare(store, fare_code)
        start, end = timetable.require_served_leg(store, service, origin, destination)
        caught_at = network.get_station(store, station)
        if caught_at.code not in {stop.station_code for stop in service.stops}:
            raise ConflictError(
                f"service {service.code} does not call at {caught_at.code}",
                code="penalty_station_not_served",
            )
        issued = (
            parse_date(on_date, field="issued date")
            if on_date
            else date.fromisoformat(service.service_date)
        )
        if issued.isoformat() < service.service_date:
            raise ConflictError(
                f"notice issued {issued} before the service date {service.service_date}",
                code="penalty_before_service",
            )
        live = store.scalar_int(
            "SELECT COUNT(*) AS n FROM penalty_notices WHERE service_id = ? "
            "AND passenger_name = ? AND reason = ? AND status NOT IN ('cancelled', 'paid')",
            (service.id, passenger, chosen_reason),
            "n",
        )
        if live:
            raise ConflictError(
                f"{passenger} already has a live {chosen_reason} notice on {service.code}",
                code="penalty_already_issued",
            )
        _zones, fare_cents = tickets.leg_price_cents(fare, start, end, chosen_class)
        amount = penalty_amount_cents(chosen_reason, fare_cents)
        reference = records.new_reference(store, "penalty_notices", "P")
        due = issued + timedelta(days=PAYMENT_WINDOW_DAYS)
        store.execute(
            "INSERT INTO penalty_notices(reference, service_id, station_code, fare_id, "
            "origin_code, destination_code, travel_class, reason, passenger_name, "
            "fare_cents, amount_cents, status, issued_on, due_on, issued_by, issued_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?, ?, ?)",
            (
                reference,
                service.id,
                caught_at.code,
                fare.id,
                start.code,
                end.code,
                chosen_class,
                chosen_reason,
                passenger,
                fare_cents,
                amount,
                issued.isoformat(),
                due.isoformat(),
                who,
                utc_now_iso(),
            ),
        )
        notice = get_notice(store, reference)
        _audit(store, who, "issue", notice, f"{chosen_reason} {format_money(amount)}")
    return get_notice(store, reference)


def appeal_notice(
    store: Store, actor: str | None, reference: str, *, reason: str, on_date: str
) -> PenaltyNotice:
    """Appeal inside the window; payment waits for the decision."""
    why = require_text(reason, field="appeal reason")
    day = parse_date(on_date, field="appeal date")
    with store.mutation(actor) as who:
        notice = get_notice(store, reference)
        require_transition(
            f"penalty notice {notice.reference}", notice.status, "appealed", _TRANSITIONS
        )
        deadline = date.fromisoformat(notice.issued_on) + timedelta(days=APPEAL_WINDOW_DAYS)
        if day > deadline:
            raise ConflictError(
                f"appeal window for {notice.reference} closed on {deadline.isoformat()}",
                code="penalty_appeal_closed",
            )
        if day.isoformat() < notice.issued_on:
            raise ConflictError(
                f"appeal date {day} is before the notice was issued {notice.issued_on}",
                code="penalty_appeal_before_issue",
            )
        store.execute(
            "UPDATE penalty_notices SET status = 'appealed', appeal_reason = ?, "
            "appealed_on = ? WHERE id = ?",
            (why, day.isoformat(), notice.id),
        )
        _audit(store, who, "appeal", notice, why)
    return get_notice(store, reference)


def decide_appeal(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    decision: str,
    on_date: str,
    note: str = "",
) -> PenaltyNotice:
    """Uphold or cancel an appealed notice; never the issuer deciding."""
    wanted = require_choice(decision, ("upheld", "cancelled"), field="decision")
    day = parse_date(on_date, field="decision date")
    with store.mutation(actor) as who:
        notice = get_notice(store, reference)
        require_transition(
            f"penalty notice {notice.reference}", notice.status, wanted, _TRANSITIONS
        )
        if who == notice.issued_by:
            raise ConflictError(
                "a penalty appeal must be decided by someone other than its issuer",
                code="segregation_of_duties",
            )
        due = notice.due_on
        if wanted == "upheld":
            extended = (day + timedelta(days=UPHELD_EXTENSION_DAYS)).isoformat()
            due = max(due, extended)
        store.execute(
            "UPDATE penalty_notices SET status = ?, due_on = ?, decided_by = ?, "
            "decided_on = ?, decision_note = ? WHERE id = ?",
            (wanted, due, who, day.isoformat(), note.strip(), notice.id),
        )
        _audit(store, who, wanted, notice, note.strip() or wanted)
    return get_notice(store, reference)


def pay_notice(store: Store, actor: str | None, reference: str, *, on_date: str) -> PenaltyNotice:
    """Pay an issued/upheld notice; late payment freezes the late fee."""
    day = parse_date(on_date, field="payment date")
    with store.mutation(actor) as who:
        notice = get_notice(store, reference)
        if notice.status not in ("issued", "upheld"):
            raise StateError(
                f"penalty notice {notice.reference} is {notice.status}, not payable",
                code="penalty_not_payable",
            )
        if day.isoformat() < notice.issued_on:
            raise ConflictError(
                f"payment date {day} is before the notice was issued {notice.issued_on}",
                code="penalty_pay_before_issue",
            )
        late_fee = (
            percent_of(notice.amount_cents, LATE_FEE_PERCENT)
            if day.isoformat() > notice.due_on
            else 0
        )
        tickets.require_second_person(notice.amount_cents + late_fee, who, notice.issued_by)
        store.execute(
            "UPDATE penalty_notices SET status = 'paid', late_fee_cents = ?, "
            "paid_by = ?, paid_on = ? WHERE id = ?",
            (late_fee, who, day.isoformat(), notice.id),
        )
        _audit(
            store,
            who,
            "pay",
            notice,
            format_money(notice.amount_cents + late_fee),
        )
    return get_notice(store, reference)


def list_notices(
    store: Store, *, status: str | None = None, service_code: str | None = None
) -> list[PenaltyNotice]:
    wanted = require_choice(status, PENALTY_STATUSES, field="status") if status else None
    return store.query(
        _PENALTY_SELECT
        + "WHERE (? IS NULL OR p.status = ?) AND (? IS NULL OR s.code = ?) ORDER BY p.id",
        (
            wanted,
            wanted,
            service_code.upper() if service_code else None,
            service_code.upper() if service_code else None,
        ),
        _from_row,
    )


def overdue_notices(store: Store, on_date: str) -> list[dict[str, object]]:
    """Unpaid notices past their due date, with the late fee they now carry."""
    day = parse_date(on_date, field="date")
    notices = store.query(
        _PENALTY_SELECT
        + "WHERE p.status IN ('issued', 'upheld') AND p.due_on < ? ORDER BY p.due_on, p.id",
        (day.isoformat(),),
        _from_row,
    )
    return [
        {
            **notice.to_dict(),
            "days_overdue": (day - date.fromisoformat(notice.due_on)).days,
            "late_fee_if_paid_cents": percent_of(notice.amount_cents, LATE_FEE_PERCENT),
        }
        for notice in notices
    ]


def penalty_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Notices by reason and status over a range, service-date attributed.

    Issued exposure, cancelled write-offs and paid cash (penalty plus
    late fee) are stated separately, like compensation exposure.
    """
    start, end = parse_date_range(from_date, to_date, max_days=366)
    groups = store.query(
        "SELECT p.reason AS reason, p.status AS status, COUNT(*) AS notices, "
        "COALESCE(SUM(p.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(p.late_fee_cents), 0) AS late_fee_cents "
        "FROM penalty_notices p JOIN services s ON s.id = p.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY p.reason, p.status ORDER BY p.reason, p.status",
        (start.isoformat(), end.isoformat()),
        records.dict_factory(
            "reason",
            "status",
            "notices",
            "amount_cents",
            "late_fee_cents",
            int_fields=("notices", "amount_cents", "late_fee_cents"),
        ),
    )
    report = records.grouped_range_report(
        start, end, groups, ("notices", "amount_cents", "late_fee_cents")
    )
    paid = sum(
        records.as_int(group["amount_cents"]) + records.as_int(group["late_fee_cents"])
        for group in groups
        if group["status"] == "paid"
    )
    outstanding = sum(
        records.as_int(group["amount_cents"])
        for group in groups
        if group["status"] in ("issued", "appealed", "upheld")
    )
    report["paid_cents"] = paid
    report["outstanding_cents"] = outstanding
    report["paid"] = format_money(paid)
    report["outstanding"] = format_money(outstanding)
    return report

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

from railora import network, records, ticket_changes, tickets, values
from railora.errors import ConflictError, StateError, Transitions, second_person
from railora.store import Store, utc_now_iso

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
_PENALTY_TRANSITIONS: Transitions = {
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
class PenaltyNotice(records.ReferencedRecord):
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

    presentation_drop_extra = ("fare_cents", "amount_cents", "late_fee_cents")

    presentation_money = (
        ("fare", "fare_cents"),
        ("amount", "amount_cents"),
        ("late_fee", "late_fee_cents"),
        ("total", "total_cents"),
    )


_PENALTY_SELECT = (
    "SELECT p.*, s.code AS service_code, s.service_date AS service_date, "
    "f.code AS fare_code FROM penalty_notices p "
    "JOIN services s ON s.id = p.service_id "
    "JOIN fare_products f ON f.id = p.fare_id "
)
_from_row = records.row_factory(PenaltyNotice)


get_notice = records.reference_getter(
    _PENALTY_SELECT + "WHERE p.reference = ?",
    _from_row,
    "penalty notice",
    "penalty_not_found",
)


def _audit(
    store: Store, who: str, action: str, notice: PenaltyNotice, detail: str
) -> None:
    store.audit(who, f"penalty.{action}", "penalty_notice", notice.reference, detail)


def issue_notice(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    station: str,
    fare_code: str,
    origin: str,
    destination: str,
    *,
    reason: str,
    passenger_name: str,
    travel_class: str = "standard",
    on_date: str | None = None,
) -> PenaltyNotice:
    chosen_reason = values.require_choice(reason, PENALTY_REASONS, field="reason")
    chosen_class = values.require_choice(
        travel_class, tickets.TRAVEL_CLASSES, field="class"
    )
    passenger = values.require_passenger_name(passenger_name)
    with store.mutation(actor) as who:
        service = tickets.published_passenger_service(
            store, service_code, service_date, "penalty notices"
        )
        fare, start, end, fare_cents = tickets.priced_leg(
            store, service, fare_code, origin, destination, chosen_class
        )
        caught_at = network.get_station(store, station)
        if caught_at.code not in {stop.station_code for stop in service.stops}:
            raise ConflictError(
                f"service {service.code} does not call at {caught_at.code}",
                code="penalty_station_not_served",
            )
        issued = (
            values.parse_date(on_date, field="issued date")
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
        _audit(
            store,
            who,
            "issue",
            notice,
            f"{chosen_reason} {values.format_money(amount)}",
        )
    return get_notice(store, reference)


def appeal_notice(
    store: Store, actor: str | None, reference: str, *, reason: str, on_date: str
) -> PenaltyNotice:
    """Appeal inside the window; payment waits for the decision."""
    why = values.require_text(reason, field="appeal reason")
    day = values.parse_date(on_date, field="appeal date")

    def guard(_who: str, notice: PenaltyNotice, _move: str) -> None:
        deadline = date.fromisoformat(notice.issued_on) + timedelta(
            days=APPEAL_WINDOW_DAYS
        )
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

    appeal_spec = records.TransitionSpec(
        statuses=PENALTY_STATUSES,
        transitions=_PENALTY_TRANSITIONS,
        table="penalty_notices",
        label="penalty notice",
        action_prefix="penalty.appeal!",
        entity="penalty_notice",
    )
    return appeal_spec.move(
        store,
        actor,
        "appealed",
        lambda: get_notice(store, reference),
        lambda _row, _move: why,
        guard,
        lambda _who, _row, _move: {
            "appeal_reason": why,
            "appealed_on": day.isoformat(),
        },
    )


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
    wanted = values.require_choice(decision, ("upheld", "cancelled"), field="decision")
    day = values.parse_date(on_date, field="decision date")

    def guard(who: str, notice: PenaltyNotice, _move: str) -> None:
        second_person(
            who,
            notice.issued_by,
            "a penalty appeal must be decided by someone other than its issuer",
        )

    def extra(who: str, notice: PenaltyNotice, move: str) -> dict[str, object]:
        due = notice.due_on
        if move == "upheld":
            extended = (day + timedelta(days=UPHELD_EXTENSION_DAYS)).isoformat()
            due = max(due, extended)
        return {
            "due_on": due,
            "decided_by": who,
            "decided_on": day.isoformat(),
            "decision_note": note.strip(),
        }

    decision_spec = records.TransitionSpec(
        statuses=PENALTY_STATUSES,
        transitions=_PENALTY_TRANSITIONS,
        table="penalty_notices",
        label="penalty notice",
        action_prefix="penalty.{wanted}",
        entity="penalty_notice",
    )
    return decision_spec.move(
        store,
        actor,
        wanted,
        lambda: get_notice(store, reference),
        lambda _row, move: note.strip() or move,
        guard,
        extra,
    )


def pay_notice(
    store: Store, actor: str | None, reference: str, *, on_date: str
) -> PenaltyNotice:
    """Pay an issued/upheld notice; late payment freezes the late fee."""
    day = values.parse_date(on_date, field="payment date")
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
            values.percent_of(notice.amount_cents, LATE_FEE_PERCENT)
            if day.isoformat() > notice.due_on
            else 0
        )
        ticket_changes.second_person(
            notice.amount_cents + late_fee, who, notice.issued_by
        )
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
            values.format_money(notice.amount_cents + late_fee),
        )
    return get_notice(store, reference)


list_notices = records.list_factory(
    _PENALTY_SELECT,
    _from_row,
    "p.id",
    (
        records.choice_filter("status", "p.status", PENALTY_STATUSES, field="status"),
        records.code_filter("service_code", "s.code", field="service code"),
    ),
)


def overdue_notices(store: Store, on_date: str) -> list[values.Report]:
    """Unpaid notices past their due date, with the late fee they now carry."""
    overdue_day = values.parse_date(on_date, field="date")
    notices = store.query(
        _PENALTY_SELECT
        + "WHERE p.status IN ('issued', 'upheld') AND p.due_on < ? ORDER BY p.due_on, p.id",
        (overdue_day.isoformat(),),
        _from_row,
    )
    entries = records.overdue_entries(
        notices, overdue_day, lambda notice: notice.due_on
    )
    for entry, notice in zip(entries, notices, strict=True):
        entry["late_fee_if_paid_cents"] = values.percent_of(
            notice.amount_cents, LATE_FEE_PERCENT
        )
    return entries


def penalty_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Notices by reason and status over a range, service-date attributed.

    Issued exposure, cancelled write-offs and paid cash (penalty plus
    late fee) are stated separately, like compensation exposure.
    """
    penalty_summary, groups = records.range_report(
        store,
        "SELECT p.reason AS reason, p.status AS status, COUNT(*) AS notices, "
        "COALESCE(SUM(p.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(p.late_fee_cents), 0) AS late_fee_cents "
        "FROM penalty_notices p JOIN services s ON s.id = p.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY p.reason, p.status ORDER BY p.reason, p.status",
        from_date,
        to_date,
        "reason",
        "status",
        "notices",
        "amount_cents",
        "late_fee_cents",
        int_fields=("notices", "amount_cents", "late_fee_cents"),
        total_fields=("notices", "amount_cents", "late_fee_cents"),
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
    penalty_summary["paid_cents"] = paid
    penalty_summary["outstanding_cents"] = outstanding
    penalty_summary["paid"] = values.format_money(paid)
    penalty_summary["outstanding"] = values.format_money(outstanding)
    return penalty_summary

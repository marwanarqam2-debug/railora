"""Ticket checks recorded on an inspection shift.

Checks are recorded only while a shift is active. A valid check
must name the ticket or pass actually seen, and that document must
cover the journey; an invalid or missing ticket ends in a warning,
a penalty fare issued through :mod:`railora.penalties` in the same
transaction, or a report for prosecution. Escalation follows the
record: a warning is refused once the repeat window already holds
two offences, and prosecution needs at least one prior.

The document rules mirror what an inspector can actually verify on
the train. A ticket is checked against the service and date it was
sold for and must still be in a travelling state, so a refunded
ticket presented as valid is refused at recording time and the
inspector records the invalid check they really made instead. A
season pass is validated for the exact leg travelled, including
freezes, through the same validation the pass commands expose, so
inspection can never accept a pass the sales side would reject.

Escalation is intentionally asymmetric. Warnings are cheap for a
first offence and unavailable once the window holds two, because a
third warning teaches the passenger that warnings are the price of
travel. Prosecution is the opposite: it is a serious step that
needs a documented prior offence inside the window, which keeps a
single confused traveller out of the prosecution file while giving
repeat evaders a clear, evidenced path into it. Penalty fares sit
between the two and are always available, priced by the published
penalty rules for the leg actually travelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import cast

from railora import (
    inspections,
    network,
    passes,
    penalties,
    records,
    tickets,
    timetable,
    values,
)
from railora.errors import ConflictError, StateError
from railora.records import store_filter
from railora.store import Store, utc_now_iso

CHECK_RESULTS = ("valid", "invalid", "no_ticket")
CHECK_OUTCOMES = ("none", "warning", "penalty", "prosecution")


@dataclass(frozen=True)
class TicketInspection(records.Record):
    id: int
    reference: str
    shift_reference: str
    inspector_code: str
    checked_on: str
    station_code: str
    passenger_name: str
    result: str
    outcome: str
    reason: str | None
    ticket_reference: str | None
    pass_reference: str | None
    penalty_reference: str | None
    prior_offences: int
    detail: str
    recorded_by: str


_check_from_row = records.row_factory(TicketInspection)
_CHECK_SELECT = (
    "SELECT c.*, h.reference AS shift_reference, h.inspector_code AS inspector_code "
    "FROM ticket_inspections c JOIN inspection_shifts h ON h.id = c.shift_id "
)


get_check = records.reference_getter(
    _CHECK_SELECT + "WHERE c.reference = ?", _check_from_row, "check"
)


def _check_station(
    store: Store, shift: inspections.InspectionShift, station_code: str | None
) -> tuple[str, timetable.Service | None]:
    service = (
        timetable.get_service(store, shift.service_code, shift.service_date)
        if shift.service_code and shift.service_date
        else None
    )
    station = network.require_station_code(
        store,
        station_code
        or shift.station_code
        or (service.origin if service else None)
        or "",
    )
    if service and station not in {stop.station_code for stop in service.stops}:
        raise ConflictError(
            f"service {service.code} does not call at {station}",
            code="inspection_station_not_served",
        )
    if shift.station_code and station != shift.station_code:
        raise ConflictError(
            f"this shift works {shift.station_code}, not {station}",
            code="inspection_station_mismatch",
        )
    return station, service


def _valid_document(
    store: Store,
    shift: inspections.InspectionShift,
    service: timetable.Service | None,
    ticket_reference: str | None,
    pass_reference: str | None,
    origin: str | None,
    destination: str | None,
) -> None:
    if bool(ticket_reference) == bool(pass_reference):
        raise ConflictError(
            "a valid check names the one ticket or pass seen",
            code="inspection_document",
        )
    if ticket_reference:
        ticket = tickets.get_ticket(store, ticket_reference)
        if ticket.status not in ("sold", "used"):
            raise ConflictError(
                f"ticket {ticket.reference} is {ticket.status}",
                code="inspection_ticket_status",
            )
        if service and (ticket.service_code, ticket.service_date) != (
            service.code,
            service.service_date,
        ):
            raise ConflictError(
                f"ticket {ticket.reference} is for {ticket.service_code} "
                f"{ticket.service_date}, not this shift's service",
                code="inspection_ticket_service",
            )
        if ticket.service_date != shift.shift_date:
            raise ConflictError(
                f"ticket {ticket.reference} travels {ticket.service_date}, not {shift.shift_date}",
                code="inspection_ticket_date",
            )
        return
    if not origin or not destination:
        raise ConflictError(
            "a pass check names the leg travelled", code="inspection_pass_leg"
        )
    verdict = passes.validate_pass(
        store,
        pass_reference or "",
        on_date=shift.shift_date,
        origin=origin,
        destination=destination,
    )
    if not verdict["valid"]:
        reason_rows = cast("list[str]", verdict["reasons"])
        reasons = "; ".join(reason_rows)
        raise ConflictError(
            f"pass does not cover this journey: {reasons}", code="inspection_pass"
        )


def record_check(
    store: Store,
    actor: str | None,
    shift_reference: str,
    *,
    passenger_name: str,
    result: str,
    outcome: str = "none",
    reason: str | None = None,
    ticket_reference: str | None = None,
    pass_reference: str | None = None,
    station_code: str | None = None,
    fare_code: str | None = None,
    origin: str | None = None,
    destination: str | None = None,
    travel_class: str = "standard",
    service_code: str | None = None,
    service_date: str | None = None,
    detail: str = "",
) -> TicketInspection:
    """Record one check; a penalty outcome issues the notice atomically."""
    seen = values.require_choice(result, CHECK_RESULTS, field="result")
    ending = values.require_choice(outcome, CHECK_OUTCOMES, field="outcome")
    passenger = values.require_passenger_name(passenger_name)
    remark = values.optional_text(detail, field="detail", max_length=500)
    if seen == "valid" and (ending != "none" or reason):
        raise ConflictError(
            "a valid check has no outcome or reason", code="inspection_outcome_shape"
        )
    if seen != "valid" and ending == "none":
        raise ConflictError(
            "an invalid check ends in warning, penalty or prosecution",
            code="inspection_outcome_shape",
        )
    chosen_reason: str | None = None
    if seen == "no_ticket":
        chosen_reason = values.require_choice(
            reason or "no_ticket", ("no_ticket",), field="reason"
        )
        if ticket_reference or pass_reference:
            raise ConflictError(
                "a no-ticket check names no document", code="inspection_document"
            )
    elif seen == "invalid":
        chosen_reason = values.require_choice(
            reason or "",
            tuple(name for name in penalties.PENALTY_REASONS if name != "no_ticket"),
            field="reason",
        )
    with store.mutation(actor) as who:
        shift = inspections.get_shift(store, shift_reference)
        if shift.status != "active":
            raise StateError(
                f"shift {shift.reference} is {shift.status}; checks need an active shift",
                code="inspection_shift_not_active",
            )
        station, service = _check_station(store, shift, station_code)
        if seen == "valid":
            _valid_document(
                store,
                shift,
                service,
                ticket_reference,
                pass_reference,
                origin,
                destination,
            )
        elif ticket_reference:
            tickets.get_ticket(store, ticket_reference)
        elif pass_reference:
            passes.get_pass(store, pass_reference)
        already = store.scalar_int(
            "SELECT COUNT(*) AS n FROM ticket_inspections WHERE shift_id = ? "
            "AND UPPER(passenger_name) = UPPER(?)",
            (shift.id, passenger),
            "n",
        )
        if already:
            raise ConflictError(
                f"{passenger} was already checked on this shift",
                code="inspection_already_checked",
            )
        day = date.fromisoformat(shift.shift_date)
        priors = (
            inspections.prior_offences(store, passenger, day) if seen != "valid" else 0
        )
        if ending == "warning" and priors >= inspections.WARNING_LIMIT:
            raise ConflictError(
                f"{passenger} has {priors} offences in {inspections.REPEAT_WINDOW_DAYS} days; "
                "a warning no longer suffices",
                code="inspection_repeat_warning",
            )
        if ending == "prosecution" and priors < 1:
            raise ConflictError(
                "prosecution follows a prior offence inside the window",
                code="inspection_prosecution_first",
            )
        penalty_reference: str | None = None
        if ending == "penalty":
            penalty_service = service
            if penalty_service is None:
                if not service_code or not service_date:
                    raise ConflictError(
                        "a station penalty names the service travelled",
                        code="inspection_penalty_service",
                    )
                penalty_service = timetable.get_service(
                    store, service_code, service_date
                )
            if not fare_code or not origin or not destination:
                raise ConflictError(
                    "a penalty check names fare, origin and destination",
                    code="inspection_penalty_leg",
                )
            notice = penalties.issue_notice(
                store,
                who,
                penalty_service.code,
                penalty_service.service_date,
                station,
                fare_code,
                origin,
                destination,
                reason=chosen_reason or "no_ticket",
                passenger_name=passenger,
                travel_class=travel_class,
                on_date=shift.shift_date,
            )
            penalty_reference = notice.reference
        reference = records.new_reference(store, "ticket_inspections", "CHK")
        store.execute(
            "INSERT INTO ticket_inspections(reference, shift_id, checked_on, station_code, "
            "passenger_name, result, outcome, reason, ticket_reference, pass_reference, "
            "penalty_reference, prior_offences, detail, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                shift.id,
                shift.shift_date,
                station,
                passenger,
                seen,
                ending,
                chosen_reason,
                ticket_reference.upper() if ticket_reference else None,
                pass_reference.upper() if pass_reference else None,
                penalty_reference,
                priors,
                remark,
                who,
                utc_now_iso(),
            ),
        )
        inspections.audit_inspection(
            store,
            who,
            "check",
            "ticket_inspection",
            reference,
            f"{seen}/{ending} {passenger}",
        )
    return get_check(store, reference)


list_checks = records.list_factory(
    _CHECK_SELECT,
    _check_from_row,
    "c.checked_on, c.id",
    (
        store_filter(
            "shift_reference",
            "c.shift_id",
            lambda store, ref: inspections.get_shift(store, ref).id if ref else None,
        ),
        store_filter(
            "passenger_name",
            "UPPER(c.passenger_name)",
            lambda _store, name: name.upper() if name else None,
        ),
        records.choice_filter("result", "c.result", CHECK_RESULTS, field="result"),
        records.choice_filter("outcome", "c.outcome", CHECK_OUTCOMES, field="outcome"),
    ),
)


def shift_detail(store: Store, reference: str) -> values.Report:
    shift = inspections.get_shift(store, reference)
    checks = list_checks(store, shift_reference=reference)
    return {
        **shift.to_dict(),
        "checks": [check.to_dict() for check in checks],
        "checked": len(checks),
        "invalid": sum(1 for check in checks if check.result != "valid"),
    }

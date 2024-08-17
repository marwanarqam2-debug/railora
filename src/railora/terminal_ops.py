"""Freight terminal handling slots, bookings and the day board.

Handling slots are dated clock windows in which a stated number of
wagons can be loaded, unloaded, inspected or shunted. Bookings
consume that capacity without overbooking the slot or double-booking
a wagon into overlapping windows; a booking may name the wagon
assignment it serves, judged against that assignment's wagon and
terminals. Shunting links/jobs and demurrage live in
:mod:`railora.terminal_shunting` and :mod:`railora.demurrage`, and
are re-exported here so the terminal surface stays one import.
"""

from __future__ import annotations

from dataclasses import dataclass

import railora.errors as errors
from railora import freight_terminals, records, values, wagon_cycles, wagons
from railora.demurrage import (
    DEFAULT_FREE_DAYS,
    DEFAULT_RATE_CENTS_PER_DAY,
    DEMURRAGE_STATUSES,
    Demurrage,
    assess_demurrage,
    demurrage_quote,
    get_demurrage,
    list_demurrage,
    transition_demurrage,
)
from railora.records import choice_filters, insert_register
from railora.store import Store, utc_now_iso
from railora.terminal_shunting import (
    JOB_STATUSES,
    LINK_STATUSES,
    SHUNT_DIRECTIONS,
    JobDraft,
    ShuntJob,
    ShuntLink,
    add_link,
    bounded_capacity,
    get_job,
    get_link,
    list_jobs,
    list_links,
    plan_job,
    set_link_status,
    transition_job,
)

__all__ = [
    "BOOKING_STATUSES",
    "DEFAULT_FREE_DAYS",
    "DEFAULT_RATE_CENTS_PER_DAY",
    "DEMURRAGE_STATUSES",
    "JOB_STATUSES",
    "LINK_STATUSES",
    "SHUNT_DIRECTIONS",
    "SLOT_KINDS",
    "SLOT_STATUSES",
    "Demurrage",
    "HandlingSlot",
    "JobDraft",
    "ShuntJob",
    "ShuntLink",
    "SlotBooking",
    "add_link",
    "assess_demurrage",
    "book_slot",
    "bounded_capacity",
    "create_slot",
    "demurrage_quote",
    "get_booking",
    "get_demurrage",
    "get_job",
    "get_link",
    "get_slot",
    "list_bookings",
    "list_demurrage",
    "list_jobs",
    "list_links",
    "list_slots",
    "plan_job",
    "set_link_status",
    "set_slot_status",
    "slot_detail",
    "terminal_board",
    "transition_booking",
    "transition_demurrage",
    "transition_job",
]

SLOT_KINDS = ("loading", "unloading", "inspection", "shunting")
SLOT_STATUSES = ("open", "closed", "cancelled")
BOOKING_STATUSES = ("booked", "completed", "cancelled", "no_show")
_BOOKING_TRANSITIONS: errors.Transitions = {
    "booked": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}


@dataclass(frozen=True)
class HandlingSlot(records.ReferencedRecord):
    id: int
    reference: str
    terminal_code: str
    slot_date: str
    starts_min: int
    ends_min: int
    kind: str
    capacity_wagons: int
    status: str
    created_by: str
    booked_wagons: int = 0

    presentation_drop_extra = ("starts_min", "ends_min")

    def presentation_extra(self) -> values.Report:
        return {
            **values.clock_window(self.starts_min, self.ends_min),
            "free_wagons": self.capacity_wagons - self.booked_wagons,
        }


_SLOT_SELECT = (
    "SELECT s.id, s.reference, s.terminal_code, s.slot_date, s.starts_min, "
    "s.ends_min, s.kind, s.capacity_wagons, s.status, s.created_by, "
    "COUNT(b.id) AS booked_wagons FROM terminal_handling_slots s "
    "LEFT JOIN terminal_slot_bookings b ON b.slot_id = s.id AND b.status = 'booked' "
)
_slot_from_row = records.row_factory(HandlingSlot)
get_slot = records.reference_getter(
    _SLOT_SELECT + "WHERE s.reference = ? GROUP BY s.id",
    _slot_from_row,
    "handling slot",
)
list_slots = records.list_factory(
    _SLOT_SELECT,
    _slot_from_row,
    "s.slot_date, s.starts_min, s.reference",
    (
        records.code_filter("terminal_code", "s.terminal_code", field="terminal code"),
        *choice_filters(
            ("kind", "s.kind", SLOT_KINDS), ("status", "s.status", SLOT_STATUSES)
        ),
        records.date_filter("slot_date", "s.slot_date", field="slot date"),
    ),
    group_by="s.id",
)


def create_slot(
    store: Store,
    actor: str | None,
    terminal_code: str,
    *,
    slot_date: str,
    starts_min: int,
    ends_min: int,
    kind: str,
    capacity_wagons: int,
) -> HandlingSlot:
    """Open a handling slot; same-kind windows at a terminal may not overlap."""
    day = values.parse_date(slot_date, field="slot date")
    slot_kind = values.require_choice(kind, SLOT_KINDS, field="kind")
    start, end = values.validated_window(starts_min, ends_min, field="slot", minimum=15)
    capacity = bounded_capacity(capacity_wagons)
    with store.mutation(actor) as who:
        terminal = freight_terminals.active_terminal(store, terminal_code, "handling")
        clash = records.overlap_clash(
            store,
            "terminal_handling_slots",
            ("reference",),
            (
                ("terminal_code", terminal.code),
                ("slot_date", day.isoformat()),
                ("kind", slot_kind),
            ),
            start,
            end,
            live_statuses=("open",),
        )
        if clash is not None:
            raise errors.ConflictError(
                f"{slot_kind} slot {clash['reference']} already covers this window "
                f"at {terminal.code}",
                code="slot_overlap",
            )
        reference = records.new_reference(store, "terminal_handling_slots", "TSL")
        insert_register(
            store,
            who,
            "terminal_handling_slots",
            (
                "wagon.slot_create",
                "terminal_slot",
                reference,
                f"{terminal.code} {slot_kind}",
            ),
            reference,
            terminal_code=terminal.code,
            slot_date=day.isoformat(),
            starts_min=start,
            ends_min=end,
            kind=slot_kind,
            capacity_wagons=capacity,
        )
    return get_slot(store, reference)


def set_slot_status(
    store: Store, actor: str | None, reference: str, status: str
) -> HandlingSlot:
    wanted = values.require_choice(status, SLOT_STATUSES, field="status")
    with store.mutation(actor) as who:
        slot = get_slot(store, reference)
        if slot.status == wanted:
            raise errors.StateError(
                f"slot {slot.reference} is already {wanted}", code="slot_unchanged"
            )
        if wanted == "cancelled" and slot.booked_wagons:
            raise errors.StateError(
                f"slot {slot.reference} still holds {slot.booked_wagons} booking(s)",
                code="slot_has_bookings",
            )
        records.update_status(
            store,
            who,
            "terminal_handling_slots",
            slot.id,
            wanted,
            (
                f"wagon.slot_{wanted}",
                "terminal_slot",
                slot.reference,
                slot.terminal_code,
            ),
        )
    return get_slot(store, reference)


@dataclass(frozen=True)
class SlotBooking(records.ReferencedRecord):
    id: int
    reference: str
    slot_reference: str
    assignment_reference: str | None
    unit_code: str
    status: str
    created_by: str
    closed_by: str | None


_BOOKING_SELECT = (
    "SELECT b.id, b.reference, s.reference AS slot_reference, "
    "a.reference AS assignment_reference, u.code AS unit_code, b.status, "
    "b.created_by, b.closed_by FROM terminal_slot_bookings b "
    "JOIN terminal_handling_slots s ON s.id = b.slot_id "
    "JOIN stock_units u ON u.id = b.unit_id "
    "LEFT JOIN wagon_assignments a ON a.id = b.assignment_id "
)
_booking_from_row = records.row_factory(SlotBooking)
get_booking = records.reference_getter(
    _BOOKING_SELECT + "WHERE b.reference = ?", _booking_from_row, "slot booking"
)
list_bookings = records.list_factory(
    _BOOKING_SELECT,
    _booking_from_row,
    "b.id",
    (
        wagons.unit_filter("b.unit_id"),
        records.choice_filter("status", "b.status", BOOKING_STATUSES, field="status"),
        records.code_filter("terminal_code", "s.terminal_code", field="terminal code"),
    ),
)


def book_slot(
    store: Store,
    actor: str | None,
    slot_reference: str,
    unit_code: str,
    *,
    assignment_reference: str | None = None,
) -> SlotBooking:
    """Book one wagon into a slot, within capacity and its own diary."""
    with store.mutation(actor) as who:
        slot = get_slot(store, slot_reference)
        if slot.status != "open":
            raise errors.StateError(
                f"slot {slot.reference} is {slot.status}", code="slot_not_open"
            )
        unit = wagons.require_wagon(store, unit_code)
        if slot.booked_wagons >= slot.capacity_wagons:
            raise errors.ConflictError(
                f"slot {slot.reference} holds {slot.capacity_wagons} wagon(s) already",
                code="slot_full",
            )
        clash = store.fetchone(
            "SELECT b.reference AS reference FROM terminal_slot_bookings b "
            "JOIN terminal_handling_slots s ON s.id = b.slot_id "
            "WHERE b.unit_id = ? AND b.status = 'booked' AND s.slot_date = ? "
            "AND s.starts_min < ? AND ? < s.ends_min LIMIT 1",
            (unit.id, slot.slot_date, slot.ends_min, slot.starts_min),
        )
        if clash is not None:
            raise errors.ConflictError(
                f"wagon {unit.code} is already booked in {clash['reference']} over this window",
                code="wagon_slot_overlap",
            )
        assignment_id = None
        if assignment_reference:
            assignment = wagon_cycles.get_assignment(store, assignment_reference)
            if assignment.unit_code != unit.code:
                raise errors.ConflictError(
                    f"assignment {assignment.reference} is for {assignment.unit_code}, "
                    f"not {unit.code}",
                    code="booking_assignment_wagon",
                )
            if slot.terminal_code not in (
                assignment.origin_terminal,
                assignment.destination_terminal,
            ):
                raise errors.ConflictError(
                    f"assignment {assignment.reference} does not touch {slot.terminal_code}",
                    code="booking_assignment_terminal",
                )
            assignment_id = assignment.id
        reference = records.new_reference(store, "terminal_slot_bookings", "TSB")
        insert_register(
            store,
            who,
            "terminal_slot_bookings",
            (
                "wagon.slot_book",
                "terminal_slot_booking",
                reference,
                f"{unit.code} {slot.reference}",
            ),
            reference,
            slot_id=slot.id,
            assignment_id=assignment_id,
            unit_id=unit.id,
        )
    return get_booking(store, reference)


def transition_booking(
    store: Store, actor: str | None, reference: str, target: str
) -> SlotBooking:
    terminal_slot_booking_spec = records.TransitionSpec(
        statuses=BOOKING_STATUSES,
        transitions=_BOOKING_TRANSITIONS,
        table="terminal_slot_bookings",
        label="slot booking",
        action_prefix="wagon.booking",
        entity="terminal_slot_booking",
    )
    return terminal_slot_booking_spec.move(
        store,
        actor,
        target,
        lambda: get_booking(store, reference),
        lambda row, _wanted: row.unit_code,
        None,
        lambda who, _row, _wanted: {
            "closed_by": who,
            "closed_at": utc_now_iso(),
        },
    )


def slot_detail(store: Store, reference: str) -> values.Report:
    slot = get_slot(store, reference)
    bookings = [
        booking.to_dict()
        for booking in list_bookings(store, terminal_code=slot.terminal_code)
        if booking.slot_reference == slot.reference
    ]
    return {**slot.to_dict(), "bookings": bookings}


def terminal_board(store: Store, terminal_code: str, on_date: str) -> values.Report:
    """One terminal's day: slots, bookings, shunt jobs, demurrage."""
    terminal = freight_terminals.get_terminal(store, terminal_code)
    day = values.parse_date(on_date, field="on date")
    slots = [
        slot
        for slot in list_slots(store, terminal_code=terminal.code)
        if slot.slot_date == day.isoformat()
    ]
    jobs = [
        job
        for job in list_jobs(store, terminal_code=terminal.code)
        if job.planned_on == day.isoformat()
    ]
    outstanding = [
        row
        for row in list_demurrage(store, terminal_code=terminal.code)
        if row.status in ("assessed", "disputed")
    ]
    return {
        **values.dated_entry(day),
        "terminal": terminal.code,
        "station": terminal.station_code,
        "slots": [slot.to_dict() for slot in slots],
        "slot_capacity_wagons": sum(slot.capacity_wagons for slot in slots),
        "slot_booked_wagons": sum(slot.booked_wagons for slot in slots),
        "shunt_jobs": [job.to_dict() for job in jobs],
        "links": [
            link.to_dict() for link in list_links(store, terminal_code=terminal.code)
        ],
        "demurrage_outstanding": [row.to_dict() for row in outstanding],
        "demurrage_outstanding_cents": sum(row.amount_cents for row in outstanding),
        "partial": any(job.status == "planned" for job in jobs),
    }

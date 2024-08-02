"""Freight terminal operations: slots, shunting and demurrage.

A terminal that caps tonnage per day still needs a diary: handling
slots are dated clock windows in which a stated number of wagons
can be loaded, unloaded, inspected or shunted, and bookings
consume that capacity without ever overbooking it or double-booking
a wagon into overlapping windows. Shunting links join the terminal
to a depot or siding with a wagon capacity and a length limit; jobs
move one wagon over a link under a named driver and shunter, both
qualified at the terminal's station, authorised by a second person
like depot shunt moves, and refused when the link or the crew is
already committed in the window.

Demurrage is the clock that starts when a wagon arrives and stops
when it is released: free days first, then a daily rate, assessed
once per assignment and frozen. Waiving it takes a second person
and a reason; disputing and settling are explicit acts, so the
money a customer argues about is the money that was assessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import (
    crew,
    depots,
    freight_terminals,
    records,
    values,
    wagon_cycles,
    wagons,
)
from railora.errors import (
    ConflictError,
    StateError,
    Transitions,
    require_second_person,
    require_transition,
)
from railora.store import Store, utc_now_iso

SLOT_KINDS = ("loading", "unloading", "inspection", "shunting")
SLOT_STATUSES = ("open", "closed", "cancelled")
BOOKING_STATUSES = ("booked", "completed", "cancelled", "no_show")
_BOOKING_TRANSITIONS: Transitions = {
    "booked": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
LINK_STATUSES = ("open", "closed")
SHUNT_DIRECTIONS = ("inbound", "outbound", "internal")
JOB_STATUSES = ("planned", "authorised", "completed", "cancelled")
_JOB_TRANSITIONS: Transitions = {
    "planned": ("authorised", "cancelled"),
    "authorised": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
DEMURRAGE_STATUSES = ("assessed", "waived", "disputed", "settled")
_DEMURRAGE_TRANSITIONS: Transitions = {
    "assessed": ("waived", "disputed", "settled"),
    "disputed": ("waived", "settled"),
    "waived": (),
    "settled": (),
}
DEFAULT_FREE_DAYS = 2
DEFAULT_RATE_CENTS_PER_DAY = 2500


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
    _SLOT_SELECT + "WHERE s.reference = ? GROUP BY s.id", _slot_from_row, "handling slot"
)
list_slots = records.list_factory(
    _SLOT_SELECT,
    _slot_from_row,
    "s.slot_date, s.starts_min, s.reference",
    (
        records.code_filter("terminal_code", "s.terminal_code", field="terminal code"),
        records.choice_filter("kind", "s.kind", SLOT_KINDS, field="kind"),
        records.choice_filter("status", "s.status", SLOT_STATUSES, field="status"),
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
    capacity = values.int_range(capacity_wagons, "capacity_wagons", 1, 500)
    with store.mutation(actor) as who:
        terminal = freight_terminals.active_terminal(store, terminal_code, "handling")
        clash = records.overlap_clash(
            store,
            "terminal_handling_slots",
            "reference",
            "terminal_code = ? AND slot_date = ? AND kind = ? AND status = 'open'",
            (terminal.code, day.isoformat(), slot_kind),
            start,
            end,
        )
        if clash is not None:
            raise ConflictError(
                f"{slot_kind} slot {clash['reference']} already covers this window "
                f"at {terminal.code}",
                code="slot_overlap",
            )
        reference = records.new_reference(store, "terminal_handling_slots", "TSL")
        store.insert_audited(
            who,
            "INSERT INTO terminal_handling_slots(reference, terminal_code, slot_date, "
            "starts_min, ends_min, kind, capacity_wagons, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reference, terminal.code, day.isoformat(), start, end, slot_kind, capacity),
            ("wagon.slot_create", "terminal_slot", reference, f"{terminal.code} {slot_kind}"),
        )
    return get_slot(store, reference)


def set_slot_status(store: Store, actor: str | None, reference: str, status: str) -> HandlingSlot:
    wanted = values.require_choice(status, SLOT_STATUSES, field="status")
    with store.mutation(actor) as who:
        slot = get_slot(store, reference)
        if slot.status == wanted:
            raise StateError(f"slot {slot.reference} is already {wanted}", code="slot_unchanged")
        if wanted == "cancelled" and slot.booked_wagons:
            raise StateError(
                f"slot {slot.reference} still holds {slot.booked_wagons} booking(s)",
                code="slot_has_bookings",
            )
        store.execute(
            "UPDATE terminal_handling_slots SET status = ? WHERE id = ?", (wanted, slot.id)
        )
        store.audit(
            who, f"wagon.slot_{wanted}", "terminal_slot", slot.reference, slot.terminal_code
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
        records.store_filter(
            "unit_code", "b.unit_id", lambda s, c: wagons.require_wagon(s, c).id if c else None
        ),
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
            raise StateError(f"slot {slot.reference} is {slot.status}", code="slot_not_open")
        unit = wagons.require_wagon(store, unit_code)
        if slot.booked_wagons >= slot.capacity_wagons:
            raise ConflictError(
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
            raise ConflictError(
                f"wagon {unit.code} is already booked in {clash['reference']} over this window",
                code="wagon_slot_overlap",
            )
        assignment_id = None
        if assignment_reference:
            assignment = wagon_cycles.get_assignment(store, assignment_reference)
            if assignment.unit_code != unit.code:
                raise ConflictError(
                    f"assignment {assignment.reference} is for {assignment.unit_code}, "
                    f"not {unit.code}",
                    code="booking_assignment_wagon",
                )
            if slot.terminal_code not in (
                assignment.origin_terminal,
                assignment.destination_terminal,
            ):
                raise ConflictError(
                    f"assignment {assignment.reference} does not touch {slot.terminal_code}",
                    code="booking_assignment_terminal",
                )
            assignment_id = assignment.id
        reference = records.new_reference(store, "terminal_slot_bookings", "TSB")
        store.insert_audited(
            who,
            "INSERT INTO terminal_slot_bookings(reference, slot_id, assignment_id, "
            "unit_id, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (reference, slot.id, assignment_id, unit.id),
            (
                "wagon.slot_book",
                "terminal_slot_booking",
                reference,
                f"{unit.code} {slot.reference}",
            ),
        )
    return get_booking(store, reference)


def transition_booking(store: Store, actor: str | None, reference: str, target: str) -> SlotBooking:
    wanted = values.require_choice(target, BOOKING_STATUSES, field="status")
    with store.mutation(actor) as who:
        booking = get_booking(store, reference)
        require_transition(
            f"slot booking {booking.reference}", booking.status, wanted, _BOOKING_TRANSITIONS
        )
        store.execute(
            "UPDATE terminal_slot_bookings SET status = ?, closed_by = ?, "
            "closed_at = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), booking.id),
        )
        store.audit(
            who,
            f"wagon.booking_{wanted}",
            "terminal_slot_booking",
            booking.reference,
            booking.unit_code,
        )
    return get_booking(store, reference)


def slot_detail(store: Store, reference: str) -> values.Report:
    slot = get_slot(store, reference)
    bookings = [
        booking.to_dict()
        for booking in list_bookings(store, terminal_code=slot.terminal_code)
        if booking.slot_reference == slot.reference
    ]
    return {**slot.to_dict(), "bookings": bookings}


@dataclass(frozen=True)
class ShuntLink(records.ReferencedRecord):
    id: int
    reference: str
    terminal_code: str
    code: str
    name: str
    depot_code: str | None
    capacity_wagons: int
    max_length_m: int
    status: str
    created_by: str


_link_from_row = records.row_factory(ShuntLink)
get_link = records.reference_getter(
    "SELECT * FROM terminal_shunt_links WHERE reference = ?", _link_from_row, "shunt link"
)
list_links = records.list_factory(
    "SELECT * FROM terminal_shunt_links ",
    _link_from_row,
    "terminal_code, code",
    (
        records.code_filter("terminal_code", "terminal_code", field="terminal code"),
        records.choice_filter("status", "status", LINK_STATUSES, field="status"),
    ),
)


def add_link(
    store: Store,
    actor: str | None,
    terminal_code: str,
    code: str,
    *,
    name: str,
    capacity_wagons: int,
    depot_code: str | None = None,
    max_length_m: int = 0,
) -> ShuntLink:
    """Join a terminal to a depot or siding with stated limits."""
    link_code = values.require_code(code, field="link code")
    link_name = values.require_text(name, field="link name", max_length=120)
    capacity = values.int_range(capacity_wagons, "capacity_wagons", 1, 500)
    max_length = values.int_range(max_length_m, "max_length_m", 0, 10000)
    with store.mutation(actor) as who:
        terminal = freight_terminals.active_terminal(store, terminal_code, "shunting")
        depot = depots.get_depot(store, depot_code).code if depot_code else None
        clash = store.fetchone(
            "SELECT reference FROM terminal_shunt_links WHERE terminal_code = ? AND code = ?",
            (terminal.code, link_code),
        )
        if clash is not None:
            raise ConflictError(
                f"link {link_code} already exists at {terminal.code}", code="shunt_link_exists"
            )
        reference = records.new_reference(store, "terminal_shunt_links", "TSH")
        store.insert_audited(
            who,
            "INSERT INTO terminal_shunt_links(reference, terminal_code, code, name, "
            "depot_code, capacity_wagons, max_length_m, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reference, terminal.code, link_code, link_name, depot, capacity, max_length),
            ("wagon.shunt_link_add", "terminal_shunt_link", reference, terminal.code),
        )
    return get_link(store, reference)


def set_link_status(store: Store, actor: str | None, reference: str, status: str) -> ShuntLink:
    wanted = values.require_choice(status, LINK_STATUSES, field="status")
    with store.mutation(actor) as who:
        link = get_link(store, reference)
        if link.status == wanted:
            raise StateError(f"link {link.reference} is already {wanted}", code="link_unchanged")
        if wanted == "closed":
            live = store.scalar_int(
                "SELECT COUNT(*) AS n FROM terminal_shunt_jobs WHERE link_id = ? "
                "AND status IN ('planned', 'authorised')",
                (link.id,),
                "n",
            )
            if live:
                raise StateError(
                    f"link {link.reference} still has {live} live shunt job(s)",
                    code="link_has_jobs",
                )
        store.execute("UPDATE terminal_shunt_links SET status = ? WHERE id = ?", (wanted, link.id))
        store.audit(who, f"wagon.shunt_link_{wanted}", "terminal_shunt_link", link.reference, "")
    return get_link(store, reference)


@dataclass(frozen=True)
class ShuntJob(records.ReferencedRecord):
    id: int
    reference: str
    link_reference: str
    terminal_code: str
    unit_code: str
    direction: str
    planned_on: str
    starts_min: int
    ends_min: int
    driver_code: str
    shunter_code: str
    status: str
    reason: str
    created_by: str
    authorised_by: str | None

    presentation_drop_extra = ("starts_min", "ends_min")

    def presentation_extra(self) -> values.Report:
        return values.clock_window(self.starts_min, self.ends_min)


_JOB_SELECT = (
    "SELECT j.id, j.reference, l.reference AS link_reference, "
    "l.terminal_code, u.code AS unit_code, j.direction, j.planned_on, "
    "j.starts_min, j.ends_min, j.driver_code, j.shunter_code, j.status, "
    "j.reason, j.created_by, j.authorised_by FROM terminal_shunt_jobs j "
    "JOIN terminal_shunt_links l ON l.id = j.link_id "
    "JOIN stock_units u ON u.id = j.unit_id "
)
_job_from_row = records.row_factory(ShuntJob)
get_job = records.reference_getter(
    _JOB_SELECT + "WHERE j.reference = ?", _job_from_row, "shunt job"
)
list_jobs = records.list_factory(
    _JOB_SELECT,
    _job_from_row,
    "j.planned_on, j.starts_min, j.reference",
    (
        records.choice_filter("status", "j.status", JOB_STATUSES, field="status"),
        records.code_filter("terminal_code", "l.terminal_code", field="terminal code"),
        records.store_filter(
            "unit_code", "j.unit_id", lambda s, c: wagons.require_wagon(s, c).id if c else None
        ),
    ),
)


def _require_crew(store: Store, code: str, role: str, station: str) -> crew.CrewMember:
    member = crew.get_member(store, code)
    if member.role != role:
        raise ConflictError(
            f"{member.code} is a {member.role}; a shunt job needs a {role}",
            code="shunt_crew_role",
        )
    if station not in member.qualifications:
        raise ConflictError(
            f"{member.code} is not qualified at {station}", code="shunt_crew_unqualified"
        )
    return member


@dataclass(frozen=True)
class JobDraft:
    unit_code: str
    direction: str
    planned_on: str
    starts_min: int
    ends_min: int
    driver_code: str
    shunter_code: str
    reason: str = ""


def plan_job(store: Store, actor: str | None, link_reference: str, draft: JobDraft) -> ShuntJob:
    """Plan one wagon shunt over a link, crew and capacity judged."""
    direction = values.require_choice(draft.direction, SHUNT_DIRECTIONS, field="direction")
    day = values.parse_date(draft.planned_on, field="planned date")
    start, end = values.validated_window(
        draft.starts_min, draft.ends_min, field="shunt job", minimum=5, maximum=240
    )
    reason = values.note_text(draft.reason)
    with store.mutation(actor) as who:
        link = get_link(store, link_reference)
        if link.status != "open":
            raise StateError(f"link {link.reference} is closed", code="shunt_link_closed")
        terminal = freight_terminals.get_terminal(store, link.terminal_code)
        unit = wagons.require_wagon(store, draft.unit_code)
        if link.max_length_m and unit.length_m > link.max_length_m:
            raise ConflictError(
                f"wagon {unit.code} is {unit.length_m}m; link {link.code} "
                f"takes {link.max_length_m}m",
                code="shunt_link_length",
            )
        driver = _require_crew(store, draft.driver_code, "driver", terminal.station_code)
        shunter = _require_crew(store, draft.shunter_code, "shunter", terminal.station_code)
        live = store.fetchall(
            "SELECT reference, unit_id, driver_code, shunter_code "
            "FROM terminal_shunt_jobs WHERE link_id = ? AND planned_on = ? "
            "AND status IN ('planned', 'authorised') "
            "AND starts_min < ? AND ? < ends_min",
            (link.id, day.isoformat(), end, start),
        )
        if len(live) >= link.capacity_wagons:
            raise ConflictError(
                f"link {link.code} already moves {link.capacity_wagons} wagon(s) in this window",
                code="shunt_link_capacity",
            )
        for row in live:
            if int(row["unit_id"]) == unit.id:
                raise ConflictError(
                    f"wagon {unit.code} already shunts in {row['reference']} over this window",
                    code="shunt_wagon_overlap",
                )
            if driver.code in (row["driver_code"], row["shunter_code"]) or shunter.code in (
                row["driver_code"],
                row["shunter_code"],
            ):
                raise ConflictError(
                    f"crew already committed in {row['reference']} over this window",
                    code="shunt_crew_overlap",
                )
        reference = records.new_reference(store, "terminal_shunt_jobs", "TSJ")
        store.insert_audited(
            who,
            "INSERT INTO terminal_shunt_jobs(reference, link_id, unit_id, direction, "
            "planned_on, starts_min, ends_min, driver_code, shunter_code, reason, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                link.id,
                unit.id,
                direction,
                day.isoformat(),
                start,
                end,
                driver.code,
                shunter.code,
                reason,
            ),
            ("wagon.shunt_plan", "terminal_shunt_job", reference, f"{unit.code} {direction}"),
        )
    return get_job(store, reference)


def transition_job(store: Store, actor: str | None, reference: str, target: str) -> ShuntJob:
    """Authorise (second person), complete or cancel a shunt job."""
    wanted = values.require_choice(target, JOB_STATUSES, field="status")
    with store.mutation(actor) as who:
        job = get_job(store, reference)
        require_transition(f"shunt job {job.reference}", job.status, wanted, _JOB_TRANSITIONS)
        if wanted == "authorised":
            require_second_person(
                who, job.created_by, "a shunt job is authorised by a second person"
            )
            store.execute(
                "UPDATE terminal_shunt_jobs SET status = ?, authorised_by = ? WHERE id = ?",
                (wanted, who, job.id),
            )
        elif wanted == "completed":
            store.execute(
                "UPDATE terminal_shunt_jobs SET status = ?, completed_by = ?, "
                "completed_at = ? WHERE id = ?",
                (wanted, who, utc_now_iso(), job.id),
            )
        else:
            store.execute(
                "UPDATE terminal_shunt_jobs SET status = ? WHERE id = ?", (wanted, job.id)
            )
        store.audit(
            who, f"wagon.shunt_{wanted}", "terminal_shunt_job", job.reference, job.unit_code
        )
    return get_job(store, reference)


@dataclass(frozen=True)
class Demurrage(records.ReferencedRecord):
    id: int
    reference: str
    assignment_reference: str
    unit_code: str
    customer_code: str | None
    terminal_code: str
    free_days: int
    chargeable_days: int
    rate_cents_per_day: int
    amount_cents: int
    assessed_on: str
    status: str
    created_by: str
    closed_by: str | None
    outcome_note: str

    presentation_drop_extra = ("rate_cents_per_day", "amount_cents")
    presentation_money = (("amount", "amount_cents"), ("rate_per_day", "rate_cents_per_day"))


_DEMURRAGE_SELECT = (
    "SELECT d.id, d.reference, a.reference AS assignment_reference, "
    "u.code AS unit_code, a.customer_code, d.terminal_code, d.free_days, "
    "d.chargeable_days, d.rate_cents_per_day, d.amount_cents, d.assessed_on, "
    "d.status, d.created_by, d.closed_by, d.outcome_note "
    "FROM demurrage_assessments d "
    "JOIN wagon_assignments a ON a.id = d.assignment_id "
    "JOIN stock_units u ON u.id = a.unit_id "
)
_demurrage_from_row = records.row_factory(Demurrage)
get_demurrage = records.reference_getter(
    _DEMURRAGE_SELECT + "WHERE d.reference = ?", _demurrage_from_row, "demurrage assessment"
)
list_demurrage = records.list_factory(
    _DEMURRAGE_SELECT,
    _demurrage_from_row,
    "d.assessed_on DESC, d.reference",
    (
        records.choice_filter("status", "d.status", DEMURRAGE_STATUSES, field="status"),
        records.code_filter("terminal_code", "d.terminal_code", field="terminal code"),
        records.code_filter("customer_code", "a.customer_code", field="customer code"),
    ),
)


def demurrage_quote(
    assignment: wagon_cycles.WagonAssignment,
    *,
    free_days: int = DEFAULT_FREE_DAYS,
    rate_cents_per_day: int = DEFAULT_RATE_CENTS_PER_DAY,
    as_of: str | None = None,
) -> values.Report:
    """Chargeable days and money for an assignment, assessed or not."""
    free = values.int_range(free_days, "free_days", 0, 90)
    rate = values.int_range(rate_cents_per_day, "rate_cents_per_day", 0, 10000000)
    if assignment.arrived_on is None:
        raise StateError(
            f"assignment {assignment.reference} has not arrived; no demurrage clock",
            code="demurrage_not_arrived",
        )
    end_text = assignment.released_on or as_of
    if end_text is None:
        raise StateError(
            "demurrage needs a release date or an as-of date", code="demurrage_open_clock"
        )
    end = values.parse_date(end_text, field="as-of date")
    arrived = date.fromisoformat(assignment.arrived_on)
    if end < arrived:
        raise ConflictError("as-of date is before arrival", code="demurrage_dates")
    dwell = (end - arrived).days
    chargeable = max(0, dwell - free)
    return {
        "assignment": assignment.reference,
        "wagon": assignment.unit_code,
        "terminal": assignment.destination_terminal,
        "arrived_on": assignment.arrived_on,
        "released_on": assignment.released_on,
        "as_of": end.isoformat(),
        "dwell_days": dwell,
        "free_days": free,
        "chargeable_days": chargeable,
        **records.money_presentation(rate_per_day=rate, amount=chargeable * rate),
    }


def assess_demurrage(
    store: Store,
    actor: str | None,
    assignment_reference: str,
    *,
    free_days: int = DEFAULT_FREE_DAYS,
    rate_cents_per_day: int = DEFAULT_RATE_CENTS_PER_DAY,
    assessed_on: str | None = None,
) -> Demurrage:
    """Assess demurrage once, on a released assignment, amount frozen."""
    assessed = (
        values.parse_date(assessed_on, field="assessed date") if assessed_on else date.today()
    )
    with store.mutation(actor) as who:
        assignment = wagon_cycles.get_assignment(store, assignment_reference)
        if assignment.status != "released":
            raise StateError(
                f"assignment {assignment.reference} is {assignment.status}; "
                "demurrage assesses on release",
                code="demurrage_not_released",
            )
        quote = demurrage_quote(
            assignment, free_days=free_days, rate_cents_per_day=rate_cents_per_day
        )
        existing = store.fetchone(
            "SELECT reference FROM demurrage_assessments WHERE assignment_id = ?",
            (assignment.id,),
        )
        if existing is not None:
            raise ConflictError(
                f"{existing['reference']} already assesses this assignment",
                code="demurrage_already_assessed",
            )
        reference = records.new_reference(store, "demurrage_assessments", "DEM")
        store.insert_audited(
            who,
            "INSERT INTO demurrage_assessments(reference, assignment_id, terminal_code, "
            "free_days, chargeable_days, rate_cents_per_day, amount_cents, "
            "assessed_on, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                assignment.id,
                assignment.destination_terminal,
                records.as_int(quote["free_days"]),
                records.as_int(quote["chargeable_days"]),
                records.as_int(quote["rate_per_day_cents"]),
                records.as_int(quote["amount_cents"]),
                assessed.isoformat(),
            ),
            (
                "wagon.demurrage_assess",
                "demurrage_assessment",
                reference,
                f"{assignment.reference} {quote['amount']}",
            ),
        )
    return get_demurrage(store, reference)


def transition_demurrage(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    note: str = "",
) -> Demurrage:
    """Waive (second person, reason), dispute or settle an assessment."""
    wanted = values.require_choice(target, DEMURRAGE_STATUSES, field="status")
    outcome = values.optional_text(note, field="note", max_length=500)
    if wanted == "waived" and not outcome:
        raise ConflictError(
            "demurrage is waived only with a reason", code="demurrage_waiver_reason"
        )
    with store.mutation(actor) as who:
        assessment = get_demurrage(store, reference)
        require_transition(
            f"demurrage {assessment.reference}",
            assessment.status,
            wanted,
            _DEMURRAGE_TRANSITIONS,
        )
        if wanted == "waived":
            require_second_person(
                who, assessment.created_by, "demurrage is waived by a second person"
            )
        store.execute(
            "UPDATE demurrage_assessments SET status = ?, closed_by = ?, "
            "closed_at = ?, outcome_note = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), outcome, assessment.id),
        )
        store.audit(
            who,
            f"wagon.demurrage_{wanted}",
            "demurrage_assessment",
            assessment.reference,
            assessment.assignment_reference,
        )
    return get_demurrage(store, reference)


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
        "links": [link.to_dict() for link in list_links(store, terminal_code=terminal.code)],
        "demurrage_outstanding": [row.to_dict() for row in outstanding],
        "demurrage_outstanding_cents": sum(row.amount_cents for row in outstanding),
        "partial": any(job.status == "planned" for job in jobs),
    }

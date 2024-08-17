"""Terminal shunting links and second-person authorised jobs.

A shunting link joins a freight terminal to a depot or siding with a
wagon capacity and a length limit. A job moves one wagon over a link
under a named driver and shunter, both qualified at the terminal's
station; authorisation is a second-person act, and planning refuses
a link, wagon or crew member already committed in the window.
"""

from __future__ import annotations

from dataclasses import dataclass

import railora.errors as errors
from railora import crew, depots, freight_terminals, records, values, wagons
from railora.records import insert_register
from railora.store import Store, utc_now_iso

LINK_STATUSES = ("open", "closed")
SHUNT_DIRECTIONS = ("inbound", "outbound", "internal")
JOB_STATUSES = ("planned", "authorised", "completed", "cancelled")
_JOB_TRANSITIONS: errors.Transitions = {
    "planned": ("authorised", "cancelled"),
    "authorised": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


def bounded_capacity(value: int) -> int:
    """A slot/link wagon capacity, bounded the same way in both places."""
    return values.int_range(value, "capacity_wagons", 1, 500)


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
    "SELECT * FROM terminal_shunt_links WHERE reference = ?",
    _link_from_row,
    "shunt link",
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
    capacity = bounded_capacity(capacity_wagons)
    max_length = values.int_range(max_length_m, "max_length_m", 0, 10000)
    with store.mutation(actor) as who:
        terminal = freight_terminals.active_terminal(store, terminal_code, "shunting")
        depot = depots.get_depot(store, depot_code).code if depot_code else None
        clash = store.fetchone(
            "SELECT reference FROM terminal_shunt_links WHERE terminal_code = ? AND code = ?",
            (terminal.code, link_code),
        )
        if clash is not None:
            raise errors.ConflictError(
                f"link {link_code} already exists at {terminal.code}",
                code="shunt_link_exists",
            )
        reference = records.new_reference(store, "terminal_shunt_links", "TSH")
        insert_register(
            store,
            who,
            "terminal_shunt_links",
            ("wagon.shunt_link_add", "terminal_shunt_link", reference, terminal.code),
            reference,
            terminal_code=terminal.code,
            code=link_code,
            name=link_name,
            depot_code=depot,
            capacity_wagons=capacity,
            max_length_m=max_length,
        )
    return get_link(store, reference)


def set_link_status(
    store: Store, actor: str | None, reference: str, status: str
) -> ShuntLink:
    wanted = values.require_choice(status, LINK_STATUSES, field="status")
    with store.mutation(actor) as who:
        link = get_link(store, reference)
        if link.status == wanted:
            raise errors.StateError(
                f"link {link.reference} is already {wanted}", code="link_unchanged"
            )
        if wanted == "closed":
            live = store.scalar_int(
                "SELECT COUNT(*) AS n FROM terminal_shunt_jobs WHERE link_id = ? "
                "AND status IN ('planned', 'authorised')",
                (link.id,),
                "n",
            )
            if live:
                raise errors.StateError(
                    f"link {link.reference} still has {live} live shunt job(s)",
                    code="link_has_jobs",
                )
        records.update_status(
            store,
            who,
            "terminal_shunt_links",
            link.id,
            wanted,
            (f"wagon.shunt_link_{wanted}", "terminal_shunt_link", link.reference, ""),
        )
    return get_link(store, reference)


@dataclass(frozen=True)
class JobShape:
    """The wagon, window and crew a shunt job and its draft share."""

    unit_code: str
    direction: str
    planned_on: str
    starts_min: int
    ends_min: int
    driver_code: str
    shunter_code: str


@dataclass(frozen=True)
class ShuntJob(JobShape, records.ReferencedRecord):
    id: int
    reference: str
    link_reference: str
    terminal_code: str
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
        wagons.unit_filter("j.unit_id"),
    ),
)


def _require_crew(store: Store, code: str, role: str, station: str) -> crew.CrewMember:
    member = crew.get_member(store, code)
    if member.role != role:
        raise errors.ConflictError(
            f"{member.code} is a {member.role}; a shunt job needs a {role}",
            code="shunt_crew_role",
        )
    if station not in member.qualifications:
        raise errors.ConflictError(
            f"{member.code} is not qualified at {station}",
            code="shunt_crew_unqualified",
        )
    return member


@dataclass(frozen=True)
class JobDraft(JobShape):
    reason: str = ""


def plan_job(
    store: Store, actor: str | None, link_reference: str, draft: JobDraft
) -> ShuntJob:
    """Plan one wagon shunt over a link, crew and capacity judged."""
    direction = values.require_choice(
        draft.direction, SHUNT_DIRECTIONS, field="direction"
    )
    day = values.parse_date(draft.planned_on, field="planned date")
    start, end = values.validated_window(
        draft.starts_min, draft.ends_min, field="shunt job", minimum=5, maximum=240
    )
    reason = values.note_text(draft.reason)
    with store.mutation(actor) as who:
        link = get_link(store, link_reference)
        if link.status != "open":
            raise errors.StateError(
                f"link {link.reference} is closed", code="shunt_link_closed"
            )
        terminal = freight_terminals.get_terminal(store, link.terminal_code)
        unit = wagons.require_wagon(store, draft.unit_code)
        if link.max_length_m and unit.length_m > link.max_length_m:
            raise errors.ConflictError(
                f"wagon {unit.code} is {unit.length_m}m; link {link.code} "
                f"takes {link.max_length_m}m",
                code="shunt_link_length",
            )
        driver = _require_crew(
            store, draft.driver_code, "driver", terminal.station_code
        )
        shunter = _require_crew(
            store, draft.shunter_code, "shunter", terminal.station_code
        )
        live = store.fetchall(
            "SELECT reference, unit_id, driver_code, shunter_code "
            "FROM terminal_shunt_jobs WHERE link_id = ? AND planned_on = ? "
            "AND status IN ('planned', 'authorised') "
            "AND starts_min < ? AND ? < ends_min",
            (link.id, day.isoformat(), end, start),
        )
        if len(live) >= link.capacity_wagons:
            raise errors.ConflictError(
                f"link {link.code} already moves {link.capacity_wagons} wagon(s) in this window",
                code="shunt_link_capacity",
            )
        for row in live:
            if int(row["unit_id"]) == unit.id:
                raise errors.ConflictError(
                    f"wagon {unit.code} already shunts in {row['reference']} over this window",
                    code="shunt_wagon_overlap",
                )
            if driver.code in (
                row["driver_code"],
                row["shunter_code"],
            ) or shunter.code in (
                row["driver_code"],
                row["shunter_code"],
            ):
                raise errors.ConflictError(
                    f"crew already committed in {row['reference']} over this window",
                    code="shunt_crew_overlap",
                )
        reference = records.new_reference(store, "terminal_shunt_jobs", "TSJ")
        insert_register(
            store,
            who,
            "terminal_shunt_jobs",
            (
                "wagon.shunt_plan",
                "terminal_shunt_job",
                reference,
                f"{unit.code} {direction}",
            ),
            reference,
            link_id=link.id,
            unit_id=unit.id,
            direction=direction,
            planned_on=day.isoformat(),
            starts_min=start,
            ends_min=end,
            driver_code=driver.code,
            shunter_code=shunter.code,
            reason=reason,
        )
    return get_job(store, reference)


def transition_job(
    store: Store, actor: str | None, reference: str, target: str
) -> ShuntJob:
    """Authorise (second person), complete or cancel a shunt job."""

    def guard(who: str, job: ShuntJob, wanted: str) -> None:
        if wanted == "authorised":
            errors.second_person(
                who, job.created_by, "a shunt job is authorised by a second person"
            )

    def extra(who: str, _job: ShuntJob, wanted: str) -> dict[str, object]:
        if wanted == "authorised":
            return {"authorised_by": who}
        if wanted == "completed":
            return {"completed_by": who, "completed_at": utc_now_iso()}
        return {}

    terminal_shunt_job_spec = records.TransitionSpec(
        statuses=JOB_STATUSES,
        transitions=_JOB_TRANSITIONS,
        table="terminal_shunt_jobs",
        label="shunt job",
        action_prefix="wagon.shunt",
        entity="terminal_shunt_job",
    )
    return terminal_shunt_job_spec.move(
        store,
        actor,
        target,
        lambda: get_job(store, reference),
        lambda row, _wanted: row.unit_code,
        guard,
        extra,
    )

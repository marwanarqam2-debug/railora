"""Disruption management: declared events, service alterations, notices.

A disruption is a declared operational event -- a cause and severity
pinned to a station, a section, both, or the whole network -- with a
declared -> active -> resolved lifecycle (a declaration nobody acted
on may instead be cancelled). While it is live, operators attach
service alterations (cancel, short-turn, divert, retime) and passenger
information notices to it; resolving or cancelling withdraws every
alteration still only planned, so nothing half-decided outlives the
event. Applied cancellations really cancel the service.

Alterations are validated against the timetable they disturb: the
service must be published and actually affected, a short-turn must
name an intermediate stop, a diversion must have a route both ways,
and a retime must not push the service into an approved possession.
One live alteration per dated service, across all disruptions, keeps
two control rooms from rewriting the same train twice.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, timetable, values
from railora.errors import (
    ConflictError,
    NotFoundError,
    Transitions,
    ValidationError,
)
from railora.records import insert_register
from railora.store import Store

DISRUPTION_CAUSES = (
    "signal_failure",
    "track_defect",
    "stock_failure",
    "crew_shortage",
    "weather",
    "trespass",
    "level_crossing",
    "power_failure",
    "other",
)
DISRUPTION_SEVERITIES = ("minor", "major", "severe")
DISRUPTION_STATUSES = ("declared", "active", "resolved", "cancelled")
LIVE_DISRUPTION_STATUSES = ("declared", "active")
moment = values.moment
_DISRUPTION_TRANSITIONS: Transitions = {
    "declared": ("active", "resolved", "cancelled"),
    "active": ("resolved",),
    "resolved": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class Disruption(records.Record):
    id: int
    reference: str
    cause: str
    severity: str
    status: str
    title: str
    station_code: str | None
    section_id: int | None
    section_from: str | None
    section_to: str | None
    declared_on: str
    declared_min: int
    expected_end_min: int | None
    resolved_on: str | None
    resolved_min: int | None
    declared_by: str
    resolved_by: str | None

    presentation_drop = (
        "section_id",
        "section_from",
        "section_to",
        "declared_min",
        "expected_end_min",
        "resolved_min",
    )

    @property
    def live(self) -> bool:
        return self.status in LIVE_DISRUPTION_STATUSES

    @property
    def duration_min(self) -> int | None:
        if self.resolved_on is None or self.resolved_min is None:
            return None
        return values.moment(self.resolved_on, self.resolved_min) - values.moment(
            self.declared_on, self.declared_min
        )

    def presentation_extra(self) -> values.Report:
        return {
            "section": (
                f"{self.section_from}-{self.section_to}" if self.section_from else None
            ),
            "declared_at": values.format_clock(self.declared_min),
            "expected_end": (
                values.format_clock(self.expected_end_min)
                if self.expected_end_min is not None
                else None
            ),
            "resolved_at": (
                values.format_clock(self.resolved_min)
                if self.resolved_min is not None
                else None
            ),
            "duration_min": self.duration_min,
            "live": self.live,
        }


_disruption_from_row = records.row_factory(Disruption)
_DISRUPTION_SELECT = (
    "SELECT d.*, s.from_code AS section_from, s.to_code AS section_to "
    "FROM disruptions d LEFT JOIN sections s ON s.id = d.section_id "
)


def declare_disruption(
    store: Store,
    actor: str | None,
    *,
    cause: str,
    severity: str,
    title: str,
    declared_on: str,
    declared_min: int,
    station: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    expected_end_min: int | None = None,
) -> Disruption:
    """Declare a disruption at a station, on a section, both, or network-wide."""
    declared_cause = values.require_choice(cause, DISRUPTION_CAUSES, field="cause")
    declared_severity = values.require_choice(
        severity, DISRUPTION_SEVERITIES, field="severity"
    )
    declared_title = values.require_text(title, field="title", max_length=160)
    declared_day = values.parse_date(declared_on, field="declared date")
    declared_clock = values.require_int_range(
        declared_min, field="declared_min", minimum=0, maximum=1439
    )
    expected_clock = (
        values.require_int_range(
            expected_end_min, field="expected_end_min", minimum=0, maximum=2879
        )
        if expected_end_min is not None
        else None
    )
    if expected_clock is not None and expected_clock <= declared_clock:
        raise ValidationError("expected end must be after the declaration time")
    if (section_from is None) != (section_to is None):
        raise ValidationError("a section needs both its end stations")
    with store.mutation(actor) as who:
        station_code = network.require_station_code(store, station) if station else None
        section_id: int | None = None
        if section_from is not None and section_to is not None:
            first_end = network.require_station_code(store, section_from)
            second_end = network.require_station_code(store, section_to)
            pinned_section = network.section_between(store, first_end, second_end)
            if pinned_section is None:
                raise NotFoundError(
                    f"no section connects {first_end} and {second_end}",
                    code="section_not_found",
                )
            section_id = pinned_section.id
        live_duplicate = store.fetchone(
            "SELECT reference FROM disruptions WHERE cause = ? "
            "AND status IN ('declared', 'active') "
            "AND station_code IS ? AND section_id IS ?",
            (declared_cause, station_code, section_id),
        )
        if live_duplicate is not None:
            raise ConflictError(
                f"live disruption {live_duplicate['reference']} already covers "
                f"{declared_cause} at that location",
                code="disruption_duplicate",
            )
        declared_reference = records.new_reference(store, "disruptions", "D")
        insert_register(
            store,
            who,
            "disruptions",
            ("disruption.declare", "disruption", declared_reference, declared_title),
            reference=declared_reference,
            cause=declared_cause,
            severity=declared_severity,
            title=declared_title,
            station_code=station_code,
            section_id=section_id,
            declared_on=declared_day.isoformat(),
            declared_min=declared_clock,
            expected_end_min=expected_clock,
            stamp=("declared_by", "created_at"),
        )
    return get_disruption(store, declared_reference)


get_disruption = records.reference_getter(
    _DISRUPTION_SELECT + "WHERE d.reference = ?", _disruption_from_row, "disruption"
)


list_disruptions = records.list_factory(
    _DISRUPTION_SELECT,
    _disruption_from_row,
    "d.declared_on, d.declared_min, d.reference",
    (
        records.choice_filter(
            "status", "d.status", DISRUPTION_STATUSES, field="status"
        ),
        records.choice_filter("cause", "d.cause", DISRUPTION_CAUSES, field="cause"),
        records.choice_filter(
            "severity", "d.severity", DISRUPTION_SEVERITIES, field="severity"
        ),
        records.date_filter("on_date", "d.declared_on", field="on date"),
    ),
)


def transition_disruption(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    on_date: str | None = None,
    at_min: int | None = None,
) -> Disruption:
    """Activate, resolve or cancel a disruption.

    Resolving stamps when it ended (never before it was declared) and
    withdraws alterations still only planned; cancelling is reserved
    for declarations that were never activated.
    """
    wanted = values.require_choice(
        target, ("active", "resolved", "cancelled"), field="status"
    )

    def resolved_stamp() -> tuple[str, int]:
        if on_date is None or at_min is None:
            raise ValidationError("resolving needs the date and time it ended")
        day = values.parse_date(on_date, field="resolved date").isoformat()
        clock = values.require_int_range(
            at_min, field="resolved_min", minimum=0, maximum=1439
        )
        return day, clock

    def guard(_who: str, moving: Disruption, move: str) -> None:
        if move == "resolved":
            day, clock = resolved_stamp()
            if values.moment(day, clock) < values.moment(
                moving.declared_on, moving.declared_min
            ):
                raise ValidationError("a disruption cannot end before it was declared")

    def extra(who: str, moving: Disruption, move: str) -> dict[str, object]:
        if move in ("resolved", "cancelled"):
            store.execute(
                "UPDATE disruption_alterations SET status = 'withdrawn' "
                "WHERE disruption_id = ? AND status = 'planned'",
                (moving.id,),
            )
        if move != "resolved":
            return {"resolved_on": None, "resolved_min": None, "resolved_by": None}
        day, clock = resolved_stamp()
        return {"resolved_on": day, "resolved_min": clock, "resolved_by": who}

    disruption_spec = records.TransitionSpec(
        statuses=("active", "resolved", "cancelled"),
        transitions=_DISRUPTION_TRANSITIONS,
        table="disruptions",
        label="disruption",
        action_prefix="disruption.{wanted}",
        entity="disruption",
    )
    return disruption_spec.move(
        store,
        actor,
        wanted,
        lambda: get_disruption(store, reference),
        lambda row, move: f"{row.status} -> {move}",
        guard,
        extra,
    )


def service_affected(
    disruption: Disruption,
    service: timetable.Service,
    sections: dict[tuple[str, str], network.Section],
) -> bool:
    """Whether a service touches the disruption's station or section."""
    if disruption.station_code is None and disruption.section_id is None:
        return True
    if disruption.station_code is not None and any(
        stop.station_code == disruption.station_code for stop in service.stops
    ):
        return True
    if disruption.section_id is None:
        return False
    return any(
        (leg := sections.get((first.station_code, second.station_code))) is not None
        and leg.id == disruption.section_id
        for first, second in zip(service.stops, service.stops[1:], strict=False)
    )

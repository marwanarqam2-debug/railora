"""Power events and degraded working: what tripped, dewired or went dark.

A power event -- dewirement, trip, outage, arc flash, insulator
failure, shoe damage -- darkens or degrades its electrical section
until restored, and links the incident or disruption it caused
where one was declared. Degraded working is derived from the event
and permit registers, never stored, so the working rule always
matches the sections actually dark.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import electrification, records, values
from railora.errors import ConflictError, ValidationError, require_transition
from railora.records import insert_register, store_filter
from railora.store import Store

EVENT_KINDS = (
    "dewirement",
    "trip",
    "outage",
    "arc_flash",
    "insulator_failure",
    "shoe_damage",
)
EVENT_SEVERITIES = ("minor", "major", "critical")
EVENT_STATUSES = ("open", "investigating", "restored", "closed")
_EVENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "restored"),
    "investigating": ("restored",),
    "restored": ("closed",),
    "closed": (),
}
# Event kinds each electrical kind can suffer: a third rail cannot
# dewired, an overhead wire has no collector shoe to damage.
_EVENT_KINDS_BY_SECTION = {
    "overhead": ("dewirement", "trip", "outage", "arc_flash", "insulator_failure"),
    "third_rail": ("trip", "outage", "arc_flash", "insulator_failure", "shoe_damage"),
    "neutral": ("arc_flash", "insulator_failure"),
}
# Kinds that take the section dark until restored; the rest degrade it.
_DARKENING = ("dewirement", "outage", "arc_flash")


@dataclass(frozen=True)
class PowerEvent(records.ReferencedRecord):
    id: int
    reference: str
    electrical_code: str
    kind: str
    occurred_on: str
    occurred_min: int
    severity: str
    delay_min: int
    incident_id: int | None
    disruption_id: int | None
    description: str
    status: str
    restored_on: str | None
    restored_min: int | None
    reported_by: str
    section: str = ""
    disruption_reference: str | None = None

    presentation_drop_extra = ("occurred_min", "restored_min", "disruption_id")
    presentation_clocks = (
        ("occurred_at", "occurred_min"),
        ("restored_at", "restored_min"),
    )

    @property
    def outage_minutes(self) -> int | None:
        """Minutes dark, where restoration is recorded."""
        if self.restored_on is None or self.restored_min is None:
            return None
        start = values.moment(self.occurred_on, self.occurred_min)
        return values.moment(self.restored_on, self.restored_min) - start

    def presentation_extra(self) -> values.Report:
        extra = super().presentation_extra()
        extra["outage_minutes"] = self.outage_minutes
        return extra


_EVENT_SELECT = (
    "SELECT p.*, s.from_code || '-' || s.to_code AS section, "
    "d.reference AS disruption_reference FROM power_events p "
    "JOIN electrical_sections e ON e.code = p.electrical_code "
    "JOIN sections s ON s.id = e.section_id "
    "LEFT JOIN disruptions d ON d.id = p.disruption_id "
)
_event_from_row = records.row_factory(PowerEvent)


get_event = records.reference_getter(
    _EVENT_SELECT + "WHERE p.reference = ?", _event_from_row, "power event"
)


list_events = records.list_factory(
    _EVENT_SELECT,
    _event_from_row,
    "p.occurred_on, p.occurred_min, p.reference",
    (
        store_filter(
            "electrical_code",
            "p.electrical_code",
            lambda store, code: electrification.electrical_code_or_none(store, code),
        ),
        records.choice_filter("status", "p.status", EVENT_STATUSES, field="status"),
        records.choice_filter("kind", "p.kind", EVENT_KINDS, field="kind"),
        records.choice_filter(
            "severity", "p.severity", EVENT_SEVERITIES, field="severity"
        ),
    ),
)


def open_darkening_events(store: Store, electrical_code: str) -> int:
    """Open events still holding a section dark, for permit/event logic."""
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM power_events WHERE electrical_code = ? "
        "AND status IN ('open', 'investigating') AND kind IN "
        "('dewirement', 'outage', 'arc_flash')",
        (electrical_code,),
        "n",
    )


def record_event(
    store: Store,
    actor: str | None,
    electrical_code: str,
    *,
    kind: str,
    occurred_on: str,
    occurred_min: int,
    severity: str,
    delay_min: int = 0,
    incident_id: int | None = None,
    disruption_reference: str | None = None,
    description: str = "",
) -> PowerEvent:
    """Record a dewirement, trip, outage or kindred power event.

    The kind must be one the section can suffer; a linked incident
    or disruption must exist. Dewirement, outage and arc flash take
    the section dark; lesser kinds degrade it. A critical event
    must say what happened.
    """
    event_kind = values.require_choice(kind, EVENT_KINDS, field="kind")
    event_day = values.parse_date(occurred_on, field="occurred_on")
    event_minute = values.int_range(occurred_min, "occurred_min", 0, 1439)
    event_severity = values.require_choice(severity, EVENT_SEVERITIES, field="severity")
    event_delay_min = values.int_range(delay_min, "delay_min", 0, 10000)
    event_description = values.optional_text(
        description, field="description", max_length=1000
    )
    if event_severity == "critical" and not event_description:
        raise ValidationError(
            "a critical power event must state what happened", code="event_description"
        )
    with store.mutation(actor) as who:
        event_section = electrification.live_electrical(
            store, electrical_code, "reported on"
        )
        if event_kind not in _EVENT_KINDS_BY_SECTION[event_section.kind]:
            raise ConflictError(
                f"a {event_section.kind} section cannot suffer a {event_kind}",
                code="event_kind_section",
            )
        linked_incident_id = None
        if incident_id is not None:
            stated_incident_id = values.int_range(incident_id, "incident_id", 1, 10**9)
            incident_row = store.fetchone(
                "SELECT id FROM incidents WHERE id = ?", (stated_incident_id,)
            )
            if incident_row is None:
                raise ConflictError(
                    f"incident {stated_incident_id} does not exist",
                    code="incident_not_found",
                )
            linked_incident_id = stated_incident_id
        linked_disruption_id = records.linked_reference_id(
            store,
            "disruptions",
            disruption_reference,
            "disruption",
            "disruption_not_found",
        )
        event_reference = records.new_reference(store, "power_events", "PE")
        insert_register(
            store,
            who,
            "power_events",
            (
                "power.event",
                "power_event",
                event_reference,
                f"{event_kind} {event_section.code}",
            ),
            reference=event_reference,
            electrical_code=event_section.code,
            kind=event_kind,
            occurred_on=event_day.isoformat(),
            occurred_min=event_minute,
            severity=event_severity,
            delay_min=event_delay_min,
            incident_id=linked_incident_id,
            disruption_id=linked_disruption_id,
            description=event_description,
            status="open",
            stamp=("reported_by", "created_at"),
        )
        darkened_status = "isolated" if event_kind in _DARKENING else "degraded"
        if event_section.status == "energised" or darkened_status == "isolated":
            electrification.apply_electrical_status(
                store, event_section.code, darkened_status
            )
    return get_event(store, event_reference)


def transition_event(
    store: Store,
    actor: str | None,
    event_reference: str,
    target_status: str,
    *,
    at_min: int | None = None,
    on_date: str | None = None,
) -> PowerEvent:
    """Investigate, restore or close a power event.

    Restoring the last darkening event re-energises the section
    unless an isolation permit still holds it earthed; restoring a
    degrading event returns a degraded section to energised on the
    same condition.
    """
    target_status = values.require_choice(target_status, EVENT_STATUSES, field="status")
    restore_day = values.parse_date(on_date, field="on") if on_date else None
    restore_minute = (
        values.int_range(at_min, "at_min", 0, 1439) if at_min is not None else None
    )
    if target_status == "restored" and (restore_day is None or restore_minute is None):
        raise ValidationError(
            "restoring a power event needs a date and time", code="event_moment"
        )
    with store.mutation(actor) as who:
        moving_event = get_event(store, event_reference)
        require_transition(
            f"power event {moving_event.reference}",
            moving_event.status,
            target_status,
            _EVENT_TRANSITIONS,
        )
        if target_status == "restored":
            if (
                restore_day is not None
                and restore_day.isoformat() < moving_event.occurred_on
            ):
                raise ValidationError(
                    "a power event cannot be restored before it occurred",
                    code="event_moment",
                )
            store.execute(
                "UPDATE power_events SET status = 'restored', restored_on = ?, "
                "restored_min = ? WHERE reference = ?",
                (
                    restore_day.isoformat() if restore_day else None,
                    restore_minute,
                    moving_event.reference,
                ),
            )
            event_electrical = electrification.get_electrical(
                store, moving_event.electrical_code
            )
            if not event_electrical.active_permits and event_electrical.status in (
                "isolated",
                "degraded",
            ):
                still_dark_count = open_darkening_events(store, event_electrical.code)
                still_open_count = store.scalar_int(
                    "SELECT COUNT(*) AS n FROM power_events WHERE electrical_code = ? "
                    "AND status IN ('open', 'investigating')",
                    (event_electrical.code,),
                    "n",
                )
                settled_status = (
                    "isolated"
                    if still_dark_count
                    else "degraded"
                    if still_open_count
                    else "energised"
                )
                electrification.apply_electrical_status(
                    store, event_electrical.code, settled_status
                )
        else:
            store.execute(
                "UPDATE power_events SET status = ? WHERE reference = ?",
                (target_status, moving_event.reference),
            )
        store.audit(
            who,
            f"power.event_{target_status}",
            "power_event",
            moving_event.reference,
            f"{moving_event.status}->{target_status} {moving_event.electrical_code}",
        )
    return get_event(store, event_reference)


def degraded_working(store: Store, *, on_date: str | None = None) -> values.Report:
    """Sections that cannot take full electric service right now.

    Every non-retired electrical section that is isolated, degraded
    or fed by an offline/degraded feeder, with the permits and open
    events holding it there and the working rule that follows:
    no electric trains, reduced current, or diesel substitution.
    """
    degraded_day = values.date_or_today(on_date, field="on")
    degraded_entries: list[values.Report] = []
    for degraded_section in electrification.list_electrical(store):
        if degraded_section.status == "retired" or (
            degraded_section.live and degraded_section.status == "energised"
        ):
            continue
        if degraded_section.kind == "neutral":
            continue
        if (
            degraded_section.status == "isolated"
            or degraded_section.feeder_status == "offline"
        ):
            working_rule_text = "no electric trains; diesel substitution or bustitution"
        else:
            working_rule_text = (
                "reduced current; stagger departures and cap formation power"
            )
        degraded_entries.append(
            {
                "electrical": degraded_section.code,
                "kind": degraded_section.kind,
                "section": degraded_section.section,
                "status": degraded_section.status,
                "feeder": degraded_section.feeder_code,
                "feeder_status": degraded_section.feeder_status,
                "active_permits": degraded_section.active_permits,
                "open_events": degraded_section.open_events,
                "working_rule": working_rule_text,
            }
        )
    return {
        "as_of": degraded_day.isoformat(),
        "degraded_sections": degraded_entries,
        "count": len(degraded_entries),
        "partial": bool(degraded_entries),
    }

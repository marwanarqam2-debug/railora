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
    presentation_clocks = (("occurred_at", "occurred_min"), ("restored_at", "restored_min"))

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

_event_from_row = records.row_factory(PowerEvent)

get_event = records.reference_getter(
    _EVENT_SELECT + "WHERE p.reference = ?", _event_from_row, "power event"
)


list_events = records.list_factory(
    _EVENT_SELECT,
    _event_from_row,
    "p.occurred_on, p.occurred_min, p.reference",
    (
        records.store_filter(
            "electrical_code",
            "p.electrical_code",
            lambda store, code: electrification.electrical_code_or_none(store, code),
        ),
        records.choice_filter("status", "p.status", EVENT_STATUSES, field="status"),
        records.choice_filter("kind", "p.kind", EVENT_KINDS, field="kind"),
        records.choice_filter("severity", "p.severity", EVENT_SEVERITIES, field="severity"),
    ),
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
    chosen_kind = values.require_choice(kind, EVENT_KINDS, field="kind")
    day = values.parse_date(occurred_on, field="occurred_on")
    minute = values.int_range(occurred_min, "occurred_min", 0, 1439)
    level = values.require_choice(severity, EVENT_SEVERITIES, field="severity")
    delay = values.int_range(delay_min, "delay_min", 0, 10000)
    detail = values.optional_text(description, field="description", max_length=1000)
    if level == "critical" and not detail:
        raise ValidationError(
            "a critical power event must state what happened", code="event_description"
        )
    with store.mutation(actor) as who:
        electrical = electrification.live_electrical(store, electrical_code, "reported on")
        if chosen_kind not in _EVENT_KINDS_BY_SECTION[electrical.kind]:
            raise ConflictError(
                f"a {electrical.kind} section cannot suffer a {chosen_kind}",
                code="event_kind_section",
            )
        incident = None
        if incident_id is not None:
            wanted_incident = values.int_range(incident_id, "incident_id", 1, 10**9)
            row = store.fetchone("SELECT id FROM incidents WHERE id = ?", (wanted_incident,))
            if row is None:
                raise ConflictError(
                    f"incident {wanted_incident} does not exist", code="incident_not_found"
                )
            incident = wanted_incident
        disruption = records.linked_reference_id(
            store, "disruptions", disruption_reference, "disruption", "disruption_not_found"
        )
        reference = records.new_reference(store, "power_events", "PE")
        store.insert_audited(
            who,
            "INSERT INTO power_events(reference, electrical_code, kind, occurred_on, "
            "occurred_min, severity, delay_min, incident_id, disruption_id, description, "
            "status, reported_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                reference,
                electrical.code,
                chosen_kind,
                day.isoformat(),
                minute,
                level,
                delay,
                incident,
                disruption,
                detail,
            ),
            ("power.event", "power_event", reference, f"{chosen_kind} {electrical.code}"),
        )
        darkened = "isolated" if chosen_kind in _DARKENING else "degraded"
        if electrical.status == "energised" or darkened == "isolated":
            store.execute(
                "UPDATE electrical_sections SET status = ? WHERE code = ?",
                (darkened, electrical.code),
            )
    return get_event(store, reference)


def transition_event(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    on_date: str | None = None,
    at_min: int | None = None,
) -> PowerEvent:
    """Investigate, restore or close a power event.

    Restoring the last darkening event re-energises the section
    unless an isolation permit still holds it earthed; restoring a
    degrading event returns a degraded section to energised on the
    same condition.
    """
    wanted = values.require_choice(target, EVENT_STATUSES, field="status")
    day = values.parse_date(on_date, field="on") if on_date else None
    minute = values.int_range(at_min, "at_min", 0, 1439) if at_min is not None else None
    if wanted == "restored" and (day is None or minute is None):
        raise ValidationError("restoring a power event needs a date and time", code="event_moment")
    with store.mutation(actor) as who:
        event = get_event(store, reference)
        require_transition(
            f"power event {event.reference}", event.status, wanted, _EVENT_TRANSITIONS
        )
        if wanted == "restored":
            if day is not None and day.isoformat() < event.occurred_on:
                raise ValidationError(
                    "a power event cannot be restored before it occurred", code="event_moment"
                )
            store.execute(
                "UPDATE power_events SET status = 'restored', restored_on = ?, "
                "restored_min = ? WHERE reference = ?",
                (day.isoformat() if day else None, minute, event.reference),
            )
            electrical = electrification.get_electrical(store, event.electrical_code)
            if not electrical.active_permits and electrical.status in ("isolated", "degraded"):
                still_dark = store.scalar_int(
                    "SELECT COUNT(*) AS n FROM power_events WHERE electrical_code = ? "
                    "AND status IN ('open', 'investigating') AND kind IN "
                    "('dewirement', 'outage', 'arc_flash')",
                    (electrical.code,),
                    "n",
                )
                still_degraded = store.scalar_int(
                    "SELECT COUNT(*) AS n FROM power_events WHERE electrical_code = ? "
                    "AND status IN ('open', 'investigating')",
                    (electrical.code,),
                    "n",
                )
                settled = (
                    "isolated" if still_dark else "degraded" if still_degraded else "energised"
                )
                store.execute(
                    "UPDATE electrical_sections SET status = ? WHERE code = ?",
                    (settled, electrical.code),
                )
        else:
            store.execute(
                "UPDATE power_events SET status = ? WHERE reference = ?",
                (wanted, event.reference),
            )
        store.audit(
            who,
            f"power.event_{wanted}",
            "power_event",
            event.reference,
            f"{event.status}->{wanted} {event.electrical_code}",
        )
    return get_event(store, reference)


def degraded_working(store: Store, *, on_date: str | None = None) -> values.Report:
    """Sections that cannot take full electric service right now.

    Every non-retired electrical section that is isolated, degraded
    or fed by an offline/degraded feeder, with the permits and open
    events holding it there and the working rule that follows:
    no electric trains, reduced current, or diesel substitution.
    """
    day = values.date_or_today(on_date, field="on")
    entries: list[values.Report] = []
    for electrical in electrification.list_electrical(store):
        if electrical.status == "retired" or (electrical.live and electrical.status == "energised"):
            continue
        if electrical.kind == "neutral":
            continue
        if electrical.status == "isolated" or electrical.feeder_status == "offline":
            rule = "no electric trains; diesel substitution or bustitution"
        else:
            rule = "reduced current; stagger departures and cap formation power"
        entries.append(
            {
                "electrical": electrical.code,
                "kind": electrical.kind,
                "section": electrical.section,
                "status": electrical.status,
                "feeder": electrical.feeder_code,
                "feeder_status": electrical.feeder_status,
                "active_permits": electrical.active_permits,
                "open_events": electrical.open_events,
                "working_rule": rule,
            }
        )
    return {
        "as_of": day.isoformat(),
        "degraded_sections": entries,
        "count": len(entries),
        "partial": bool(entries),
    }

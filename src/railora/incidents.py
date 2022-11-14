"""Incident recording, follow-up actions and delay propagation.

An incident is reported against a service with a delay in minutes. The
propagation estimate walks the remaining stops: each leg has recovery slack
(scheduled running time minus the speed-limit minimum), and delay is
absorbed by slack before it reaches the next arrival. The estimate is
derived from the timetable every time, never stored, so a retimed service
re-estimates honestly.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from railora import network, records, timetable
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.records import get_one
from railora.store import Store, utc_now_iso
from railora.values import (
    format_clock,
    parse_date,
    require_choice,
    require_int_range,
    require_text,
)

INCIDENT_CATEGORIES = ("signal", "track", "stock", "crew", "weather", "other")
SEVERITIES = ("minor", "major", "critical")
INCIDENT_STATUSES = ("open", "investigating", "resolved")
ACTION_STATUSES = ("open", "done", "cancelled")
_INCIDENT_TRANSITIONS: Transitions = {
    "open": ("investigating", "resolved"),
    "investigating": ("resolved",),
    "resolved": (),
}


@dataclass(frozen=True)
class Incident(records.Record):
    id: int
    service_code: str
    service_date: str
    category: str
    severity: str
    delay_min: int
    at_station: str | None
    description: str
    status: str
    reported_by: str


@dataclass(frozen=True)
class IncidentAction(records.Record):
    id: int
    incident_id: int
    title: str
    owner: str
    due_date: str
    status: str
    created_by: str
    created_at: str
    closed_by: str | None
    closed_at: str | None


_INCIDENT_SELECT = (
    "SELECT i.*, s.code AS service_code, s.service_date AS service_date "
    "FROM incidents i JOIN services s ON s.id = i.service_id "
)


_from_row = records.row_factory(Incident)


def get_incident(store: Store, incident_id: int) -> Incident:
    return get_one(store, _INCIDENT_SELECT + "WHERE i.id = ?", incident_id, _from_row, "incident")


def report_incident(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    *,
    category: str,
    severity: str,
    delay_min: int,
    description: str,
    at_station: str | None = None,
) -> Incident:
    chosen_category = require_choice(category, INCIDENT_CATEGORIES, field="category")
    chosen_severity = require_choice(severity, SEVERITIES, field="severity")
    delay = require_int_range(delay_min, field="delay_min", minimum=0, maximum=10000)
    text = require_text(description, field="description", max_length=500)
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        station_code = None
        if at_station is not None:
            station_code = network.get_station(store, at_station).code
        incident_id = store.insert_id(
            "INSERT INTO incidents(service_id, category, severity, delay_min, at_station, "
            "description, status, reported_by, reported_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                service.id,
                chosen_category,
                chosen_severity,
                delay,
                station_code,
                text,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "incident.report",
            "incident",
            str(incident_id),
            f"{service.ref} +{delay}m",
        )
    return get_incident(store, incident_id)


def transition_incident(store: Store, actor: str | None, incident_id: int, target: str) -> Incident:
    wanted = require_choice(target, INCIDENT_STATUSES, field="status")
    with store.mutation(actor) as who:
        incident = get_incident(store, incident_id)
        require_transition(
            f"incident {incident.id}", incident.status, wanted, _INCIDENT_TRANSITIONS
        )
        if wanted == "resolved" and incident.severity == "critical":
            approved = store.scalar_int(
                "SELECT COUNT(*) AS n FROM incident_reviews "
                "WHERE incident_id = ? AND status = 'approved'",
                (incident.id,),
                "n",
            )
            if not approved:
                raise ConflictError(
                    f"critical incident {incident.id} needs an approved "
                    "root-cause review before resolving",
                    code="incident_review_required",
                )
        if wanted == "resolved":
            open_actions = _open_action_count(store, incident.id)
            if open_actions:
                raise ConflictError(
                    f"incident {incident.id} has {open_actions} open follow-up "
                    "action(s); close them before resolving",
                    code="incident_open_actions",
                )
        store.execute(
            "UPDATE incidents SET status = ?, "
            "resolved_by = CASE WHEN ? = 'resolved' THEN ? ELSE resolved_by END, "
            "resolved_at = CASE WHEN ? = 'resolved' THEN ? ELSE resolved_at END "
            "WHERE id = ?",
            (wanted, wanted, who, wanted, utc_now_iso(), incident.id),
        )
        store.audit(
            who,
            f"incident.{wanted}",
            "incident",
            str(incident.id),
            f"{incident.status}->{wanted}",
        )
    return get_incident(store, incident_id)


def _open_action_count(store: Store, incident_id: int) -> int:
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM incident_actions WHERE incident_id = ? AND status = 'open'",
        (incident_id,),
        "n",
    )


_action_from_row = records.row_factory(IncidentAction)


def get_action(store: Store, action_id: int) -> IncidentAction:
    return get_one(
        store,
        "SELECT * FROM incident_actions WHERE id = ?",
        action_id,
        _action_from_row,
        "incident action",
    )


def add_action(
    store: Store,
    actor: str | None,
    incident_id: int,
    *,
    title: str,
    owner: str,
    due_date: str,
) -> IncidentAction:
    """Record a follow-up action; a resolved incident takes no new ones."""
    action_title = require_text(title, field="title", max_length=200)
    action_owner = require_text(owner, field="owner", max_length=80)
    due = parse_date(due_date, field="due date").isoformat()
    with store.mutation(actor) as who:
        incident = get_incident(store, incident_id)
        if incident.status == "resolved":
            raise StateError(
                f"incident {incident.id} is resolved; reopening is not supported, "
                "report a new incident instead",
                code="incident_resolved",
            )
        action_id = store.insert_id(
            "INSERT INTO incident_actions"
            "(incident_id, title, owner, due_date, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, 'open', ?, ?)",
            (incident.id, action_title, action_owner, due, who, utc_now_iso()),
        )
        store.audit(who, "incident.action_add", "incident_action", str(action_id), action_title)
    return get_action(store, action_id)


def transition_action(
    store: Store, actor: str | None, action_id: int, target: str
) -> IncidentAction:
    wanted = require_choice(target, ("done", "cancelled"), field="status")
    with store.mutation(actor) as who:
        action = get_action(store, action_id)
        if action.status != "open":
            raise StateError(
                f"action {action.id} is already {action.status}",
                code="incident_action_closed",
            )
        store.execute(
            "UPDATE incident_actions SET status = ?, closed_by = ?, closed_at = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), action.id),
        )
        store.audit(
            who,
            f"incident.action_{wanted}",
            "incident_action",
            str(action.id),
            action.title,
        )
    return get_action(store, action_id)


def list_actions(
    store: Store, incident_id: int, *, status: str | None = None
) -> list[IncidentAction]:
    incident = get_incident(store, incident_id)
    wanted = require_choice(status, ACTION_STATUSES, field="status") if status else None
    return store.query(
        "SELECT * FROM incident_actions WHERE incident_id = ? "
        "AND (? IS NULL OR status = ?) ORDER BY due_date, id",
        (incident.id, wanted, wanted),
        _action_from_row,
    )


def overdue_actions(store: Store, on_date: str) -> list[dict[str, object]]:
    """Open actions due before ``on_date``, oldest first, with their incident."""
    day = parse_date(on_date, field="date").isoformat()
    return store.query(
        "SELECT a.id AS id, a.incident_id AS incident_id, a.title AS title, "
        "a.owner AS owner, a.due_date AS due_date, "
        "CAST(julianday(?) - julianday(a.due_date) AS INTEGER) AS days_overdue, "
        "s.code AS service, s.service_date AS date, i.category AS category, "
        "i.severity AS severity "
        "FROM incident_actions a "
        "JOIN incidents i ON i.id = a.incident_id "
        "JOIN services s ON s.id = i.service_id "
        "WHERE a.status = 'open' AND a.due_date < ? "
        "ORDER BY a.due_date, a.id",
        (day, day),
        records.dict_factory(
            "id",
            "incident_id",
            "title",
            "owner",
            "due_date",
            "days_overdue",
            "service",
            "date",
            "category",
            "severity",
            int_fields=("id", "incident_id", "days_overdue"),
        ),
    )


_SUMMARY_FIELDS = (
    "incidents",
    "total_delay_min",
    "open_actions",
    "claims",
    "compensation_paid_cents",
)


def _summary_group(row: sqlite3.Row) -> dict[str, object]:
    group = records.dict_factory(
        "category", "severity", "status", *_SUMMARY_FIELDS, int_fields=_SUMMARY_FIELDS
    )(row)
    group["mean_delay_min"] = round(float(row["mean_delay"]), 1)
    return group


def incident_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Incidents by category/severity/status with delay, action and claim counts."""
    incident_report, _groups = records.range_report(
        store,
        "SELECT i.category AS category, i.severity AS severity, i.status AS status, "
        "COUNT(*) AS incidents, COALESCE(SUM(i.delay_min), 0) AS total_delay_min, "
        "COALESCE(AVG(i.delay_min), 0) AS mean_delay, "
        "(SELECT COUNT(*) FROM incident_actions a "
        " JOIN incidents i2 ON i2.id = a.incident_id "
        " JOIN services s2 ON s2.id = i2.service_id "
        " WHERE a.status = 'open' AND i2.category = i.category "
        " AND i2.severity = i.severity AND i2.status = i.status "
        " AND s2.service_date BETWEEN ? AND ?) AS open_actions, "
        "(SELECT COUNT(*) FROM compensation_claims c "
        " JOIN incidents i3 ON i3.id = c.incident_id "
        " JOIN services s3 ON s3.id = i3.service_id "
        " WHERE c.status <> 'rejected' AND i3.category = i.category "
        " AND i3.severity = i.severity AND i3.status = i.status "
        " AND s3.service_date BETWEEN ? AND ?) AS claims, "
        "(SELECT COALESCE(SUM(c.amount_cents), 0) FROM compensation_claims c "
        " JOIN incidents i4 ON i4.id = c.incident_id "
        " JOIN services s4 ON s4.id = i4.service_id "
        " WHERE c.status = 'paid' AND i4.category = i.category "
        " AND i4.severity = i.severity AND i4.status = i.status "
        " AND s4.service_date BETWEEN ? AND ?) AS compensation_paid_cents "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY i.category, i.severity, i.status "
        "ORDER BY i.category, i.severity, i.status",
        from_date,
        to_date,
        range_repeats=4,
        factory=_summary_group,
        total_fields=_SUMMARY_FIELDS,
    )
    return incident_report


def list_incidents(
    store: Store, *, status: str | None = None, service_code: str | None = None
) -> list[Incident]:
    wanted = require_choice(status, INCIDENT_STATUSES, field="status") if status else None
    return store.query(
        _INCIDENT_SELECT + "WHERE (? IS NULL OR i.status = ?) AND (? IS NULL OR s.code = ?) "
        "ORDER BY i.id DESC",
        (wanted, wanted, service_code, service_code),
        _from_row,
    )


def delay_propagation(store: Store, incident: Incident) -> list[dict[str, object]]:
    """Estimated arrival delay at each stop from the incident station onward.

    Recovery slack on a leg is scheduled time minus the speed-limit minimum;
    delay shrinks by that slack (never below zero) before the next arrival.
    """
    service = timetable.service_of(store, incident)
    stops = service.stops
    start_index = next(
        (index for index, stop in enumerate(stops) if stop.station_code == incident.at_station),
        0,
    )
    delay = float(incident.delay_min)
    propagation_sections = network.sections_by_pair(store)
    estimates: list[dict[str, object]] = []
    for index in range(start_index, len(stops)):
        stop = stops[index]
        scheduled = stop.arrival_min if stop.arrival_min is not None else stop.start_min
        estimates.append(
            {
                "station": stop.station_code,
                "scheduled": format_clock(scheduled),
                "estimated": format_clock(scheduled + round(delay)),
                "delay_min": round(delay, 1),
            }
        )
        if index + 1 < len(stops):
            delay = max(0.0, delay - _leg_slack(propagation_sections, stop, stops[index + 1]))
    return estimates


def _leg_slack(
    sections: dict[tuple[str, str], network.Section],
    stop: timetable.Stop,
    following: timetable.Stop,
) -> float:
    """Recovery slack on one leg: scheduled running minus the speed minimum."""
    section = sections.get((stop.station_code, following.station_code))
    if section is None or stop.departure_min is None:
        return 0.0
    scheduled_running = following.start_min - stop.departure_min
    return max(0.0, scheduled_running - section.min_running_minutes)

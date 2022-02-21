"""Incident recording and delay propagation along a service.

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

from railora import network, timetable
from railora.errors import NotFoundError, StateError
from railora.store import Store, utc_now_iso
from railora.values import format_clock, require_choice, require_int_range, require_text

INCIDENT_CATEGORIES = ("signal", "track", "stock", "crew", "weather", "other")
SEVERITIES = ("minor", "major", "critical")
INCIDENT_STATUSES = ("open", "investigating", "resolved")
_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "resolved"),
    "investigating": ("resolved",),
    "resolved": (),
}


@dataclass(frozen=True)
class Incident:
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

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "service": self.service_code,
            "date": self.service_date,
            "category": self.category,
            "severity": self.severity,
            "delay_min": self.delay_min,
            "at_station": self.at_station,
            "description": self.description,
            "status": self.status,
            "reported_by": self.reported_by,
        }


def _from_row(store: Store, row: sqlite3.Row) -> Incident:
    service = store.fetchone(
        "SELECT code, service_date FROM services WHERE id = ?", (row["service_id"],)
    )
    assert service is not None
    return Incident(
        id=row["id"], service_code=service["code"], service_date=service["service_date"],
        category=row["category"], severity=row["severity"], delay_min=row["delay_min"],
        at_station=row["at_station"], description=row["description"], status=row["status"],
        reported_by=row["reported_by"],
    )


def get_incident(store: Store, incident_id: int) -> Incident:
    row = store.fetchone("SELECT * FROM incidents WHERE id = ?", (incident_id,))
    if row is None:
        raise NotFoundError(f"incident {incident_id} does not exist", code="incident_not_found")
    return _from_row(store, row)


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
        cursor = store.execute(
            "INSERT INTO incidents(service_id, category, severity, delay_min, at_station, "
            "description, status, reported_by, reported_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (service.id, chosen_category, chosen_severity, delay, station_code, text, who,
             utc_now_iso()),
        )
        incident_id = int(cursor.lastrowid or 0)
        store.audit(
            who, "incident.report", "incident", str(incident_id),
            f"{service.code}@{service.service_date} +{delay}m",
        )
    return get_incident(store, incident_id)


def transition_incident(
    store: Store, actor: str | None, incident_id: int, target: str
) -> Incident:
    wanted = require_choice(target, INCIDENT_STATUSES, field="status")
    with store.mutation(actor) as who:
        incident = get_incident(store, incident_id)
        if wanted not in _TRANSITIONS[incident.status]:
            raise StateError(
                f"incident {incident.id} cannot go from {incident.status} to {wanted}",
                code="illegal_transition",
            )
        if wanted == "resolved":
            store.execute(
                "UPDATE incidents SET status = 'resolved', resolved_by = ?, "
                "resolved_at = ? WHERE id = ?",
                (who, utc_now_iso(), incident.id),
            )
        else:
            store.execute(
                "UPDATE incidents SET status = ? WHERE id = ?", (wanted, incident.id)
            )
        store.audit(
            who, f"incident.{wanted}", "incident", str(incident.id),
            f"{incident.status}->{wanted}",
        )
    return get_incident(store, incident_id)


def list_incidents(
    store: Store, *, status: str | None = None, service_code: str | None = None
) -> list[Incident]:
    wanted = require_choice(status, INCIDENT_STATUSES, field="status") if status else None
    rows = store.fetchall(
        "SELECT i.* FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE (? IS NULL OR i.status = ?) AND (? IS NULL OR s.code = ?) "
        "ORDER BY i.id DESC",
        (wanted, wanted, service_code, service_code),
    )
    return [_from_row(store, row) for row in rows]


def delay_propagation(store: Store, incident: Incident) -> list[dict[str, object]]:
    """Estimated arrival delay at each stop from the incident station onward.

    Recovery slack on a leg is scheduled time minus the speed-limit minimum;
    delay shrinks by that slack (never below zero) before the next arrival.
    """
    service = timetable.get_service(store, incident.service_code, incident.service_date)
    stops = service.stops
    start_index = 0
    if incident.at_station is not None:
        for index, stop in enumerate(stops):
            if stop.station_code == incident.at_station:
                start_index = index
                break
    delay = float(incident.delay_min)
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
            following = stops[index + 1]
            section = network.section_between(store, stop.station_code, following.station_code)
            if section is not None and stop.departure_min is not None:
                scheduled_running = following.start_min - stop.departure_min
                slack = max(0.0, scheduled_running - section.min_running_minutes)
                delay = max(0.0, delay - slack)
    return estimates

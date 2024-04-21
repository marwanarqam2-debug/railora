"""Interchange files: CSV exports, export/import files, backup, restore.

Split from the JSON import/export mapping in railora.interchange at
the seam between data shape and files on disk: everything here
touches a path. CSV cells are neutralised against spreadsheet
formula injection, backups use SQLite's online backup into an
owner-only file, and restore validates integrity before it touches
the target. Names are re-exported from railora.interchange so
existing callers keep one import.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path
from typing import Any

from railora import (
    diagram_legs,
    diagrams,
    electrification,
    network,
    passenger_notices,
    power_feeders,
    running,
    structures,
    tickets,
    values,
    weather,
    weather_restrictions,
    weather_seasons,
    weather_treatment,
)
from railora.errors import StorageError, ValidationError
from railora.store import Store


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported text cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


EXPORT_FORMAT = "railora-export"
EXPORT_VERSION = 1


_READING_CSV_COLUMNS = (
    "reference",
    "kind",
    "phenomenon",
    "severity",
    "place",
    "valid_on",
    "start_min",
    "end_min",
    "temp_tenths_c",
    "wind_kmh",
    "gust_kmh",
    "precip_tenths_mm",
    "snow_cm",
    "visibility_m",
    "adhesion_risk",
    "status",
    "source",
)


def export_network(store: Store) -> values.Report:
    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "stations": [station.to_dict() for station in network.list_stations(store)],
        "sections": [
            {
                "from": section.from_code,
                "to": section.to_code,
                "length_m": section.length_m,
                "tracks": section.tracks,
                "max_speed_kmh": section.max_speed_kmh,
                "electrified": section.electrified,
            }
            for section in network.list_sections(store)
        ],
        "fares": [fare.to_dict() for fare in tickets.list_fares(store)],
        "weather_readings": [
            {
                "kind": reading.kind,
                "phenomenon": reading.phenomenon,
                "severity": reading.severity,
                "valid_on": reading.valid_on,
                "start_min": reading.start_min,
                "end_min": reading.end_min,
                "station_code": reading.station_code,
                "section_from": reading.section.split("-")[0] if reading.section else None,
                "section_to": reading.section.split("-")[1] if reading.section else None,
                "source": reading.source,
                "temp_tenths_c": reading.temp_tenths_c,
                "wind_kmh": reading.wind_kmh,
                "gust_kmh": reading.gust_kmh,
                "precip_tenths_mm": reading.precip_tenths_mm,
                "snow_cm": reading.snow_cm,
                "visibility_m": reading.visibility_m,
                "adhesion_risk": reading.adhesion_risk,
            }
            for reading in weather.list_readings(store, status="active")
        ],
        "structures": [
            {
                "code": structure.code,
                "kind": structure.kind,
                "name": structure.name,
                "section_from": structure.section.split("-")[0],
                "section_to": structure.section.split("-")[1],
                "chainage_m": structure.chainage_m,
                "length_m": structure.length_m,
                "max_axle_tenths_t": structure.max_axle_tenths_t,
                "span_m": structure.span_m,
                "height_m": structure.height_m,
                "clearance_mm": structure.clearance_mm,
                "width_mm": structure.width_mm,
                "gauge_mm": structure.gauge_mm,
                "built_on": structure.built_on,
                "condition_grade": structure.condition_grade,
                "asset_code": structure.asset_code,
                "watercourse": structure.watercourse,
            }
            for structure in structures.list_structures(store)
            if structure.status != "retired"
        ],
        "feeder_stations": [
            {
                "code": feeder.code,
                "name": feeder.name,
                "station_code": feeder.station_code,
                "supply_voltage_v": feeder.supply_voltage_v,
                "capacity_kw": feeder.capacity_kw,
                "firm_capacity_kw": feeder.firm_capacity_kw,
                "condition_grade": feeder.condition_grade,
                "commissioned_on": feeder.commissioned_on,
            }
            for feeder in power_feeders.list_feeders(store)
            if feeder.status != "retired"
        ],
        "electrical_sections": [
            {
                "code": electrical.code,
                "kind": electrical.kind,
                "name": electrical.name,
                "section_from": electrical.section.split("-")[0],
                "section_to": electrical.section.split("-")[1],
                "start_chainage_m": electrical.start_chainage_m,
                "end_chainage_m": electrical.end_chainage_m,
                "feeder_code": electrical.feeder_code,
                "voltage_v": electrical.voltage_v,
                "max_current_a": electrical.max_current_a,
                "contact_height_mm": electrical.contact_height_mm,
                "condition_grade": electrical.condition_grade,
                "asset_code": electrical.asset_code,
            }
            for electrical in electrification.list_electrical(store)
            if electrical.status != "retired"
        ],
        "unit_diagrams": [
            {
                "unit_code": diagram.unit_code,
                "diagram_date": diagram.diagram_date,
                "start_station": diagram.start_station,
                "kind": diagram.kind,
                "disruption_reference": diagram.disruption_reference,
                "end_station": diagram.end_station,
                "depot_code": diagram.depot_code,
                "min_turnaround_min": diagram.min_turnaround_min,
                "required_seats": diagram.required_seats,
                "notes": diagram.notes,
            }
            for diagram in diagrams.list_diagrams(store)
            if diagram.status != "cancelled"
        ],
        "diagram_legs": [
            {
                "unit_code": diagram.unit_code,
                "diagram_date": diagram.diagram_date,
                "diagram_kind": diagram.kind,
                "leg_kind": leg.leg_kind,
                "service_code": leg.service_code,
                "from_station": leg.from_station,
                "to_station": leg.to_station,
                "starts_min": leg.starts_min,
                "ends_min": leg.ends_min,
                "depot_code": leg.depot_code,
                "road_code": leg.road_code,
                "planned_seats": leg.planned_seats,
                "planned_units": leg.planned_units,
                "distance_m": leg.distance_m,
                "notes": leg.notes,
            }
            for diagram in diagrams.list_diagrams(store)
            if diagram.status != "cancelled"
            for leg in diagram_legs.diagram_legs(store, diagram)
        ],
        "running_records": [
            {
                "service_code": record.service_code,
                "service_date": record.service_date,
                "stop_seq": record.stop_seq,
                "event_kind": record.event_kind,
                "actual_min": record.actual_min,
                "reason": record.reason,
                "source": record.source,
                "note": record.note,
            }
            for record in running.list_records(store, status="live")
        ],
        "passenger_notices": [
            {
                "headline": notice.headline,
                "body": notice.body,
                "channel": notice.channel,
                "valid_on": notice.valid_on,
                "valid_from_min": notice.valid_from_min,
                "valid_to_min": notice.valid_to_min,
                "severity": notice.severity,
                "station_code": notice.station_code,
                "service_code": notice.service_code,
                "service_date": notice.service_date,
                "disruption_reference": notice.disruption_reference,
                "weather_notice_reference": notice.weather_notice_reference,
            }
            for notice in passenger_notices.list_notices(store)
            if notice.status in ("draft", "published")
        ],
        "seasonal_plans": [
            {
                "code": plan.code,
                "kind": plan.kind,
                "name": plan.name,
                "valid_from": plan.valid_from,
                "valid_to": plan.valid_to,
                "status": plan.status,
                "trigger_phenomenon": plan.trigger_phenomenon,
                "trigger_severity": plan.trigger_severity,
                "adhesion_risk_at_least": plan.adhesion_risk_at_least,
                "temp_at_least_tenths": plan.temp_at_least_tenths,
                "temp_at_most_tenths": plan.temp_at_most_tenths,
                "gust_at_least_kmh": plan.gust_at_least_kmh,
                "precip_at_least_tenths_mm": plan.precip_at_least_tenths_mm,
                "speed_cap_kmh": plan.speed_cap_kmh,
                "extra_minutes_per_leg": plan.extra_minutes_per_leg,
                "treatment_interval_days": plan.treatment_interval_days,
            }
            for plan in weather_seasons.list_plans(store)
            if plan.status != "retired"
        ],
    }


def export_stations_csv(store: Store) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["code", "name", "platforms", "zone", "step_free", "opened_on"])
    for station in network.list_stations(store):
        writer.writerow(
            [
                csv_safe(value)
                for value in (
                    station.code,
                    station.name,
                    station.platforms,
                    station.zone,
                    int(station.step_free),
                    station.opened_on or "",
                )
            ]
        )
    return buffer.getvalue()


def write_export(store: Store, path: str | Path, *, csv_stations: bool = False) -> values.Report:
    target = Path(path)
    try:
        if csv_stations:
            target.write_text(export_stations_csv(store), encoding="utf-8")
        else:
            target.write_text(
                json.dumps(export_network(store), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
    except OSError as exc:
        raise StorageError(f"cannot write export {target}: {exc}") from exc
    return {"path": str(target), "bytes": target.stat().st_size}


def read_import(path: str | Path) -> Any:
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise StorageError(f"cannot read import {source}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"import file is not valid JSON: {exc}", code="bad_json") from exc


def backup(store: Store, path: str | Path) -> values.Report:
    target = Path(path)
    if target.exists():
        raise StorageError(f"backup target {target} already exists; refusing to overwrite")
    try:
        destination = sqlite3.connect(str(target))
        try:
            store.backup_to(destination)
        finally:
            destination.close()
        target.chmod(0o600)
    except (sqlite3.Error, OSError) as exc:
        raise StorageError(f"backup failed: {exc}") from exc
    return {
        "path": str(target),
        "bytes": target.stat().st_size,
        "schema_version": store.schema_version,
    }


def restore(
    backup_path: str | Path, target_path: str | Path, *, force: bool = False
) -> values.Report:
    source = Path(backup_path)
    target = Path(target_path)
    if not source.exists():
        raise StorageError(f"backup {source} does not exist")
    if target.exists() and not force:
        raise StorageError(f"target {target} already exists; pass --force to replace it")
    # Validate the backup before touching the target: a corrupt backup must
    # never destroy a working database.
    try:
        probe = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        try:
            integrity = probe.execute("PRAGMA integrity_check").fetchone()[0]
            version = probe.execute("PRAGMA user_version").fetchone()[0]
        finally:
            probe.close()
    except sqlite3.Error as exc:
        raise StorageError(f"backup {source} is not a readable database: {exc}") from exc
    if integrity != "ok":
        raise StorageError(f"backup {source} failed integrity check: {integrity}")
    try:
        source_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        try:
            destination = sqlite3.connect(str(target))
            try:
                source_conn.backup(destination)
            finally:
                destination.close()
        finally:
            source_conn.close()
        target.chmod(0o600)
    except (sqlite3.Error, OSError) as exc:
        raise StorageError(f"restore failed: {exc}") from exc
    return {"path": str(target), "schema_version": int(version), "integrity": integrity}


def export_weather_csv(store: Store, kind: str) -> str:
    """One weather register as CSV an operator can open in a spreadsheet.

    Readings, restrictions and treatment runs each export their
    register columns in register order; text cells are formula-safe
    like the station export.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    if kind == "readings":
        writer.writerow(_READING_CSV_COLUMNS)
        for reading in weather.list_readings(store):
            writer.writerow(
                [
                    csv_safe(value)
                    for value in (
                        reading.reference,
                        reading.kind,
                        reading.phenomenon,
                        reading.severity,
                        reading.place,
                        reading.valid_on,
                        reading.start_min,
                        reading.end_min,
                        reading.temp_tenths_c if reading.temp_tenths_c is not None else "",
                        reading.wind_kmh if reading.wind_kmh is not None else "",
                        reading.gust_kmh if reading.gust_kmh is not None else "",
                        reading.precip_tenths_mm if reading.precip_tenths_mm is not None else "",
                        reading.snow_cm if reading.snow_cm is not None else "",
                        reading.visibility_m if reading.visibility_m is not None else "",
                        reading.adhesion_risk if reading.adhesion_risk is not None else "",
                        reading.status,
                        reading.source,
                    )
                ]
            )
    elif kind == "restrictions":
        writer.writerow(
            [
                "reference",
                "kind",
                "phenomenon",
                "section",
                "limit_kmh",
                "imposed_on",
                "imposed_min",
                "expires_on",
                "expires_min",
                "status",
                "reason",
            ]
        )
        for row in weather_restrictions.list_restrictions(store):
            writer.writerow(
                [
                    csv_safe(value)
                    for value in (
                        row.reference,
                        row.kind,
                        row.phenomenon,
                        row.section,
                        row.limit_kmh if row.limit_kmh is not None else "",
                        row.imposed_on,
                        row.imposed_min,
                        row.expires_on,
                        row.expires_min,
                        row.status,
                        row.reason,
                    )
                ]
            )
    elif kind == "treatment":
        writer.writerow(
            [
                "reference",
                "kind",
                "section",
                "run_on",
                "start_min",
                "end_min",
                "unit",
                "driver",
                "status",
                "sand_kg",
            ]
        )
        for run in weather_treatment.list_runs(store):
            writer.writerow(
                [
                    csv_safe(value)
                    for value in (
                        run.reference,
                        run.kind,
                        run.section,
                        run.run_on,
                        run.start_min,
                        run.end_min,
                        run.unit_code,
                        run.driver_code,
                        run.status,
                        run.sand_kg,
                    )
                ]
            )
    else:
        raise ValidationError(
            f"weather csv kind must be readings, restrictions or treatment, not {kind!r}",
            code="weather_csv_kind",
        )
    return buffer.getvalue()

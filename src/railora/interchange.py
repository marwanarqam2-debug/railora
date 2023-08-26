"""Import, export, backup and restore.

Exports are plain JSON/CSV an operator can read and diff. Imports apply in
one transaction with a savepoint per row: a bad row is reported by number
with its typed error and skipped, good rows commit, and a crash rolls the
whole file back. Unknown fields in an import row are refused, never
silently ignored. Backups use SQLite's online backup into an owner-only
file; restore validates integrity before it touches the target.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from railora import (
    network,
    tickets,
    weather,
    weather_restrictions,
    weather_seasons,
    weather_treatment,
)
from railora.errors import RailoraError, StorageError, ValidationError, require_actor
from railora.store import Store

EXPORT_FORMAT = "railora-export"
EXPORT_VERSION = 1
_STATION_FIELDS = {"code", "name", "platforms", "zone", "step_free", "opened_on"}
_SECTION_FIELDS = {"from", "to", "length_m", "tracks", "max_speed_kmh", "electrified"}
_READING_FIELDS = {
    "kind",
    "phenomenon",
    "severity",
    "valid_on",
    "start_min",
    "end_min",
    "station_code",
    "section_from",
    "section_to",
    "source",
    "temp_tenths_c",
    "wind_kmh",
    "gust_kmh",
    "precip_tenths_mm",
    "snow_cm",
    "visibility_m",
    "adhesion_risk",
}
_PLAN_FIELDS = {
    "code",
    "kind",
    "name",
    "valid_from",
    "valid_to",
    "status",
    "trigger_phenomenon",
    "trigger_severity",
    "adhesion_risk_at_least",
    "temp_at_least_tenths",
    "temp_at_most_tenths",
    "gust_at_least_kmh",
    "precip_at_least_tenths_mm",
    "speed_cap_kmh",
    "extra_minutes_per_leg",
    "treatment_interval_days",
}


def export_network(store: Store) -> dict[str, object]:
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


def _require_row_object(row: Any, kind: str, index: int) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise ValidationError(f"{kind} row {index} must be an object")
    return row


def _reject_unknown(row: dict[str, Any], allowed: set[str], kind: str, index: int) -> None:
    unknown = sorted(set(row) - allowed)
    if unknown:
        raise ValidationError(
            f"{kind} row {index} has unknown fields: {', '.join(unknown)}",
            code="unknown_field",
        )


def _import_rows(
    store: Store,
    kind: str,
    rows: list[Any],
    fields: set[str],
    add: Callable[[dict[str, Any]], None],
) -> tuple[int, list[dict[str, object]]]:
    """Apply one kind of import row, savepoint per row, errors by number."""
    imported = 0
    errors: list[dict[str, object]] = []
    for index, raw in enumerate(rows, 1):
        try:
            with store.savepoint(f"{kind}_{index}"):
                row = _require_row_object(raw, kind, index)
                _reject_unknown(row, fields, kind, index)
                add(row)
            imported += 1
        except (RailoraError, KeyError, TypeError, ValueError) as exc:
            errors.append({"kind": kind, "row": index, "error": _error_text(exc)})
    return imported, errors


def import_network(store: Store, actor: str | None, payload: Any) -> dict[str, object]:
    """Import stations and sections; per-row failures are reported, not fatal.

    The result carries ``partial: true`` when any row failed, so the CLI can
    answer with exit 1 instead of presenting a partial import as success.
    """
    who = require_actor(actor)
    if not isinstance(payload, dict):
        raise ValidationError("import payload must be a JSON object")
    if payload.get("format") != EXPORT_FORMAT:
        raise ValidationError(f"import format must be {EXPORT_FORMAT!r}", code="bad_format")
    if payload.get("version") != EXPORT_VERSION:
        raise ValidationError(
            f"unsupported export version {payload.get('version')!r}", code="bad_version"
        )
    stations = payload.get("stations", [])
    sections = payload.get("sections", [])
    readings = payload.get("weather_readings", [])
    plans = payload.get("seasonal_plans", [])
    if not all(isinstance(rows, list) for rows in (stations, sections, readings, plans)):
        raise ValidationError(
            "stations, sections, weather_readings and seasonal_plans must be arrays"
        )
    imported = {"stations": 0, "sections": 0, "weather_readings": 0, "seasonal_plans": 0}
    errors: list[dict[str, object]] = []

    def add_station(row: dict[str, Any]) -> None:
        network.add_station(
            store,
            who,
            str(row["code"]),
            str(row["name"]),
            platforms=int(row["platforms"]),
            zone=int(row.get("zone", 1)),
            step_free=bool(row.get("step_free", False)),
            opened_on=row.get("opened_on"),
        )

    def add_section(row: dict[str, Any]) -> None:
        network.add_section(
            store,
            who,
            str(row["from"]),
            str(row["to"]),
            length_m=int(row["length_m"]),
            tracks=int(row.get("tracks", 2)),
            max_speed_kmh=int(row.get("max_speed_kmh", 100)),
            electrified=bool(row.get("electrified", False)),
        )

    def add_reading(row: dict[str, Any]) -> None:
        weather.record_reading(
            store,
            who,
            kind=str(row["kind"]),
            phenomenon=str(row["phenomenon"]),
            severity=str(row["severity"]),
            valid_on=str(row["valid_on"]),
            start_min=int(row["start_min"]),
            end_min=int(row["end_min"]),
            station_code=row.get("station_code"),
            section_from=row.get("section_from"),
            section_to=row.get("section_to"),
            source=str(row.get("source", "")),
            temp_tenths_c=row.get("temp_tenths_c"),
            wind_kmh=row.get("wind_kmh"),
            gust_kmh=row.get("gust_kmh"),
            precip_tenths_mm=row.get("precip_tenths_mm"),
            snow_cm=row.get("snow_cm"),
            visibility_m=row.get("visibility_m"),
            adhesion_risk=row.get("adhesion_risk"),
        )

    def add_plan(row: dict[str, Any]) -> None:
        # Plans land as drafts: approval is a second person's act in
        # the receiving railway, not something an import file grants.
        weather_seasons.create_plan(
            store,
            who,
            str(row["code"]),
            kind=str(row["kind"]),
            name=str(row["name"]),
            valid_from=str(row["valid_from"]),
            valid_to=str(row["valid_to"]),
            trigger_phenomenon=str(row["trigger_phenomenon"]),
            trigger_severity=str(row.get("trigger_severity", "major")),
            adhesion_risk_at_least=row.get("adhesion_risk_at_least"),
            temp_at_least_tenths=row.get("temp_at_least_tenths"),
            temp_at_most_tenths=row.get("temp_at_most_tenths"),
            gust_at_least_kmh=row.get("gust_at_least_kmh"),
            precip_at_least_tenths_mm=row.get("precip_at_least_tenths_mm"),
            speed_cap_kmh=row.get("speed_cap_kmh"),
            extra_minutes_per_leg=int(row.get("extra_minutes_per_leg", 0)),
            treatment_interval_days=row.get("treatment_interval_days"),
        )

    with store.transaction():
        for kind, rows, fields, add in (
            ("station", stations, _STATION_FIELDS, add_station),
            ("section", sections, _SECTION_FIELDS, add_section),
            ("weather_reading", readings, _READING_FIELDS, add_reading),
            ("seasonal_plan", plans, _PLAN_FIELDS, add_plan),
        ):
            imported[f"{kind}s"], kind_errors = _import_rows(store, kind, rows, fields, add)
            errors.extend(kind_errors)
    return {"imported": imported, "errors": errors, "partial": bool(errors)}


def _error_text(exc: BaseException) -> str:
    if isinstance(exc, RailoraError):
        return f"{exc.code}: {exc.message}"
    if isinstance(exc, KeyError):
        return f"missing_field: {exc.args[0]}"
    return f"invalid_row: {exc}"


def _csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported text cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_stations_csv(store: Store) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["code", "name", "platforms", "zone", "step_free", "opened_on"])
    for station in network.list_stations(store):
        writer.writerow(
            [
                _csv_safe(value)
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


def write_export(
    store: Store, path: str | Path, *, csv_stations: bool = False
) -> dict[str, object]:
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


def backup(store: Store, path: str | Path) -> dict[str, object]:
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
) -> dict[str, object]:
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
        writer.writerow(
            [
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
            ]
        )
        for reading in weather.list_readings(store):
            writer.writerow(
                [
                    _csv_safe(value)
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
                    _csv_safe(value)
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
                    _csv_safe(value)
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

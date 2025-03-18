"""Import and export mapping; files, backup and restore alongside.

Exports are plain JSON an operator can read and diff. Imports apply in
one transaction with a savepoint per row: a bad row is reported by number
with its typed error and skipped, good rows commit, and a crash rolls the
whole file back. Re-importing a file is idempotent: a row identical to
one already present (judged against the current export shape, with
station/section defaults filled and a seasonal plan's status ignored,
since plans land as drafts) is counted as skipped, not an error, so a
retried import is a no-op. A row that reuses a code with different
facts still conflicts and is reported. Unknown fields in an import row are refused, never
silently ignored; the full data contract lives in
railora.interchange_contract and can be checked dry with
validate_import before anything is written. CSV exports, export/import files, backup and restore
live in railora.interchange_files and are re-exported here.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from railora import (
    diagram_legs,
    diagrams,
    electrification,
    interchange_contract,
    network,
    passenger_notices,
    power_feeders,
    running,
    structures,
    values,
    weather,
    weather_seasons,
)
from railora.errors import RailoraError, ValidationError, require_actor
from railora.interchange_files import EXPORT_FORMAT as EXPORT_FORMAT
from railora.interchange_files import EXPORT_VERSION as EXPORT_VERSION
from railora.interchange_files import backup as backup
from railora.interchange_files import export_network as export_network
from railora.interchange_files import export_stations_csv as export_stations_csv
from railora.interchange_files import export_weather_csv as export_weather_csv
from railora.interchange_files import read_import as read_import
from railora.interchange_files import restore as restore
from railora.interchange_files import write_export as write_export
from railora.store import Store

_STATION_FIELDS = interchange_contract.STATION_FIELDS
_SECTION_FIELDS = interchange_contract.SECTION_FIELDS
_READING_FIELDS = interchange_contract.READING_FIELDS
_STRUCTURE_FIELDS = interchange_contract.STRUCTURE_FIELDS
_PLAN_FIELDS = interchange_contract.PLAN_FIELDS
_FEEDER_FIELDS = interchange_contract.FEEDER_FIELDS
_ELECTRICAL_FIELDS = interchange_contract.ELECTRICAL_FIELDS
_DIAGRAM_FIELDS = interchange_contract.DIAGRAM_FIELDS
_DIAGRAM_LEG_FIELDS = interchange_contract.DIAGRAM_LEG_FIELDS
_RUNNING_FIELDS = interchange_contract.RUNNING_FIELDS
_PASSENGER_NOTICE_FIELDS = interchange_contract.PASSENGER_NOTICE_FIELDS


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


def _normalised_row(kind: str, row: dict[str, Any]) -> dict[str, Any]:
    """One import/export row in the shape idempotency judges.

    Station and section rows may omit defaulted fields in an
    import file but never in an export, so defaults are filled on
    both sides. A seasonal plan's status is dropped: plans land
    as drafts on import whatever the file says, so status is not
    part of the row's identity.
    """
    normalised = dict(row)
    if kind == "station":
        normalised.setdefault("zone", 1)
        normalised.setdefault("step_free", False)
        normalised.setdefault("opened_on", None)
    elif kind == "section":
        normalised.setdefault("tracks", 2)
        normalised.setdefault("max_speed_kmh", 100)
        normalised.setdefault("electrified", False)
    elif kind == "seasonal_plan":
        normalised.pop("status", None)
    return normalised


def _row_key(kind: str, row: dict[str, Any]) -> str:
    """Canonical identity of a normalised import row.

    Sorted-key JSON is the equality the old list scan judged,
    stated as a hashable key so the seen-set can answer in O(1).
    """
    return json.dumps(_normalised_row(kind, row), sort_keys=True, default=str)


def _import_rows(
    store: Store,
    kind: str,
    rows: list[Any],
    fields: set[str],
    add: Callable[[dict[str, Any]], None],
    existing: list[dict[str, Any]],
) -> tuple[int, int, list[values.Report]]:
    """Apply one kind of import row, savepoint per row, errors by number.

    A row identical to one already present -- or to an earlier
    row in the same file -- is skipped and counted, making a
    retried import a no-op rather than a page of conflicts.
    """
    imported = 0
    skipped = 0
    errors: list[values.Report] = []
    # Canonical JSON keys in a set: idempotency judgement stays
    # O(1) per row instead of scanning every existing row, which
    # made re-importing a large file quadratic.
    seen = {_row_key(kind, row) for row in existing}
    for index, raw in enumerate(rows, 1):
        try:
            row = _require_row_object(raw, kind, index)
            _reject_unknown(row, fields, kind, index)
            key = _row_key(kind, row)
            if key in seen:
                skipped += 1
                continue
            with store.savepoint(f"{kind}_{index}"):
                add(row)
            seen.add(key)
            imported += 1
        except (RailoraError, KeyError, TypeError, ValueError) as exc:
            errors.append({"kind": kind, "row": index, "error": _error_text(exc)})
    return imported, skipped, errors


def import_network(store: Store, actor: str | None, payload: Any) -> values.Report:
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
    structure_rows = payload.get("structures", [])
    feeder_rows = payload.get("feeder_stations", [])
    electrical_rows = payload.get("electrical_sections", [])
    diagram_rows = payload.get("unit_diagrams", [])
    diagram_leg_rows = payload.get("diagram_legs", [])
    running_rows = payload.get("running_records", [])
    notice_rows = payload.get("passenger_notices", [])
    if not all(
        isinstance(rows, list)
        for rows in (
            stations,
            sections,
            readings,
            plans,
            structure_rows,
            feeder_rows,
            electrical_rows,
            diagram_rows,
            diagram_leg_rows,
            running_rows,
            notice_rows,
        )
    ):
        raise ValidationError(
            "stations, sections, weather_readings, seasonal_plans, structures, "
            "feeder_stations, electrical_sections, unit_diagrams, "
            "diagram_legs, running_records and passenger_notices "
            "must be arrays"
        )
    imported = {
        "stations": 0,
        "sections": 0,
        "weather_readings": 0,
        "seasonal_plans": 0,
        "structures": 0,
        "feeder_stations": 0,
        "electrical_sections": 0,
        "unit_diagrams": 0,
        "diagram_legs": 0,
        "running_records": 0,
        "passenger_notices": 0,
    }
    errors: list[values.Report] = []
    skipped = dict.fromkeys(imported, 0)
    # The current export shape is the idempotency yardstick: a row
    # identical to one already present is a retry, not a conflict.
    existing = export_network(store)

    def row_kwargs(row: dict[str, Any], spec: dict[str, tuple[str, Any]]) -> dict[str, Any]:
        """Coerce import row fields to domain kwargs from one spec table.

        Each spec entry is (kind, default): kind text/int/bool/raw,
        default the sentinel ``...`` for a required field. Stating
        the coercion once keeps every adder to its field list.
        """
        kwargs: dict[str, Any] = {}
        for field, (kind, default) in spec.items():
            value = row[field] if default is ... else row.get(field, default)
            if kind == "text":
                value = str(value)
            elif kind == "int":
                value = int(value)
            elif kind == "bool":
                value = bool(value)
            kwargs[field] = value
        return kwargs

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

    section_pair_spec: dict[str, tuple[str, Any]] = {
        "kind": ("text", ...),
        "name": ("text", ...),
        "section_from": ("text", ...),
        "section_to": ("text", ...),
    }

    def add_structure(row: dict[str, Any]) -> None:
        structures.register_structure(
            store,
            who,
            str(row["code"]),
            **row_kwargs(
                row,
                {
                    **section_pair_spec,
                    "chainage_m": ("int", ...),
                    "length_m": ("int", ...),
                    "max_axle_tenths_t": ("int", ...),
                    "span_m": ("raw", None),
                    "height_m": ("raw", None),
                    "clearance_mm": ("raw", None),
                    "width_mm": ("raw", None),
                    "gauge_mm": ("int", 1435),
                    "built_on": ("raw", None),
                    "condition_grade": ("text", "fair"),
                    "asset_code": ("raw", None),
                    "watercourse": ("text", ""),
                },
            ),
        )

    def add_feeder(row: dict[str, Any]) -> None:
        power_feeders.register_feeder(
            store,
            who,
            str(row["code"]),
            name=str(row["name"]),
            station_code=str(row["station_code"]),
            supply_voltage_v=int(row["supply_voltage_v"]),
            capacity_kw=int(row["capacity_kw"]),
            firm_capacity_kw=int(row["firm_capacity_kw"]),
            condition_grade=str(row.get("condition_grade", "fair")),
            commissioned_on=row.get("commissioned_on"),
        )

    def add_electrical(row: dict[str, Any]) -> None:
        electrical_kwargs = row_kwargs(
            row,
            {
                **section_pair_spec,
                "start_chainage_m": ("int", ...),
                "end_chainage_m": ("int", ...),
                "feeder_code": ("raw", None),
                "contact_height_mm": ("raw", None),
                "condition_grade": ("text", "fair"),
                "asset_code": ("raw", None),
            },
        )
        electrical_kwargs["voltage_v"] = int(row.get("voltage_v") or 0)
        electrical_kwargs["max_current_a"] = int(row.get("max_current_a") or 0)
        electrification.register_electrical(store, who, str(row["code"]), **electrical_kwargs)

    def add_diagram(row: dict[str, Any]) -> None:
        # Diagrams land as drafts: publishing is the receiving
        # planner's act, not something an import file grants.
        diagrams.create_diagram(
            store,
            who,
            str(row["unit_code"]),
            str(row["diagram_date"]),
            start_station=str(row["start_station"]),
            kind=str(row.get("kind") or "base"),
            disruption_reference=row.get("disruption_reference"),
            end_station=row.get("end_station"),
            depot_code=row.get("depot_code"),
            min_turnaround_min=int(row.get("min_turnaround_min") or 8),
            required_seats=int(row.get("required_seats") or 0),
            notes=str(row.get("notes") or ""),
        )

    def add_diagram_leg(row: dict[str, Any]) -> None:
        leg_diagram = next(
            (
                candidate
                for candidate in diagrams.list_diagrams(
                    store,
                    on_date=str(row["diagram_date"]),
                    unit_code=str(row["unit_code"]),
                    kind=str(row.get("diagram_kind") or "base"),
                )
                if candidate.status == "draft"
            ),
            None,
        )
        if leg_diagram is None:
            raise ValidationError(
                f"no draft {row.get('diagram_kind') or 'base'} diagram for "
                f"{row['unit_code']} on {row['diagram_date']} to attach legs to",
                code="diagram_leg_orphan",
            )
        diagram_legs.add_leg(
            store,
            who,
            leg_diagram.reference,
            str(row["leg_kind"]),
            service_code=row.get("service_code"),
            from_station=row.get("from_station"),
            to_station=row.get("to_station"),
            starts_min=row.get("starts_min"),
            ends_min=row.get("ends_min"),
            depot_code=row.get("depot_code"),
            road_code=row.get("road_code"),
            planned_seats=int(row.get("planned_seats") or 0),
            planned_units=int(row.get("planned_units") or 1),
            distance_m=int(row.get("distance_m") or 0),
            notes=str(row.get("notes") or ""),
        )

    def add_running(row: dict[str, Any]) -> None:
        running.record_actual(
            store,
            who,
            running.StopEvent(
                str(row["service_code"]),
                str(row["service_date"]),
                int(row["stop_seq"]),
                str(row["event_kind"]),
            ),
            running.ActualReport(
                int(row["actual_min"]),
                reason=str(row.get("reason") or "none"),
                source=str(row.get("source") or "manual"),
                note=str(row.get("note") or ""),
            ),
        )

    def add_passenger_notice(row: dict[str, Any]) -> None:
        # Notices land as drafts: publishing is the receiving
        # operator's act, not something an import file grants.
        passenger_notices.create_notice(
            store,
            who,
            passenger_notices.NoticeDraft(
                str(row["headline"]),
                str(row["body"]),
                str(row["channel"]),
                str(row["valid_on"]),
                int(row["valid_from_min"]),
                int(row["valid_to_min"]),
                severity=str(row.get("severity") or "info"),
                station_code=row.get("station_code"),
                service_code=row.get("service_code"),
                service_date=row.get("service_date"),
                disruption_reference=row.get("disruption_reference"),
                weather_notice_reference=row.get("weather_notice_reference"),
            ),
        )

    with store.transaction():
        for kind, rows, fields, add in (
            ("station", stations, _STATION_FIELDS, add_station),
            ("section", sections, _SECTION_FIELDS, add_section),
            ("weather_reading", readings, _READING_FIELDS, add_reading),
            ("seasonal_plan", plans, _PLAN_FIELDS, add_plan),
            ("structure", structure_rows, _STRUCTURE_FIELDS, add_structure),
            ("feeder_station", feeder_rows, _FEEDER_FIELDS, add_feeder),
            ("electrical_section", electrical_rows, _ELECTRICAL_FIELDS, add_electrical),
            ("unit_diagram", diagram_rows, _DIAGRAM_FIELDS, add_diagram),
            ("diagram_leg", diagram_leg_rows, _DIAGRAM_LEG_FIELDS, add_diagram_leg),
            ("running_record", running_rows, _RUNNING_FIELDS, add_running),
            ("passenger_notice", notice_rows, _PASSENGER_NOTICE_FIELDS, add_passenger_notice),
        ):
            plural = f"{kind}s"
            present = existing.get(plural)
            imported[plural], skipped[plural], kind_errors = _import_rows(
                store,
                kind,
                rows,
                fields,
                add,
                present if isinstance(present, list) else [],
            )
            errors.extend(kind_errors)
    return {
        "imported": imported,
        "skipped": skipped,
        "errors": errors,
        "partial": bool(errors),
        # Lineage: which exact payload produced this result, in
        # the same fingerprint the dry validator reported, so a
        # retry is recognisable as the same file and a changed
        # file cannot hide behind an identical summary.
        "payload_sha256": interchange_contract.payload_fingerprint(payload),
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
    }


def import_schema() -> values.Report:
    """The import contract as JSON Schema, generated from the field table."""
    return interchange_contract.json_schema(
        export_format=EXPORT_FORMAT, export_version=EXPORT_VERSION
    )


def validate_import(payload: Any) -> values.Report:
    """Contract-check an import payload without importing anything."""
    return interchange_contract.validate_payload(
        payload, export_format=EXPORT_FORMAT, export_version=EXPORT_VERSION
    )


def _error_text(exc: BaseException) -> str:
    if isinstance(exc, RailoraError):
        return f"{exc.code}: {exc.message}"
    if isinstance(exc, KeyError):
        return f"missing_field: {exc.args[0]}"
    return f"invalid_row: {exc}"

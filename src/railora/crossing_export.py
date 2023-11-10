"""Crossing register export: CSV per register and a JSON snapshot.

Operators live in spreadsheets for closure cases and vegetation
programmes, so every crossing register exports as CSV in register
order with formula-safe text cells, like the station and weather
exports. The snapshot gathers the same registers as one JSON-ready
report -- crossings with their derived protection and exposure,
events, assessments, proposals, lineside inspections and trespass
-- for handing the whole domain to another system without scraping
six command outputs.
"""

from __future__ import annotations

import csv
import io
import pathlib

from railora import crossing_events as event_register
from railora import crossing_proposals as proposal_register
from railora import crossing_risk as risk_register
from railora import crossings, lineside, values
from railora.errors import ValidationError
from railora.store import Store

CSV_KINDS = ("crossings", "events", "assessments", "proposals", "lineside", "trespass")


def _formula_safe(cell: object) -> object:
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@"):
        return "'" + cell
    return cell


def _render_csv(columns: tuple[str, ...], rows: list[values.Report]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_formula_safe(row.get(column, "")) for column in columns])
    return buffer.getvalue()


def _crossing_rows(store: Store) -> list[values.Report]:
    return [crossing.to_dict() for crossing in crossings.list_crossings(store)]


def _event_rows(store: Store) -> list[values.Report]:
    return [event.to_dict() for event in event_register.list_events(store)]


def _assessment_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in risk_register.list_assessments(store)]


def _proposal_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in proposal_register.list_proposals(store)]


def _lineside_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in lineside.list_inspections(store)]


def _trespass_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in lineside.list_trespass(store)]


_REGISTERS = {
    "crossings": (
        (
            "code",
            "name",
            "section",
            "position_m",
            "kind",
            "protection",
            "road_name",
            "road_speed_kmh",
            "sight_distance_m",
            "trains_per_day",
            "road_vehicles_per_day",
            "traffic_moment",
            "sighting_shortfall_m",
            "status",
            "next_inspection_due_on",
            "latest_risk_band",
        ),
        _crossing_rows,
    ),
    "events": (
        (
            "reference",
            "crossing_code",
            "kind",
            "severity",
            "occurred_on",
            "occurred_at",
            "description",
            "incident_id",
            "degraded_working",
            "status",
            "cleared_on",
            "open_minutes",
        ),
        _event_rows,
    ),
    "assessments": (
        (
            "reference",
            "crossing_code",
            "assessed_on",
            "assessor",
            "risk_score",
            "risk_band",
            "sight_distance_m",
            "trains_per_day",
            "train_speed_kmh",
            "road_speed_kmh",
            "road_vehicles_per_day",
            "recommendation",
            "next_review_on",
        ),
        _assessment_rows,
    ),
    "proposals": (
        (
            "reference",
            "crossing_code",
            "kind",
            "title",
            "cost",
            "annual_benefit",
            "payback_years",
            "benefit_cost_ratio_10y",
            "status",
            "proposed_by",
            "proposed_on",
            "decided_by",
            "decided_on",
        ),
        _proposal_rows,
    ),
    "lineside": (
        (
            "reference",
            "section",
            "kind",
            "side",
            "from_m",
            "to_m",
            "condition_grade",
            "defects",
            "vegetation_height_cm",
            "crossing_code",
            "sighting_obstructed",
            "inspected_on",
            "remedial_due_on",
            "remedial_status",
        ),
        _lineside_rows,
    ),
    "trespass": (
        (
            "reference",
            "section",
            "position_m",
            "kind",
            "reported_on",
            "reported_at",
            "description",
            "crossing_code",
            "incident_id",
            "status",
            "closed_on",
        ),
        _trespass_rows,
    ),
}


def export_crossing_csv(store: Store, kind: str) -> str:
    """One crossing register as CSV, columns in register order."""
    chosen = values.require_choice(kind, CSV_KINDS, field="csv kind")
    columns, loader = _REGISTERS[chosen]
    return _render_csv(columns, loader(store))


def crossing_snapshot(store: Store) -> values.Report:
    """The whole crossing domain as one JSON-ready report."""
    snapshot: values.Report = {"format": "railora-crossings", "version": 1}
    counts: dict[str, int] = {}
    for kind in CSV_KINDS:
        _columns, loader = _REGISTERS[kind]
        rows = loader(store)
        snapshot[kind] = rows
        counts[kind] = len(rows)
    snapshot["counts"] = counts
    snapshot["schema_version"] = store.schema_version
    return snapshot


def write_crossing_csv(store: Store, kind: str, path: str) -> values.Report:
    """Write one register CSV to a path, refusing an unknown kind first."""
    text = export_crossing_csv(store, kind)
    if not path.strip():
        raise ValidationError("export path must not be empty", code="export_path")
    with pathlib.Path(path).open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return {
        "path": path,
        "kind": kind,
        "bytes": len(text.encode("utf-8")),
        "rows": max(0, text.count("\n") - 1),
    }

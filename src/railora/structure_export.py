"""Structure register export: CSV per register and a JSON snapshot.

Renewal bids, scour programmes and tunnel safety cases are argued
in spreadsheets, so every structure register exports as CSV in
register order through the shared register writer, with the
derived fields operators actually sort by -- open defects and
worst grade on the structure, next due dates on examinations and
system tests, over-height on strikes, effective level on watches.
The snapshot gathers the same registers as one JSON-ready report
for handing the whole estate to another system without scraping
nine command outputs.
"""

from __future__ import annotations

import railora.structure_events as event_register
import railora.structure_inspections as inspection_register
import railora.structure_restrictions as restriction_register
import railora.structure_systems as system_register
from railora import register_export, structures, values
from railora.store import Store

CSV_KINDS = (
    "structures",
    "inspections",
    "defects",
    "works",
    "systems",
    "tests",
    "strikes",
    "watches",
    "restrictions",
)


def _structure_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in structures.list_structures(store)]


def _inspection_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in inspection_register.list_inspections(store)]


def _defect_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in inspection_register.list_defects(store)]


def _work_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in inspection_register.list_works(store)]


def _system_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in system_register.list_systems(store)]


def _test_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in system_register.list_tests(store)]


def _strike_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in event_register.list_strikes(store)]


def _watch_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in event_register.list_watches(store)]


def _restriction_rows(store: Store) -> list[values.Report]:
    return [row.to_dict() for row in restriction_register.list_restrictions(store)]


_REGISTERS: register_export.RegisterTable = {
    "structures": (
        (
            "code",
            "kind",
            "name",
            "section",
            "asset_code",
            "chainage_m",
            "length_m",
            "span_m",
            "height_m",
            "clearance_mm",
            "width_mm",
            "max_axle_load_t",
            "gauge_mm",
            "built_on",
            "condition_grade",
            "status",
            "watercourse",
            "over_water",
            "open_defects",
            "worst_defect_grade",
            "last_inspected_on",
            "active_restrictions",
        ),
        _structure_rows,
    ),
    "inspections": (
        (
            "reference",
            "structure_code",
            "regime",
            "inspected_on",
            "inspector",
            "condition_grade",
            "severity",
            "findings",
            "next_due_on",
            "recorded_by",
        ),
        _inspection_rows,
    ),
    "defects": (
        (
            "reference",
            "structure_code",
            "category",
            "grade",
            "description",
            "reported_on",
            "status",
            "remedial_due_on",
            "possession_id",
            "closed_on",
            "closed_by",
            "reported_by",
        ),
        _defect_rows,
    ),
    "works": (
        (
            "reference",
            "structure_code",
            "defect_reference",
            "kind",
            "title",
            "planned_on",
            "possession_id",
            "estimated",
            "estimated_cents",
            "actual",
            "actual_cents",
            "contractor",
            "status",
            "completed_on",
            "approved_by",
        ),
        _work_rows,
    ),
    "systems": (
        (
            "structure_code",
            "system",
            "name",
            "status",
            "installed_on",
            "last_tested_on",
            "test_interval_days",
            "next_test_due_on",
            "spacing_m",
            "latest_result",
            "capacity_note",
        ),
        _system_rows,
    ),
    "tests": (
        (
            "reference",
            "structure_code",
            "system",
            "system_name",
            "tested_on",
            "tester",
            "result",
            "measured_value",
            "measured_unit",
            "findings",
            "recorded_by",
        ),
        _test_rows,
    ),
    "strikes": (
        (
            "reference",
            "structure_code",
            "occurred_on",
            "occurred_at",
            "vehicle_kind",
            "vehicle_height_mm",
            "clearance_mm",
            "over_height_mm",
            "damage",
            "incident_id",
            "crossing_code",
            "road_closed",
            "delay_min",
            "status",
            "reported_by",
        ),
        _strike_rows,
    ),
    "watches": (
        (
            "reference",
            "structure_code",
            "kind",
            "level",
            "effective_level",
            "starts_on",
            "ends_on",
            "river_level_mm",
            "threshold_mm",
            "threshold_breached",
            "action",
            "status",
            "stood_down_on",
            "stood_down_by",
        ),
        _watch_rows,
    ),
    "restrictions": (
        (
            "reference",
            "structure_code",
            "section",
            "kind",
            "limit_kmh",
            "max_axle_load_t",
            "max_height_mm",
            "reason",
            "defect_reference",
            "imposed_on",
            "expires_on",
            "status",
            "imposed_by",
            "lifted_by",
            "lifted_on",
        ),
        _restriction_rows,
    ),
}


def export_structure_csv(store: Store, kind: str) -> str:
    """One structure register as CSV, columns in register order."""
    return register_export.export_csv(store, _REGISTERS, kind)


def structure_snapshot(store: Store) -> values.Report:
    """The whole structure estate as one JSON-ready report."""
    return register_export.snapshot(store, "railora-structures", _REGISTERS)


def write_structure_csv(store: Store, kind: str, path: str) -> values.Report:
    """Write one register CSV to a path, refusing an unknown kind first."""
    return register_export.write_csv(store, _REGISTERS, kind, path)

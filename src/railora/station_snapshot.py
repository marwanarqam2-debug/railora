"""Station-operations snapshot: every register, one portable answer.

The crossing and weather domains each export a snapshot; station
operations joins them. Counts per register, the open work that
still needs people (held trains, live controls, open cases, crowd
risk gates, overdue remedials, uncorrected information), and the
handbook topics that govern each register -- so a snapshot handed
to another operator carries its own operating instructions.
"""

from __future__ import annotations

from collections.abc import Sequence

from railora import network, station_handbook, values
from railora import station_care as care_module
from railora import station_cleaning as cleaning_module
from railora import station_crowd as crowd_module
from railora import station_dispatch as dispatch_module
from railora import station_evacuation as evacuation_module
from railora import station_gateline as gateline_module
from railora import station_information as information_module
from railora import station_staffing as staffing_module
from railora.store import Store


def _register_summary(table: str, total: int, open_work: int) -> values.Report:
    topics = [topic.code for topic in station_handbook.topics_for_register(table)]
    return {
        "register": table,
        "records": total,
        "open_work": open_work,
        "handbook": topics,
    }


def _count(items: Sequence[object], statuses: tuple[str, ...]) -> int:
    return sum(1 for item in items if getattr(item, "status", None) in statuses)


def _remedials(inspections: list[cleaning_module.CleaningInspection]) -> int:
    return sum(1 for item in inspections if item.remedial_status == "open")


def _uncorrected(checks: list[information_module.InformationCheck]) -> int:
    return sum(1 for item in checks if not item.accurate and item.corrected_min is None)


def station_ops_snapshot(
    store: Store, station_code: str | None = None
) -> values.Report:
    """Counts and open work across the station-operations registers."""
    station = network.station_code_or_none(store, station_code)
    shifts = staffing_module.list_shifts(store, station_code=station)
    dispatches = dispatch_module.list_dispatches(store, station_code=station)
    counts = crowd_module.list_counts(store, station_code=station)
    controls = crowd_module.list_controls(store, station_code=station)
    drills = evacuation_module.list_drills(store, station_code=station)
    cases = care_module.list_cases(store, station_code=station)
    inspections = cleaning_module.list_cleaning(store, station_code=station)
    gate_counts = gateline_module.list_gateline_counts(store, station_code=station)
    failures = gateline_module.list_failures(store, station_code=station)
    checks = information_module.list_information_checks(store, station_code=station)
    table: list[tuple[str, int, int]] = [
        ("station_shifts", len(shifts), _count(shifts, ("planned", "active"))),
        (
            "platform_dispatches",
            len(dispatches),
            _count(dispatches, ("planned", "ready", "held")),
        ),
        (
            "crowd_counts",
            len(counts),
            sum(1 for item in counts if item.level == "critical"),
        ),
        ("crowd_controls", len(controls), _count(controls, ("planned", "active"))),
        ("evacuation_drills", len(drills), _count(drills, ("scheduled",))),
        ("vulnerable_cases", len(cases), sum(1 for item in cases if item.open)),
        ("cleaning_inspections", len(inspections), _remedials(inspections)),
        ("gateline_counts", len(gate_counts), 0),
        ("gateline_failures", len(failures), _count(failures, ("open",))),
        ("information_checks", len(checks), _uncorrected(checks)),
    ]
    registers = [
        _register_summary(name, total, open_work) for name, total, open_work in table
    ]
    return {
        "station": station,
        "registers": registers,
        "total_records": sum(int(str(entry["records"])) for entry in registers),
        "total_open_work": sum(int(str(entry["open_work"])) for entry in registers),
        "partial": any(int(str(entry["open_work"])) > 0 for entry in registers),
    }

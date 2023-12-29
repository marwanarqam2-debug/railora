"""Tunnel life-safety systems and their test evidence.

A tunnel is only as safe as the systems inside it: ventilation to
clear smoke, lighting to see the walkway, fire detection and
suppression, evacuation cross-passages at a stated spacing,
communications and drainage. Each system carries its own test
clock and status; a test restates the status from its result, so
the register cannot claim operational on a failed test. Evacuation
readiness is derived from the whole set -- a tunnel missing
ventilation or a cross-passage, or carrying a failed system, is
not ready however good its lining is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import records, structures, values
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso

SYSTEM_KINDS = (
    "ventilation",
    "lighting",
    "fire_detection",
    "fire_suppression",
    "cross_passage",
    "communications",
    "drainage",
)
SYSTEM_STATUSES = ("operational", "degraded", "failed", "offline")
TEST_RESULTS = ("pass", "degraded", "fail")
# Systems a tunnel must carry before evacuation readiness is judged
# ready; the rest are expected but their absence is a warning.
_REQUIRED_SYSTEMS = ("ventilation", "lighting", "fire_detection", "cross_passage")
# Default test cycles in days by system.
_INTERVAL_DEFAULTS = {
    "ventilation": 90,
    "lighting": 90,
    "fire_detection": 30,
    "fire_suppression": 180,
    "cross_passage": 180,
    "communications": 90,
    "drainage": 180,
}
_RESULT_STATUS = {"pass": "operational", "degraded": "degraded", "fail": "failed"}


@dataclass(frozen=True)
class TunnelSystem(records.Record):
    id: int
    structure_code: str
    system: str
    name: str
    status: str
    installed_on: str
    last_tested_on: str | None
    test_interval_days: int
    spacing_m: int | None
    capacity_note: str
    created_by: str
    latest_result: str | None = None

    presentation_drop = ("id",)

    @property
    def next_test_due_on(self) -> str:
        anchor = date.fromisoformat(self.last_tested_on or self.installed_on)
        return (anchor + timedelta(days=self.test_interval_days)).isoformat()

    def presentation_extra(self) -> values.Report:
        return {"next_test_due_on": self.next_test_due_on}

    def dated_dict(self, on_day: date) -> values.Report:
        entry = self.to_dict()
        entry["test_overdue"] = self.next_test_due_on < str(on_day)
        entry["test_overdue_days"] = max(
            0, (on_day - date.fromisoformat(self.next_test_due_on)).days
        )
        return entry


@dataclass(frozen=True)
class SystemTest(records.Record):
    id: int
    reference: str
    system_id: int
    structure_code: str
    system: str
    system_name: str
    tested_on: str
    tester: str
    result: str
    measured_value: int | None
    measured_unit: str
    findings: str
    recorded_by: str

    presentation_drop = ("id", "system_id")


_SYSTEM_SELECT = (
    "SELECT t.*, (SELECT x.result FROM tunnel_system_tests x "
    "WHERE x.system_id = t.id ORDER BY x.tested_on DESC, x.id DESC LIMIT 1) "
    "AS latest_result FROM tunnel_systems t "
)
_TEST_SELECT = (
    "SELECT x.*, t.structure_code AS structure_code, t.system AS system, "
    "t.name AS system_name FROM tunnel_system_tests x "
    "JOIN tunnel_systems t ON t.id = x.system_id "
)
_system_from_row = records.row_factory(TunnelSystem)
_test_from_row = records.row_factory(SystemTest)
get_test = records.reference_getter(
    _TEST_SELECT + "WHERE x.reference = ?", _test_from_row, "tunnel system test"
)


def _tunnel(store: Store, code: str, action: str) -> structures.Structure:
    structure = structures.live_structure(store, code, action)
    if structure.kind != "tunnel":
        raise ConflictError(
            f"{structure.code} is a {structure.kind}; life-safety systems belong to tunnels",
            code="structure_not_tunnel",
        )
    return structure


def get_system(store: Store, structure_code: str, system: str, name: str) -> TunnelSystem:
    """One named system in one tunnel, or a typed not-found."""
    tunnel = structures.get_structure(store, structure_code)
    chosen = values.require_choice(system, SYSTEM_KINDS, field="system")
    heading = values.require_text(name, field="name", max_length=120)
    row = store.fetchone(
        _SYSTEM_SELECT + "WHERE t.structure_code = ? AND t.system = ? AND t.name = ?",
        (tunnel.code, chosen, heading),
    )
    return _system_from_row(
        records.require_found(
            row,
            f"{chosen} system {heading} does not exist in {tunnel.code}",
            "tunnel_system_not_found",
        )
    )


def register_system(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    system: str,
    name: str,
    installed_on: str,
    test_interval_days: int | None = None,
    spacing_m: int | None = None,
    capacity_note: str = "",
) -> TunnelSystem:
    """Register one life-safety system inside a tunnel."""
    chosen = values.require_choice(system, SYSTEM_KINDS, field="system")
    heading = values.require_text(name, field="name", max_length=120)
    installed = values.parse_date(installed_on, field="installed_on")
    interval = values.inspection_interval(_INTERVAL_DEFAULTS[chosen], test_interval_days)
    spacing = values.int_range(spacing_m, "spacing_m", 10, 5000) if spacing_m is not None else None
    if (chosen == "cross_passage") != (spacing is not None):
        raise ConflictError(
            "a cross-passage states its spacing; other systems do not",
            code="tunnel_system_spacing",
        )
    note = values.note_text(capacity_note)
    with store.mutation(actor) as who:
        tunnel = _tunnel(store, structure_code, "fitted with systems")
        clash = store.fetchone(
            "SELECT id FROM tunnel_systems WHERE structure_code = ? AND system = ? AND name = ?",
            (tunnel.code, chosen, heading),
        )
        if clash is not None:
            raise ConflictError(
                f"{chosen} system {heading} already exists in {tunnel.code}",
                code="tunnel_system_exists",
            )
        store.execute(
            "INSERT INTO tunnel_systems(structure_code, system, name, status, "
            "installed_on, test_interval_days, spacing_m, capacity_note, "
            "created_by, created_at) "
            "VALUES (?, ?, ?, 'operational', ?, ?, ?, ?, ?, ?)",
            (
                tunnel.code,
                chosen,
                heading,
                installed.isoformat(),
                interval,
                spacing,
                note,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who, "structure.system_register", "structure", tunnel.code, f"{chosen} {heading}"
        )
    return get_system(store, structure_code, chosen, heading)


def list_systems(
    store: Store,
    *,
    structure_code: str | None = None,
    system: str | None = None,
    status: str | None = None,
) -> list[TunnelSystem]:
    """Tunnel systems, failed first so the register leads with risk."""
    return records.filtered_list(
        store,
        _SYSTEM_SELECT,
        ("t.structure_code", "t.system", "t.status"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(system, SYSTEM_KINDS, field="system"),
            values.choice_or_none(status, SYSTEM_STATUSES, field="status"),
        ),
        "CASE t.status WHEN 'failed' THEN 0 WHEN 'degraded' THEN 1 "
        "WHEN 'offline' THEN 2 ELSE 3 END, t.structure_code, t.system, t.name",
        _system_from_row,
    )


def set_system_status(
    store: Store,
    actor: str | None,
    structure_code: str,
    system: str,
    name: str,
    status: str,
    *,
    reason: str = "",
) -> TunnelSystem:
    """Take a system offline or return it, with a stated reason.

    Operational is earned by a passing test, never asserted here:
    this verb only moves a system offline or back to degraded
    pending its next test.
    """
    wanted = values.require_choice(status, SYSTEM_STATUSES, field="status")
    why = values.note_text(reason, max_length=500)
    if wanted == "operational":
        raise StateError(
            "a system returns to operational on a passing test, not by assertion",
            code="tunnel_system_asserted",
        )
    if not why:
        raise ConflictError(
            f"marking a system {wanted} needs a reason", code="tunnel_system_reason"
        )
    with store.mutation(actor) as who:
        found = get_system(store, structure_code, system, name)
        store.execute("UPDATE tunnel_systems SET status = ? WHERE id = ?", (wanted, found.id))
        store.audit(
            who,
            f"structure.system_{wanted}",
            "structure",
            found.structure_code,
            f"{found.system} {found.name}: {why}",
        )
    return get_system(store, structure_code, system, name)


def record_test(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    system: str,
    name: str,
    tested_on: str,
    tester: str,
    result: str,
    measured_value: int | None = None,
    measured_unit: str = "",
    findings: str = "",
) -> SystemTest:
    """Record one system test; the result restates the status."""
    day = values.parse_date(tested_on, field="tested_on")
    examiner = values.require_text(tester, field="tester", max_length=120)
    outcome = values.require_choice(result, TEST_RESULTS, field="result")
    measured = (
        values.int_range(measured_value, "measured_value", 0, 100000000)
        if measured_value is not None
        else None
    )
    unit = values.optional_text(measured_unit, field="measured_unit", max_length=40)
    if (measured is None) != (not unit):
        raise ConflictError(
            "a measured value and its unit are stated together or not at all",
            code="tunnel_test_measure",
        )
    found = values.optional_text(findings, field="findings", max_length=1000)
    if outcome != "pass" and not found:
        raise ConflictError(
            "a degraded or failed test must state its findings",
            code="tunnel_test_findings",
        )
    with store.mutation(actor) as who:
        target = get_system(store, structure_code, system, name)
        if day.isoformat() < target.installed_on:
            raise ConflictError(
                "a system cannot be tested before it was installed",
                code="tunnel_test_order",
            )
        if target.last_tested_on and day.isoformat() < target.last_tested_on:
            raise ConflictError(
                "tests are recorded in date order; this one predates the latest",
                code="tunnel_test_order",
            )
        reference = records.new_reference(store, "tunnel_system_tests", "ST")
        store.execute(
            "INSERT INTO tunnel_system_tests(reference, system_id, tested_on, "
            "tester, result, measured_value, measured_unit, findings, "
            "recorded_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                target.id,
                day.isoformat(),
                examiner,
                outcome,
                measured,
                unit,
                found,
                who,
                utc_now_iso(),
            ),
        )
        store.execute(
            "UPDATE tunnel_systems SET status = ?, last_tested_on = ? WHERE id = ?",
            (_RESULT_STATUS[outcome], day.isoformat(), target.id),
        )
        detail = f"{target.system} {target.name} {outcome}"
        store.audit(who, "structure.system_test", "structure", target.structure_code, detail)
    return get_test(store, reference)


def list_tests(
    store: Store,
    *,
    structure_code: str | None = None,
    result: str | None = None,
) -> list[SystemTest]:
    """System tests, newest first."""
    return records.filtered_list(
        store,
        _TEST_SELECT,
        ("t.structure_code", "x.result"),
        (
            structures.structure_code_or_none(store, structure_code),
            values.choice_or_none(result, TEST_RESULTS, field="result"),
        ),
        "x.tested_on DESC, x.id DESC",
        _test_from_row,
    )


def evacuation_readiness(store: Store, structure_code: str, *, on_date: str) -> values.Report:
    """Whether a tunnel's life-safety set supports evacuation today.

    Required systems must be present, none may be failed or
    offline, cross-passage spacing must keep the longest walk to a
    passage within half the spacing, and overdue tests are named.
    The verdict is partial while any blocker stands.
    """
    day = values.on_day(on_date)
    tunnel = _tunnel(store, structure_code, "judged for evacuation")
    systems = list_systems(store, structure_code=tunnel.code)
    present = {entry.system for entry in systems}
    blockers: list[str] = []
    warnings: list[str] = []
    for required in _REQUIRED_SYSTEMS:
        if required not in present:
            blockers.append(f"no {required} system registered")
    for entry in systems:
        if entry.status in ("failed", "offline"):
            blockers.append(f"{entry.system} {entry.name} is {entry.status}")
        elif entry.status == "degraded":
            warnings.append(f"{entry.system} {entry.name} is degraded")
        if entry.next_test_due_on < str(day):
            warnings.append(
                f"{entry.system} {entry.name} test overdue since {entry.next_test_due_on}"
            )
    passages = [entry for entry in systems if entry.system == "cross_passage"]
    widest = max((entry.spacing_m or 0 for entry in passages), default=0)
    longest_walk_m = widest // 2 if widest else None
    if widest > 1000:
        warnings.append(f"cross-passage spacing {widest}m leaves a {longest_walk_m}m walk")
    return {
        "structure": tunnel.code,
        "section": tunnel.section,
        "on": day.isoformat(),
        "length_m": tunnel.length_m,
        "systems": [entry.dated_dict(day) for entry in systems],
        "required_present": [kind for kind in _REQUIRED_SYSTEMS if kind in present],
        "required_missing": [kind for kind in _REQUIRED_SYSTEMS if kind not in present],
        "longest_walk_m": longest_walk_m,
        "ready": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "partial": bool(blockers),
    }

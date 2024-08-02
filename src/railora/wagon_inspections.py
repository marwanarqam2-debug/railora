"""Wagon fitness: inspections, defects and detentions.

Three registers answer whether a wagon may be loaded. An inspection
is dated evidence with a result and a next-due date counted from
the profile interval; the latest inspection governs, so a wagon
whose interval has run out is overdue however good the last result
was. A defect is work owed against the wagon, severity-graded and
due-dated, closed rectified only with evidence or deferred with a
reason while staying on the board. A detention is a hold by a named
authority -- defect, customs, documentation -- released by a dated
act. Availability in :mod:`railora.wagon_reports` reads all three
together; assignment refuses a detained wagon, one with an open
critical defect, or one whose inspection has lapsed or failed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import freight_terminals, records, values, wagons
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso

INSPECTION_KINDS = (
    "periodic",
    "pre_departure",
    "brake_test",
    "damage",
    "overhaul",
    "acceptance",
)
INSPECTION_RESULTS = ("pass", "conditional", "fail")
DEFECT_CATEGORIES = (
    "brake",
    "wheel",
    "body",
    "coupler",
    "door",
    "load_securing",
    "lighting",
    "other",
)
DEFECT_SEVERITIES = ("minor", "major", "critical")
DEFECT_STATUSES = ("open", "repairing", "rectified", "deferred")
_DEFECT_TRANSITIONS: Transitions = {
    "open": ("repairing", "rectified", "deferred"),
    "repairing": ("rectified", "deferred"),
    "deferred": ("repairing", "rectified"),
    "rectified": (),
}
# Days a defect of each severity may stand before it is overdue by
# construction; a stated due date may only tighten the clock.
DEFECT_DUE_DAYS = {"critical": 1, "major": 14, "minor": 60}
DETENTION_REASONS = (
    "defect",
    "inspection",
    "customs",
    "loading",
    "damage",
    "documentation",
    "other",
)
DETENTION_STATUSES = ("detained", "released")
OPEN_DEFECT_STATUSES = ("open", "repairing", "deferred")


@dataclass(frozen=True)
class _WagonRecord(records.ReferencedRecord):
    id: int
    reference: str
    unit_code: str
    created_by: str


@dataclass(frozen=True)
class WagonInspection(_WagonRecord):
    kind: str
    inspected_on: str
    inspector: str
    result: str
    next_due_on: str
    brake_force_kn: int | None
    note: str


@dataclass(frozen=True)
class WagonDefect(_WagonRecord):
    inspection_reference: str | None
    category: str
    severity: str
    description: str
    reported_on: str
    due_on: str
    status: str
    evidence: str
    closed_by: str | None


@dataclass(frozen=True)
class WagonDetention(_WagonRecord):
    terminal_code: str | None
    reason: str
    authority: str
    detained_on: str
    status: str
    note: str
    released_on: str | None
    released_by: str | None


def _select(table: str, alias: str, columns: str, joins: str = "") -> str:
    # Table, alias and columns are literals from this module only.
    return (
        f"SELECT {alias}.id, {alias}.reference, u.code AS unit_code, "  # noqa: S608
        f"{columns}, {alias}.created_by FROM {table} {alias} "
        f"JOIN stock_units u ON u.id = {alias}.unit_id {joins}"
    )


_INSPECTION_SELECT = _select(
    "wagon_inspections",
    "i",
    "i.kind, i.inspected_on, i.inspector, i.result, i.next_due_on, i.brake_force_kn, i.note",
)
_inspection_from_row = records.row_factory(WagonInspection)
get_inspection = records.reference_getter(
    _INSPECTION_SELECT + "WHERE i.reference = ?", _inspection_from_row, "wagon inspection"
)
list_inspections = records.list_factory(
    _INSPECTION_SELECT,
    _inspection_from_row,
    "i.inspected_on DESC, i.reference",
    (
        records.store_filter(
            "unit_code", "i.unit_id", lambda s, c: wagons.require_wagon(s, c).id if c else None
        ),
        records.choice_filter("kind", "i.kind", INSPECTION_KINDS, field="kind"),
        records.choice_filter("result", "i.result", INSPECTION_RESULTS, field="result"),
    ),
)

_DEFECT_SELECT = _select(
    "wagon_defects",
    "d",
    "i.reference AS inspection_reference, d.category, d.severity, "
    "d.description, d.reported_on, d.due_on, d.status, d.evidence, d.closed_by",
    "LEFT JOIN wagon_inspections i ON i.id = d.inspection_id ",
)
_defect_from_row = records.row_factory(WagonDefect)
get_defect = records.reference_getter(
    _DEFECT_SELECT + "WHERE d.reference = ?", _defect_from_row, "wagon defect"
)
list_defects = records.list_factory(
    _DEFECT_SELECT,
    _defect_from_row,
    "d.due_on, d.reference",
    (
        records.store_filter(
            "unit_code", "d.unit_id", lambda s, c: wagons.require_wagon(s, c).id if c else None
        ),
        records.choice_filter("status", "d.status", DEFECT_STATUSES, field="status"),
        records.choice_filter("severity", "d.severity", DEFECT_SEVERITIES, field="severity"),
        records.choice_filter("category", "d.category", DEFECT_CATEGORIES, field="category"),
    ),
)

_DETENTION_SELECT = _select(
    "wagon_detentions",
    "t",
    "t.terminal_code, t.reason, t.authority, t.detained_on, t.status, "
    "t.note, t.released_on, t.released_by",
)
_detention_from_row = records.row_factory(WagonDetention)
get_detention = records.reference_getter(
    _DETENTION_SELECT + "WHERE t.reference = ?", _detention_from_row, "wagon detention"
)
list_detentions = records.list_factory(
    _DETENTION_SELECT,
    _detention_from_row,
    "t.detained_on DESC, t.reference",
    (
        records.store_filter(
            "unit_code", "t.unit_id", lambda s, c: wagons.require_wagon(s, c).id if c else None
        ),
        records.choice_filter("status", "t.status", DETENTION_STATUSES, field="status"),
        records.choice_filter("reason", "t.reason", DETENTION_REASONS, field="reason"),
        records.code_filter("terminal_code", "t.terminal_code", field="terminal code"),
    ),
)


@dataclass(frozen=True)
class InspectionDraft:
    kind: str
    inspected_on: str
    inspector: str
    result: str
    next_due_on: str | None = None
    brake_force_kn: int | None = None
    note: str = ""


def record_inspection(
    store: Store, actor: str | None, unit_code: str, draft: InspectionDraft
) -> WagonInspection:
    """Record an inspection; next due counts from the profile interval."""
    kind = values.require_choice(draft.kind, INSPECTION_KINDS, field="kind")
    result = values.require_choice(draft.result, INSPECTION_RESULTS, field="result")
    inspected = values.parse_date(draft.inspected_on, field="inspected date")
    inspector = values.require_text(draft.inspector, field="inspector", max_length=80)
    brake_force = (
        values.int_range(draft.brake_force_kn, "brake_force_kn", 0, 10000)
        if draft.brake_force_kn is not None
        else None
    )
    if kind == "brake_test" and brake_force is None:
        raise ConflictError(
            "a brake test states the measured brake force", code="brake_force_required"
        )
    note = values.note_text(draft.note)
    with store.mutation(actor) as who:
        profile = wagons.get_profile(store, unit_code)
        due = (
            values.parse_date(draft.next_due_on, field="next due date")
            if draft.next_due_on
            else inspected + timedelta(days=profile.inspection_interval_days)
        )
        if due < inspected:
            raise ConflictError("next due date is before the inspection", code="inspection_due")
        reference = records.new_reference(store, "wagon_inspections", "WIN")
        store.insert_audited(
            who,
            "INSERT INTO wagon_inspections(reference, unit_id, kind, inspected_on, "
            "inspector, result, next_due_on, brake_force_kn, note, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                profile.unit_id,
                kind,
                inspected.isoformat(),
                inspector,
                result,
                due.isoformat(),
                brake_force,
                note,
            ),
            ("wagon.inspection", "wagon_inspection", reference, f"{profile.unit_code} {result}"),
        )
    return get_inspection(store, reference)


def latest_inspection(store: Store, unit_id: int) -> WagonInspection | None:
    rows = store.query(
        _INSPECTION_SELECT + "WHERE i.unit_id = ? ORDER BY i.inspected_on DESC, i.id DESC LIMIT 1",
        (unit_id,),
        _inspection_from_row,
    )
    return rows[0] if rows else None


def inspection_state(store: Store, profile: wagons.WagonProfile, on_day: date) -> values.Report:
    """Current, due soon, overdue, failed or never inspected, as of a day."""
    latest = latest_inspection(store, profile.unit_id)
    if latest is None:
        return {"state": "never_inspected", "latest": None, "next_due_on": None}
    due = date.fromisoformat(latest.next_due_on)
    if latest.result == "fail":
        state = "failed"
    elif due < on_day:
        state = "overdue"
    elif (due - on_day).days <= 30:
        state = "due_soon"
    else:
        state = "current"
    return {
        "state": state,
        "latest": latest.to_dict(),
        "next_due_on": latest.next_due_on,
        "days_to_due": (due - on_day).days,
        "conditional": latest.result == "conditional",
    }


@dataclass(frozen=True)
class DefectDraft:
    category: str
    severity: str
    description: str
    reported_on: str
    due_on: str | None = None
    inspection_reference: str | None = None


def report_defect(
    store: Store, actor: str | None, unit_code: str, draft: DefectDraft
) -> WagonDefect:
    """Report a defect; its due clock may tighten, never loosen."""
    category = values.require_choice(draft.category, DEFECT_CATEGORIES, field="category")
    severity = values.require_choice(draft.severity, DEFECT_SEVERITIES, field="severity")
    description = values.require_text(draft.description, field="description", max_length=500)
    reported = values.parse_date(draft.reported_on, field="reported date")
    latest_due = reported + timedelta(days=DEFECT_DUE_DAYS[severity])
    due = values.parse_date(draft.due_on, field="due date") if draft.due_on else latest_due
    if due < reported or due > latest_due:
        raise ConflictError(
            f"a {severity} defect is due within {DEFECT_DUE_DAYS[severity]} day(s) "
            f"of report, by {latest_due.isoformat()}",
            code="defect_due_clock",
        )
    with store.mutation(actor) as who:
        unit = wagons.require_wagon(store, unit_code)
        inspection_id = records.linked_reference_id(
            store,
            "wagon_inspections",
            draft.inspection_reference,
            "wagon inspection",
            "inspection_not_found",
        )
        duplicate = store.fetchone(
            "SELECT reference FROM wagon_defects WHERE unit_id = ? AND category = ? "
            "AND description = ? AND status IN ('open', 'repairing', 'deferred')",
            (unit.id, category, description),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{duplicate['reference']} already reports this defect on {unit.code}",
                code="defect_already_open",
            )
        reference = records.new_reference(store, "wagon_defects", "WDF")
        store.insert_audited(
            who,
            "INSERT INTO wagon_defects(reference, unit_id, inspection_id, category, "
            "severity, description, reported_on, due_on, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                unit.id,
                inspection_id,
                category,
                severity,
                description,
                reported.isoformat(),
                due.isoformat(),
            ),
            ("wagon.defect_report", "wagon_defect", reference, f"{unit.code} {severity}"),
        )
    return get_defect(store, reference)


def transition_defect(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    evidence: str = "",
) -> WagonDefect:
    """Repair, rectify with evidence, or defer with a stated reason."""
    wanted = values.require_choice(target, DEFECT_STATUSES, field="status")
    proof = values.optional_text(evidence, field="evidence", max_length=500)
    if wanted in ("rectified", "deferred") and not proof:
        raise ConflictError(
            f"a defect is {wanted} only with evidence or a stated reason",
            code="defect_evidence_required",
        )
    with store.mutation(actor) as who:
        defect = get_defect(store, reference)
        require_transition(
            f"wagon defect {defect.reference}", defect.status, wanted, _DEFECT_TRANSITIONS
        )
        closing = wanted == "rectified"
        store.execute(
            "UPDATE wagon_defects SET status = ?, evidence = ?, closed_by = ?, "
            "closed_at = ? WHERE id = ?",
            (
                wanted,
                proof or defect.evidence,
                who if closing else None,
                utc_now_iso() if closing else None,
                defect.id,
            ),
        )
        store.audit(
            who, f"wagon.defect_{wanted}", "wagon_defect", defect.reference, defect.unit_code
        )
    return get_defect(store, reference)


def open_defects(store: Store, unit_code: str) -> list[WagonDefect]:
    """Defects still owed on one wagon, due date order."""
    return [
        defect
        for defect in list_defects(store, unit_code=unit_code)
        if defect.status in OPEN_DEFECT_STATUSES
    ]


@dataclass(frozen=True)
class DetentionDraft:
    reason: str
    authority: str
    detained_on: str
    terminal_code: str | None = None
    note: str = ""


def detain_wagon(
    store: Store, actor: str | None, unit_code: str, draft: DetentionDraft
) -> WagonDetention:
    """Hold a wagon; one live detention per wagon and reason."""
    reason = values.require_choice(draft.reason, DETENTION_REASONS, field="reason")
    authority = values.require_text(draft.authority, field="authority", max_length=120)
    detained = values.parse_date(draft.detained_on, field="detained date")
    note = values.note_text(draft.note)
    with store.mutation(actor) as who:
        unit = wagons.require_wagon(store, unit_code)
        terminal = (
            freight_terminals.get_terminal(store, draft.terminal_code).code
            if draft.terminal_code
            else None
        )
        live = store.fetchone(
            "SELECT reference FROM wagon_detentions WHERE unit_id = ? "
            "AND status = 'detained' AND reason = ?",
            (unit.id, reason),
        )
        if live is not None:
            raise ConflictError(
                f"{live['reference']} already detains {unit.code} for {reason}",
                code="wagon_already_detained",
            )
        reference = records.new_reference(store, "wagon_detentions", "WDT")
        store.insert_audited(
            who,
            "INSERT INTO wagon_detentions(reference, unit_id, terminal_code, reason, "
            "authority, detained_on, note, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reference, unit.id, terminal, reason, authority, detained.isoformat(), note),
            ("wagon.detain", "wagon_detention", reference, f"{unit.code} {reason}"),
        )
    return get_detention(store, reference)


def release_detention(
    store: Store, actor: str | None, reference: str, *, released_on: str
) -> WagonDetention:
    """Release a held wagon on a stated day, by a named person."""
    released = values.parse_date(released_on, field="released date")
    with store.mutation(actor) as who:
        detention = get_detention(store, reference)
        if detention.status != "detained":
            raise StateError(
                f"detention {detention.reference} is already released",
                code="detention_released",
            )
        if released.isoformat() < detention.detained_on:
            raise ConflictError("release is before the detention", code="detention_release_date")
        store.execute(
            "UPDATE wagon_detentions SET status = 'released', released_on = ?, "
            "released_by = ? WHERE id = ?",
            (released.isoformat(), who, detention.id),
        )
        store.audit(
            who,
            "wagon.detention_release",
            "wagon_detention",
            detention.reference,
            detention.unit_code,
        )
    return get_detention(store, reference)


def live_detentions(store: Store, unit_id: int) -> list[WagonDetention]:
    return store.query(
        _DETENTION_SELECT + "WHERE t.unit_id = ? AND t.status = 'detained' ORDER BY t.id",
        (unit_id,),
        _detention_from_row,
    )


def fitness_problems(
    store: Store, profile: wagons.WagonProfile, on_day: date
) -> list[values.Report]:
    """Why this wagon may not be assigned on a day: every reason."""
    problems: list[values.Report] = []
    for detention in live_detentions(store, profile.unit_id):
        problems.append(
            {
                "code": "wagon_detained",
                "detail": f"detained for {detention.reason} by {detention.authority} "
                f"since {detention.detained_on} ({detention.reference})",
            }
        )
    for defect in list_defects(store, unit_code=profile.unit_code):
        if defect.status in OPEN_DEFECT_STATUSES and defect.severity == "critical":
            problems.append(
                {
                    "code": "wagon_critical_defect",
                    "detail": f"critical {defect.category} defect {defect.reference} "
                    f"is {defect.status}, due {defect.due_on}",
                }
            )
    state = inspection_state(store, profile, on_day)
    if state["state"] in ("never_inspected", "overdue", "failed"):
        problems.append(
            {
                "code": "wagon_inspection_lapsed",
                "detail": f"inspection state is {state['state']}"
                + (f", due {state['next_due_on']}" if state["next_due_on"] else ""),
            }
        )
    return problems


def require_fit(store: Store, profile: wagons.WagonProfile, on_day: date) -> None:
    problems = fitness_problems(store, profile, on_day)
    if problems:
        raise ConflictError(str(problems[0]["detail"]), code=str(problems[0]["code"]))


def fitness_board(store: Store, on_date: str) -> values.Report:
    """Every profiled wagon's fitness on a day, worst first."""
    day = values.parse_date(on_date, field="on date")
    rows: list[values.Report] = []
    for profile in wagons.list_profiles(store):
        problems = fitness_problems(store, profile, day)
        defects = [
            defect
            for defect in list_defects(store, unit_code=profile.unit_code)
            if defect.status in OPEN_DEFECT_STATUSES
        ]
        rows.append(
            {
                "wagon": profile.unit_code,
                "wagon_type": profile.wagon_type,
                "status": profile.status,
                "fit": not problems and profile.status == "available",
                "problems": problems,
                "open_defects": len(defects),
                "overdue_defects": sum(1 for defect in defects if defect.due_on < day.isoformat()),
                "inspection": inspection_state(store, profile, day),
            }
        )
    rows.sort(key=lambda row: (bool(row["fit"]), str(row["wagon"])))
    unfit = [row for row in rows if not row["fit"]]
    return {
        **values.dated_entry(day),
        "wagons": rows,
        "fit": len(rows) - len(unfit),
        "unfit": len(unfit),
        "partial": bool(unfit),
    }

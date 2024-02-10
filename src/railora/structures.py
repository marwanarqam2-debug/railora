"""Structure register: tunnels, bridges, viaducts, culverts, walls.

Every structure sits on exactly one track section at a stated
chainage, optionally linked to the infrastructure asset that carries
its renewal life, and states the limits a train must respect to pass
it: maximum axle load, track gauge and, where the structure passes
over or around the line, clearance and width. Those limits are
judged against a formation here, once, so assignment, scheduling
and the reports cannot disagree about whether a unit fits.
Inspections and defects live in :mod:`railora.structure_inspections`,
tunnel life-safety systems in :mod:`railora.structure_systems`,
strikes and watches in :mod:`railora.structure_events`, enforceable
restrictions in :mod:`railora.structure_restrictions` and the
health index in :mod:`railora.structure_reports`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import TypeVar

from railora import assets, network, records, values
from railora.errors import ConflictError, StateError, ValidationError, require_transition
from railora.store import Store, utc_now_iso

_T = TypeVar("_T")

STRUCTURE_KINDS = ("tunnel", "bridge", "viaduct", "culvert", "retaining_wall")
STRUCTURE_STATUSES = ("active", "restricted", "closed", "retired")
# Kinds a train passes through or under, so clearance is mandatory.
_CLEARANCE_KINDS = ("tunnel", "bridge", "viaduct")
_SPAN_KINDS = ("bridge", "viaduct")
# Asset kinds a structure may be linked to, by structure kind: the
# asset register already knows bridges and tunnels; the rest link
# to the earthworks-adjacent kinds or stay unlinked.
_ASSET_KINDS = {
    "tunnel": ("tunnel",),
    "bridge": ("bridge",),
    "viaduct": ("bridge",),
    "culvert": ("ballast", "bridge"),
    "retaining_wall": ("ballast",),
}
_STRUCTURE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("restricted", "closed", "retired"),
    "restricted": ("active", "closed", "retired"),
    "closed": ("restricted", "retired"),
    "retired": (),
}


def axle_tonnes(tenths: int) -> float:
    """Axle load in tonnes from stored tenths, for presentation."""
    return round(tenths / 10, 1)


@dataclass(frozen=True)
class StructureRecord(records.ReferencedRecord):
    """A record belonging to one structure, named by its code."""

    structure_code: str


@dataclass(frozen=True)
class ReferencedStructureRecord(StructureRecord):
    """A structure record with a minted human reference."""

    id: int
    reference: str


@dataclass(frozen=True)
class Structure(records.Record):
    code: str
    kind: str
    name: str
    section_id: int
    asset_code: str | None
    chainage_m: int
    length_m: int
    span_m: int | None
    height_m: int | None
    clearance_mm: int | None
    width_mm: int | None
    max_axle_tenths_t: int
    gauge_mm: int
    built_on: str | None
    condition_grade: str
    status: str
    watercourse: str
    created_by: str
    section: str = ""
    section_max_speed_kmh: int = 0
    open_defects: int = 0
    worst_defect_grade: int | None = None
    last_inspected_on: str | None = None
    active_restrictions: int = 0

    presentation_drop = ("section_id", "max_axle_tenths_t")

    @property
    def over_water(self) -> bool:
        """Whether scour and flood watches apply to this structure."""
        return bool(self.watercourse)

    def presentation_extra(self) -> values.Report:
        return {
            "max_axle_load_t": axle_tonnes(self.max_axle_tenths_t),
            "over_water": self.over_water,
        }

    def dated_dict(self, on_day: date) -> values.Report:
        """Presentation as of a day: age and inspection staleness."""
        entry = self.to_dict()
        entry["age_years"] = (
            round((on_day - date.fromisoformat(self.built_on)).days / 365.25, 1)
            if self.built_on
            else None
        )
        entry["inspection_stale"] = self.status != "retired" and (
            self.last_inspected_on is None
            or (on_day - date.fromisoformat(self.last_inspected_on)).days > 365
        )
        return entry


_STRUCTURE_SELECT = (
    "SELECT st.*, s.from_code || '-' || s.to_code AS section, "
    "s.max_speed_kmh AS section_max_speed_kmh, "
    "(SELECT COUNT(*) FROM structure_defects d WHERE d.structure_code = st.code "
    "AND d.status <> 'closed') AS open_defects, "
    "(SELECT MAX(d.grade) FROM structure_defects d WHERE d.structure_code = st.code "
    "AND d.status <> 'closed') AS worst_defect_grade, "
    "(SELECT MAX(i.inspected_on) FROM structure_inspections i "
    "WHERE i.structure_code = st.code) AS last_inspected_on, "
    "(SELECT COUNT(*) FROM structure_restrictions r "
    "WHERE r.structure_code = st.code AND r.status = 'active') "
    "AS active_restrictions "
    "FROM structures st JOIN sections s ON s.id = st.section_id "
)
_structure_from_row = records.row_factory(Structure)

get_structure = records.key_getter(
    _STRUCTURE_SELECT + "WHERE st.code = ?",
    _structure_from_row,
    "structure",
    prepare=lambda code: values.require_code(str(code), field="structure code"),
)


def live_structure(store: Store, code: str, action: str) -> Structure:
    """A structure that can still be worked on; retired is history."""
    structure = get_structure(store, code)
    if structure.status == "retired":
        raise StateError(
            f"structure {structure.code} is retired and cannot be {action}",
            code="structure_retired",
        )
    return structure


def structure_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional structure filter, validated when given."""
    return get_structure(store, code).code if code else None


def _checked_shape(
    kind: str,
    *,
    span_m: int | None,
    height_m: int | None,
    clearance_mm: int | None,
    width_mm: int | None,
) -> tuple[int | None, int | None, int | None, int | None]:
    """Kind-specific dimensions, refused rather than silently dropped."""
    span = values.int_range(span_m, "span_m", 1, 10000) if span_m is not None else None
    height = values.int_range(height_m, "height_m", 1, 1000) if height_m is not None else None
    clearance = (
        values.int_range(clearance_mm, "clearance_mm", 2000, 10000)
        if clearance_mm is not None
        else None
    )
    width = values.int_range(width_mm, "width_mm", 1000, 30000) if width_mm is not None else None
    if kind in _SPAN_KINDS and span is None:
        raise ValidationError(f"a {kind} must state its span", code="structure_span")
    if kind not in _SPAN_KINDS and span is not None:
        raise ValidationError(f"a {kind} has no span to state", code="structure_span")
    if kind == "retaining_wall" and height is None:
        raise ValidationError("a retaining wall must state its height", code="structure_height")
    if kind in _CLEARANCE_KINDS and clearance is None:
        raise ValidationError(f"a {kind} must state its clearance", code="structure_clearance")
    if kind == "tunnel" and width is None:
        raise ValidationError("a tunnel must state its bore width", code="structure_width")
    return span, height, clearance, width


def _checked_asset_link(
    store: Store, kind: str, asset_code: str | None, section_id: int
) -> str | None:
    """The linked asset must exist, suit the kind and share the section."""
    if not asset_code:
        return None
    asset = assets.get_asset(store, asset_code)
    if asset.kind not in _ASSET_KINDS[kind]:
        raise ConflictError(
            f"a {kind} cannot link to a {asset.kind} asset ({asset.code})",
            code="structure_asset_kind",
        )
    if asset.section_id != section_id:
        raise ConflictError(
            f"asset {asset.code} is not on the structure's section",
            code="structure_asset_section",
        )
    return asset.code


def register_structure(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    name: str,
    section_from: str,
    section_to: str,
    chainage_m: int,
    length_m: int,
    max_axle_tenths_t: int,
    span_m: int | None = None,
    height_m: int | None = None,
    clearance_mm: int | None = None,
    width_mm: int | None = None,
    gauge_mm: int = 1435,
    built_on: str | None = None,
    condition_grade: str = "fair",
    asset_code: str | None = None,
    watercourse: str = "",
) -> Structure:
    """Register one structure on its section at a stated chainage."""
    structure_code = values.require_code(code, field="structure code")
    chosen_kind = values.require_choice(kind, STRUCTURE_KINDS, field="kind")
    heading = values.require_text(name, field="structure name", max_length=200)
    chainage = values.int_range(chainage_m, "chainage_m", 0, 500000)
    length = values.int_range(length_m, "length_m", 1, 100000)
    axle = values.int_range(max_axle_tenths_t, "max_axle_tenths_t", 50, 400)
    gauge = values.int_range(gauge_mm, "gauge_mm", 600, 3000)
    grade = assets.require_condition(condition_grade)
    built = values.parse_date(built_on, field="built_on") if built_on else None
    span, height, clearance, width = _checked_shape(
        chosen_kind,
        span_m=span_m,
        height_m=height_m,
        clearance_mm=clearance_mm,
        width_mm=width_mm,
    )
    river = values.optional_text(watercourse, field="watercourse", max_length=120)
    if river and chosen_kind in ("tunnel", "retaining_wall"):
        raise ValidationError(
            f"a {chosen_kind} does not stand over a watercourse",
            code="structure_watercourse",
        )
    with store.mutation(actor) as who:
        section = network.require_section(store, section_from, section_to)
        if chainage + length > section.length_m:
            raise ConflictError(
                f"{structure_code} at chainage {chainage}m for {length}m "
                f"overruns section {section.label} ({section.length_m}m)",
                code="structure_chainage",
            )
        linked = _checked_asset_link(store, chosen_kind, asset_code, section.id)
        if store.fetchone("SELECT code FROM structures WHERE code = ?", (structure_code,)):
            raise ConflictError(
                f"structure {structure_code} already exists", code="structure_exists"
            )
        store.execute(
            "INSERT INTO structures(code, kind, name, section_id, asset_code, "
            "chainage_m, length_m, span_m, height_m, clearance_mm, width_mm, "
            "max_axle_tenths_t, gauge_mm, built_on, condition_grade, status, "
            "watercourse, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                structure_code,
                chosen_kind,
                heading,
                section.id,
                linked,
                chainage,
                length,
                span,
                height,
                clearance,
                width,
                axle,
                gauge,
                built.isoformat() if built else None,
                grade,
                river,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{chosen_kind} on {section.label} at {chainage}m {grade}"
        store.audit(who, "structure.register", "structure", structure_code, detail)
    return get_structure(store, structure_code)


def list_structures(
    store: Store,
    *,
    kind: str | None = None,
    status: str | None = None,
    condition_grade: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    on_date: str | None = None,
) -> list[Structure]:
    """The register, worst condition first, optionally dated."""
    section_id = network.section_filter_id(store, section_from, section_to)
    rows = records.filtered_list(
        store,
        _STRUCTURE_SELECT,
        ("st.kind", "st.status", "st.condition_grade", "st.section_id"),
        (
            values.choice_or_none(kind, STRUCTURE_KINDS, field="kind"),
            values.choice_or_none(status, STRUCTURE_STATUSES, field="status"),
            values.choice_or_none(condition_grade, assets.CONDITION_GRADES, field="condition"),
            section_id,
        ),
        "CASE st.condition_grade WHEN 'critical' THEN 0 WHEN 'poor' THEN 1 "
        "WHEN 'fair' THEN 2 ELSE 3 END, st.code",
        _structure_from_row,
    )
    if on_date:
        values.on_day(on_date)
    return rows


def set_structure_status(
    store: Store, actor: str | None, code: str, status: str, *, reason: str = ""
) -> Structure:
    """Restrict, close, reopen or retire a structure, with a reason.

    Closing or retiring while a restriction is live is refused: the
    restriction is the enforceable record and must be lifted first,
    so the register cannot claim closed while trains are merely
    slowed, or retired while a limit still binds the section.
    """
    wanted = values.require_choice(status, STRUCTURE_STATUSES, field="status")
    why = values.note_text(reason, max_length=500)
    if wanted in ("restricted", "closed") and not why:
        raise ValidationError(
            f"marking a structure {wanted} needs a reason", code="structure_reason"
        )
    with store.mutation(actor) as who:
        structure = get_structure(store, code)
        require_transition(
            f"structure {structure.code}",
            structure.status,
            wanted,
            _STRUCTURE_TRANSITIONS,
        )
        if wanted in ("closed", "retired") and structure.active_restrictions:
            raise ConflictError(
                f"structure {structure.code} has "
                f"{structure.active_restrictions} active restriction(s); "
                "lift them first",
                code="structure_live_restriction",
            )
        if wanted == "retired" and structure.open_defects:
            raise ConflictError(
                f"structure {structure.code} has {structure.open_defects} "
                "open defect(s); close them before retiring it",
                code="structure_open_defects",
            )
        store.execute("UPDATE structures SET status = ? WHERE code = ?", (wanted, structure.code))
        detail = why or f"{structure.status}->{wanted}"
        store.audit(who, f"structure.{wanted}", "structure", structure.code, detail)
    return get_structure(store, code)


def unit_fit_problems(structure: Structure, unit: values.Report) -> list[str]:
    """Why one unit may not pass this structure, limit by limit.

    ``unit`` carries code, axle_load_tenths_t, gauge_mm and
    height_mm as stored on the stock register; a zero axle load or
    height is unstated and reported as such where the structure
    states a limit it must be judged against.
    """
    problems: list[str] = []
    code = str(unit["code"])
    axle = records.as_int(unit["axle_load_tenths_t"])
    if axle == 0:
        problems.append(
            f"unit {code} states no axle load; {structure.code} "
            f"allows {axle_tonnes(structure.max_axle_tenths_t)}t"
        )
    elif axle > structure.max_axle_tenths_t:
        problems.append(
            f"unit {code} axle load {axle_tonnes(axle)}t exceeds "
            f"{structure.code} limit {axle_tonnes(structure.max_axle_tenths_t)}t"
        )
    if records.as_int(unit["gauge_mm"]) != structure.gauge_mm:
        problems.append(
            f"unit {code} gauge {unit['gauge_mm']}mm does not match "
            f"{structure.code} gauge {structure.gauge_mm}mm"
        )
    height = records.as_int(unit["height_mm"])
    if structure.clearance_mm is not None:
        if height == 0:
            problems.append(
                f"unit {code} states no height; {structure.code} "
                f"clearance is {structure.clearance_mm}mm"
            )
        elif height > structure.clearance_mm:
            problems.append(
                f"unit {code} height {height}mm exceeds "
                f"{structure.code} clearance {structure.clearance_mm}mm"
            )
    return problems


def check_unit(store: Store, structure_code: str, unit_code: str) -> values.Report:
    """Whether one stock unit may pass one structure, and why not."""
    structure = get_structure(store, structure_code)
    wanted = values.require_code(unit_code, field="unit code")
    row = store.fetchone(
        "SELECT code, kind, status, axle_load_tenths_t, gauge_mm, height_mm "
        "FROM stock_units WHERE code = ?",
        (wanted,),
    )
    if row is None:
        raise ConflictError(f"unit {wanted} does not exist", code="unit_not_found")
    problems = unit_fit_problems(structure, dict(row))
    if structure.status == "closed":
        problems.append(f"structure {structure.code} is closed")
    return {
        "structure": structure.code,
        "kind": structure.kind,
        "section": structure.section,
        "unit": wanted,
        "max_axle_load_t": axle_tonnes(structure.max_axle_tenths_t),
        "clearance_mm": structure.clearance_mm,
        "ok": not problems,
        "problems": problems,
        "partial": bool(problems),
    }


def structures_on_section(store: Store, section_id: int) -> list[Structure]:
    """Live structures on one section, in chainage order."""
    return store.query(
        _STRUCTURE_SELECT + "WHERE st.section_id = ? AND st.status <> 'retired' "
        "ORDER BY st.chainage_m, st.code",
        (section_id,),
        _structure_from_row,
    )


def structure_list_factory(
    select: str,
    factory: Callable[[sqlite3.Row], _T],
    order: str,
    filters: tuple[records.FilterSpec, ...],
    *,
    structure_column: str = "structure_code",
) -> Callable[..., list[_T]]:
    """register_list_factory keyed by structure, for structure registers."""
    return records.register_list_factory(
        select,
        factory,
        order,
        filters,
        key_keyword="structure_code",
        key_column=structure_column,
        key_validator=structure_code_or_none,
    )


def possession_for_section(store: Store, possession_id: int | None, section_id: int) -> int | None:
    """A linked possession must exist and close the structure's section."""
    if possession_id is None:
        return None
    wanted = values.int_range(possession_id, "possession_id", 1, 10**9)
    row = store.fetchone("SELECT section_id, status FROM possessions WHERE id = ?", (wanted,))
    if row is None:
        raise ConflictError(f"possession {wanted} does not exist", code="possession_not_found")
    if int(row["section_id"]) != section_id:
        raise ConflictError(
            f"possession {wanted} does not close the structure's section",
            code="structure_possession_section",
        )
    if row["status"] in ("completed", "cancelled"):
        raise ConflictError(
            f"possession {wanted} is {row['status']} and cannot carry work",
            code="structure_possession_state",
        )
    return wanted


def linked_defect_id(store: Store, defect_reference: str | None, structure_code: str) -> int | None:
    """Resolve a defect link, refusing another structure's defect."""
    defect_id = records.linked_reference_id(
        store,
        "structure_defects",
        defect_reference,
        "structure defect",
        "structure_defect_not_found",
    )
    if defect_id is not None:
        row = store.fetchone(
            "SELECT structure_code FROM structure_defects WHERE id = ?", (defect_id,)
        )
        if row is None or row["structure_code"] != structure_code:
            raise ConflictError(
                "the linked defect belongs to another structure",
                code="structure_work_defect",
            )
    return defect_id

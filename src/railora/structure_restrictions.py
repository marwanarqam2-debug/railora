"""Structural restrictions and their enforcement in scheduling.

A restriction is the enforceable consequence of a structure's
state: a speed limit, an axle-load cap, a height (gauge) cap or an
outright closure on the structure's section for a stated window.
It must be justified on record -- the structure restricted or
closed, in poor or critical condition, carrying a grade-4+ defect,
or naming the defect that caused it -- so a limit is never a
free-floating number. Enforcement is one function,
:func:`service_problems`, called when a service is validated and
again when it is published: a closure bars the section, a speed
restriction bars a timetable that runs the leg faster than the
limit allows, and axle/height caps are judged against every unit
in the formation. Lifting early is a second person's decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import (
    network,
    records,
    structure_inspections,
    structures,
    timetable,
    values,
)
from railora.errors import ConflictError, StateError, second_person
from railora.records import insert_register
from railora.store import Store

RESTRICTION_KINDS = ("speed", "axle_load", "gauge", "closure")
RESTRICTION_STATUSES = ("active", "lifted")


@dataclass(frozen=True)
class StructureRestriction(structures.ReferencedStructureRecord):
    section_id: int
    section: str
    kind: str
    limit_kmh: int | None
    max_axle_tenths_t: int | None
    max_height_mm: int | None
    reason: str
    defect_id: int | None
    defect_reference: str | None
    imposed_on: str
    expires_on: str
    status: str
    imposed_by: str
    lift_note: str
    lifted_by: str | None
    lifted_on: str | None

    presentation_drop_extra = ("section_id", "defect_id", "max_axle_tenths_t")

    def in_force_on(self, day: date) -> bool:
        return (
            self.status == "active" and self.imposed_on <= str(day) <= self.expires_on
        )

    def presentation_extra(self) -> values.Report:
        return {
            "max_axle_load_t": (
                structures.axle_tonnes(self.max_axle_tenths_t)
                if self.max_axle_tenths_t is not None
                else None
            )
        }


_RESTRICTION_SELECT = (
    "SELECT r.*, s.from_code || '-' || s.to_code AS section, "
    "d.reference AS defect_reference FROM structure_restrictions r "
    "JOIN sections s ON s.id = r.section_id "
    "LEFT JOIN structure_defects d ON d.id = r.defect_id "
)
_restriction_from_row = records.row_factory(StructureRestriction)
get_restriction = records.reference_getter(
    _RESTRICTION_SELECT + "WHERE r.reference = ?",
    _restriction_from_row,
    "structure restriction",
)


def _justified(structure: structures.Structure, defect_id: int | None) -> bool:
    if defect_id is not None:
        return True
    if structure.status in ("restricted", "closed"):
        return True
    if structure.condition_grade in ("poor", "critical"):
        return True
    return (structure.worst_defect_grade or 0) >= 4


def impose_restriction(
    store: Store,
    actor: str | None,
    structure_code: str,
    *,
    kind: str,
    imposed_on: str,
    expires_on: str,
    reason: str,
    limit_kmh: int | None = None,
    max_axle_tenths_t: int | None = None,
    max_height_mm: int | None = None,
    defect_reference: str | None = None,
) -> StructureRestriction:
    """Impose an expiring structural restriction, justified on record."""
    chosen = values.require_choice(kind, RESTRICTION_KINDS, field="kind")
    imposed = values.parse_date(imposed_on, field="imposed_on")
    expires = values.parse_date(expires_on, field="expires_on")
    if expires <= imposed:
        raise ConflictError(
            "a restriction must expire after it is imposed", code="expiry_order"
        )
    why = values.require_text(reason, field="reason", max_length=500)
    speed = (
        values.int_range(limit_kmh, "limit_kmh", 5, 350)
        if limit_kmh is not None
        else None
    )
    axle = (
        values.int_range(max_axle_tenths_t, "max_axle_tenths_t", 50, 400)
        if max_axle_tenths_t is not None
        else None
    )
    height = (
        values.int_range(max_height_mm, "max_height_mm", 2000, 10000)
        if max_height_mm is not None
        else None
    )
    stated = {"speed": speed, "axle_load": axle, "gauge": height, "closure": None}
    for name, value in stated.items():
        if name == chosen and name != "closure" and value is None:
            raise ConflictError(
                f"a {chosen} restriction must state its limit",
                code="structure_restriction_limit",
            )
        if name != chosen and value is not None:
            raise ConflictError(
                f"a {chosen} restriction does not state a {name} limit",
                code="structure_restriction_limit",
            )
    with store.mutation(actor) as who:
        structure = structures.live_structure(store, structure_code, "restricted")
        defect_id = structure_inspections.linked_defect_id(
            store, defect_reference, structure.code
        )
        if defect_id is not None:
            defect = structure_inspections.get_defect(store, defect_reference or "")
            if defect.status == "closed":
                raise ConflictError(
                    "a closed defect cannot justify a restriction",
                    code="structure_restriction_defect",
                )
        if not _justified(structure, defect_id):
            raise ConflictError(
                f"structure {structure.code} is {structure.status} in "
                f"{structure.condition_grade} condition with no serious "
                "defect; a restriction needs a justification on record",
                code="structure_restriction_unjustified",
            )
        section = network.get_section(store, structure.section_id)
        if speed is not None and speed >= section.max_speed_kmh:
            raise ConflictError(
                f"a restriction of {speed} km/h does not slow section "
                f"{section.label} (line speed {section.max_speed_kmh})",
                code="restriction_not_slower",
            )
        if axle is not None and axle >= structure.max_axle_tenths_t:
            raise ConflictError(
                f"an axle cap of {structures.axle_tonnes(axle)}t does not "
                f"tighten {structure.code}'s own "
                f"{structures.axle_tonnes(structure.max_axle_tenths_t)}t limit",
                code="structure_restriction_not_tighter",
            )
        if (
            height is not None
            and structure.clearance_mm is not None
            and height >= structure.clearance_mm
        ):
            raise ConflictError(
                f"a height cap of {height}mm does not tighten "
                f"{structure.code}'s {structure.clearance_mm}mm clearance",
                code="structure_restriction_not_tighter",
            )
        reference = records.new_reference(store, "structure_restrictions", "XR")
        insert_register(
            store,
            who,
            "structure_restrictions",
            (
                "structure.restriction_impose",
                "structure",
                structure.code,
                f"{chosen} until {expires.isoformat()}: {why}",
            ),
            reference,
            structure_code=structure.code,
            section_id=structure.section_id,
            kind=chosen,
            limit_kmh=speed,
            max_axle_tenths_t=axle,
            max_height_mm=height,
            reason=why,
            defect_id=defect_id,
            imposed_on=imposed.isoformat(),
            expires_on=expires.isoformat(),
            status="active",
            stamp=("imposed_by", "created_at"),
        )
        if chosen == "closure" and structure.status == "active":
            store.execute(
                "UPDATE structures SET status = 'closed' WHERE code = ?",
                (structure.code,),
            )
        elif structure.status == "active":
            store.execute(
                "UPDATE structures SET status = 'restricted' WHERE code = ?",
                (structure.code,),
            )
    return get_restriction(store, reference)


def lift_restriction(
    store: Store, actor: str | None, reference: str, *, on_date: str, note: str = ""
) -> StructureRestriction:
    """Lift a restriction early; a second person, never its imposer.

    Lifting the last live restriction returns a restricted (not
    closed) structure to active, so the register and the enforceable
    record cannot disagree about whether trains are slowed.
    """
    lift_day = values.on_day(on_date)
    lift_note = values.note_text(note, max_length=500)
    with store.mutation(actor) as who:
        restriction = get_restriction(store, reference)
        if restriction.status != "active":
            raise StateError(
                f"structure restriction {restriction.reference} is already lifted",
                code="structure_restriction_state",
            )
        second_person(
            who,
            restriction.imposed_by,
            "a structure restriction must be lifted by someone other than its imposer",
        )
        if lift_day.isoformat() < restriction.imposed_on:
            raise ConflictError(
                "a restriction cannot be lifted before it was imposed",
                code="lift_order",
            )
        store.execute(
            "UPDATE structure_restrictions SET status = 'lifted', "
            "lifted_by = ?, lifted_on = ?, lift_note = ? WHERE id = ?",
            (who, lift_day.isoformat(), lift_note, restriction.id),
        )
        remaining = store.scalar_int(
            "SELECT COUNT(*) AS n FROM structure_restrictions "
            "WHERE structure_code = ? AND status = 'active'",
            (restriction.structure_code,),
            "n",
        )
        if remaining == 0:
            store.execute(
                "UPDATE structures SET status = 'active' WHERE code = ? AND status = 'restricted'",
                (restriction.structure_code,),
            )
        store.audit(
            who,
            "structure.restriction_lift",
            "structure",
            restriction.structure_code,
            restriction.reference,
        )
    return get_restriction(store, reference)


_list_restrictions = structures.structure_list_factory(
    _RESTRICTION_SELECT,
    _restriction_from_row,
    "r.expires_on, r.reference",
    (
        (
            "status",
            "r.status",
            values.choice_validator(RESTRICTION_STATUSES, field="status"),
        ),
        ("kind", "r.kind", values.choice_validator(RESTRICTION_KINDS, field="kind")),
    ),
    structure_column="r.structure_code",
)


def list_restrictions(
    store: Store,
    *,
    section_from: str | None = None,
    section_to: str | None = None,
    on_date: str | None = None,
    **filters: str | None,
) -> list[StructureRestriction]:
    """Restrictions by expiry; dated/section listings narrow further."""
    rows = _list_restrictions(store, **filters)
    section_id = network.section_filter_id(store, section_from, section_to)
    if section_id is not None:
        rows = [row for row in rows if row.section_id == section_id]
    if on_date:
        judged = values.on_day(on_date)
        rows = [row for row in rows if row.in_force_on(judged)]
    return rows


def live_restrictions(
    store: Store, section: network.Section, day: date
) -> list[StructureRestriction]:
    """Restrictions in force on one section on one day.

    Filtered by section id directly: callers judging every leg of a
    service already hold the section, and resolving it again per
    leg would break the batched-scan rule.
    """
    return [
        row
        for row in _list_restrictions(store)
        if row.section_id == section.id and row.in_force_on(day)
    ]


def effective_limits(
    store: Store, from_code: str, to_code: str, *, on_date: str
) -> values.Report:
    """What actually binds a section on a limits_day, structure by structure.

    Line speed as slowed by every live speed restriction, the
    tightest axle and height caps, whether the section is closed
    by a structure, and each live structure's own stated limits.
    """
    limits_day = values.on_day(on_date)
    section = network.require_section(store, from_code, to_code)
    live = live_restrictions(store, section, limits_day)
    speeds = [row.limit_kmh for row in live if row.limit_kmh is not None]
    axles = [row.max_axle_tenths_t for row in live if row.max_axle_tenths_t is not None]
    heights = [row.max_height_mm for row in live if row.max_height_mm is not None]
    on_section = structures.structures_on_section(store, section.id)
    return {
        "section": section.label,
        "on": limits_day.isoformat(),
        "line_speed_kmh": section.max_speed_kmh,
        "effective_kmh": min([section.max_speed_kmh, *speeds]),
        "closed": any(row.kind == "closure" for row in live)
        or any(entry.status == "closed" for entry in on_section),
        "max_axle_load_t": (structures.axle_tonnes(min(axles)) if axles else None),
        "max_height_mm": min(heights) if heights else None,
        "structures": [entry.to_dict() for entry in on_section],
        "restrictions": [row.to_dict() for row in live],
        "partial": bool(live),
    }


def _leg_minutes(service: timetable.Service) -> list[tuple[str, str, int]]:
    """Each leg as (from, to, scheduled minutes), dwell excluded."""
    legs: list[tuple[str, str, int]] = []
    for first, second in zip(service.stops, service.stops[1:], strict=False):
        if first.departure_min is None or second.arrival_min is None:
            continue
        legs.append(
            (
                first.station_code,
                second.station_code,
                second.arrival_min - first.departure_min,
            )
        )
    return legs


def service_problems(
    store: Store, service: timetable.Service, *, extra_unit: values.Report | None = None
) -> list[str]:
    """Structural bars to running this service on its date.

    Every leg's section is judged against its live structures and
    restrictions: closure bars the leg, a speed restriction bars a
    leg timetabled faster than the limit, and axle/height caps --
    the structure's own and any restriction's -- are judged against
    every unit in the formation. A service with no formation yet is
    judged on closure and speed alone; assignment re-judges fit.
    """
    day = date.fromisoformat(service.service_date)
    sections = network.sections_by_pair(store)
    units = store.fetchall(
        "SELECT u.code AS code, u.axle_load_tenths_t AS axle_load_tenths_t, "
        "u.gauge_mm AS gauge_mm, u.height_mm AS height_mm "
        "FROM formations f JOIN stock_units u ON u.id = f.unit_id "
        "WHERE f.service_id = ? ORDER BY u.code",
        (service.id,),
    )
    unit_rows = [dict(row) for row in units]
    if extra_unit is not None:
        unit_rows.append(extra_unit)
    # Structures and restrictions are loaded once and grouped by
    # section, so judging a service never queries per leg.
    structures_by_section: dict[int, list[structures.Structure]] = {}
    for structure in structures.list_structures(store):
        if structure.status != "retired":
            structures_by_section.setdefault(structure.section_id, []).append(structure)
    restrictions_by_section: dict[int, list[StructureRestriction]] = {}
    for restriction in _list_restrictions(store):
        if restriction.in_force_on(day):
            restrictions_by_section.setdefault(restriction.section_id, []).append(
                restriction
            )
    problems: list[str] = []
    for origin, destination, minutes in _leg_minutes(service):
        section = sections.get((origin, destination))
        if section is None:
            continue
        for structure in structures_by_section.get(section.id, []):
            if structure.status == "closed":
                problems.append(
                    f"structure {structure.code} ({structure.kind}) on {section.label} is closed"
                )
                continue
            for unit in unit_rows:
                problems.extend(structures.unit_fit_problems(structure, unit))
        for restriction in restrictions_by_section.get(section.id, []):
            label = f"restriction {restriction.reference} on {section.label}"
            if restriction.kind == "closure":
                problems.append(f"{label} closes the section")
            elif restriction.kind == "speed" and restriction.limit_kmh is not None:
                fastest = section.length_m / 1000.0 / restriction.limit_kmh * 60.0
                if minutes < fastest:
                    problems.append(
                        f"{label} limits {origin}-{destination} to "
                        f"{restriction.limit_kmh} km/h ({fastest:.1f} min) "
                        f"but the timetable allows {minutes} min"
                    )
            elif restriction.kind == "axle_load" and restriction.max_axle_tenths_t:
                for unit in unit_rows:
                    axle = int(unit["axle_load_tenths_t"])
                    if axle == 0 or axle > restriction.max_axle_tenths_t:
                        problems.append(
                            f"{label} caps axle load at "
                            f"{structures.axle_tonnes(restriction.max_axle_tenths_t)}t; "
                            f"unit {unit['code']} states "
                            f"{structures.axle_tonnes(axle)}t"
                        )
            elif restriction.kind == "gauge" and restriction.max_height_mm:
                for unit in unit_rows:
                    height = int(unit["height_mm"])
                    if height == 0 or height > restriction.max_height_mm:
                        problems.append(
                            f"{label} caps height at "
                            f"{restriction.max_height_mm}mm; unit "
                            f"{unit['code']} states {height}mm"
                        )
    # One statement per problem, however many legs repeat it.
    return list(dict.fromkeys(problems))


def require_unit_fit(
    store: Store, service: timetable.Service, unit: values.Report
) -> None:
    """Refuse assigning a unit a structure on the route bars.

    Assignment is where a formation is made; publishing re-judges
    the same bars, so a restriction imposed after assignment still
    stops the train, and one already standing stops the assignment.
    """
    problems = [
        problem
        for problem in service_problems(store, service, extra_unit=unit)
        if str(unit["code"]) in problem or "closes" in problem or "is closed" in problem
    ]
    if problems:
        raise ConflictError(problems[0], code="structure_unit_barred")

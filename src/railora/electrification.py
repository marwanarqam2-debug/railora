"""Electrification register: feeder stations and electrical sections.

A feeder station is the grid connection at a station, stating its
supply voltage, total capacity and firm (N-1) capacity. An
electrical section is a length of overhead line, third rail or
neutral gap laid over one track section between two chainages, fed
by exactly one feeder unless it is neutral -- a neutral section is
dead by construction and carries no voltage to state. Compatibility
between a unit and an electrical section is judged here, once, so
capacity planning, degraded working and the reports cannot disagree
about whether a formation can draw current. Isolation permits and
power events live in :mod:`railora.power_permits`, demand against
capacity and pantograph inspections in :mod:`railora.power_capacity`,
health and plans in :mod:`railora.power_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import assets, network, records, values
from railora.errors import ConflictError, StateError, ValidationError, require_transition
from railora.power_feeders import feeder_code_or_none, get_feeder
from railora.store import Store, utc_now_iso

ELECTRICAL_KINDS = ("overhead", "third_rail", "neutral")
ELECTRICAL_STATUSES = ("energised", "degraded", "isolated", "retired")
_ELECTRICAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "energised": ("degraded", "isolated", "retired"),
    "degraded": ("energised", "isolated", "retired"),
    "isolated": ("energised", "degraded", "retired"),
    "retired": (),
}


@dataclass(frozen=True)
class ElectricalSection(records.Record):
    code: str
    name: str
    kind: str
    section_id: int
    feeder_code: str | None
    asset_code: str | None
    start_chainage_m: int
    end_chainage_m: int
    voltage_v: int
    max_current_a: int
    contact_height_mm: int | None
    condition_grade: str
    status: str
    created_by: str
    section: str = ""
    feeder_status: str | None = None
    open_events: int = 0
    active_permits: int = 0

    presentation_drop = ("section_id",)

    @property
    def length_m(self) -> int:
        return self.end_chainage_m - self.start_chainage_m

    @property
    def live(self) -> bool:
        """Whether a train can draw current here right now."""
        return self.status in ("energised", "degraded") and self.feeder_status in (
            "active",
            "degraded",
        )

    def presentation_extra(self) -> values.Report:
        return {"length_m": self.length_m, "live": self.live}

    def dated_dict(self, on_day: date) -> values.Report:
        """Presentation as of a day: permit and event pressure."""
        entry = self.to_dict()
        entry["as_of"] = on_day.isoformat()
        entry["needs_attention"] = self.status != "retired" and (
            self.open_events > 0 or self.condition_grade in ("poor", "critical")
        )
        return entry


_ELECTRICAL_SELECT = (
    "SELECT e.*, s.from_code || '-' || s.to_code AS section, "
    "f.status AS feeder_status, "
    "(SELECT COUNT(*) FROM power_events p WHERE p.electrical_code = e.code "
    "AND p.status IN ('open', 'investigating')) AS open_events, "
    "(SELECT COUNT(*) FROM isolation_permits i WHERE i.electrical_code = e.code "
    "AND i.status = 'active') AS active_permits "
    "FROM electrical_sections e JOIN sections s ON s.id = e.section_id "
    "LEFT JOIN feeder_stations f ON f.code = e.feeder_code "
)
_electrical_from_row = records.row_factory(ElectricalSection)

_electrical_from_row = records.row_factory(ElectricalSection)

get_electrical = records.key_getter(
    _ELECTRICAL_SELECT + "WHERE e.code = ?",
    _electrical_from_row,
    "electrical section",
    prepare=lambda code: values.require_code(str(code), field="electrical code"),
)


def electrical_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional electrical-section filter, validated when given."""
    return get_electrical(store, code).code if code else None


def live_electrical(store: Store, code: str, action: str) -> ElectricalSection:
    """An electrical section that can still be worked on."""
    electrical = get_electrical(store, code)
    if electrical.status == "retired":
        raise StateError(
            f"electrical section {electrical.code} is retired and cannot be {action}",
            code="electrical_retired",
        )
    return electrical


def _checked_electrical_shape(
    kind: str,
    *,
    feeder_code: str | None,
    voltage_v: int,
    max_current_a: int,
    contact_height_mm: int | None,
) -> tuple[int, int, int | None]:
    """Kind-specific supply figures, refused rather than dropped."""
    voltage = values.int_range(voltage_v, "voltage_v", 0, 50000)
    current = values.int_range(max_current_a, "max_current_a", 0, 20000)
    contact = (
        values.int_range(contact_height_mm, "contact_height_mm", 3000, 8000)
        if contact_height_mm is not None
        else None
    )
    if kind == "neutral":
        if feeder_code or voltage or current or contact is not None:
            raise ValidationError(
                "a neutral section is dead: no feeder, voltage, current or contact height",
                code="neutral_supply",
            )
        return 0, 0, None
    if not feeder_code:
        raise ValidationError(f"a {kind} section must name its feeder", code="electrical_feeder")
    if not voltage or not current:
        raise ValidationError(
            f"a {kind} section must state voltage and current limit", code="electrical_supply"
        )
    if kind == "overhead" and contact is None:
        raise ValidationError(
            "an overhead section must state its contact height", code="electrical_contact"
        )
    if kind == "third_rail" and contact is not None:
        raise ValidationError(
            "a third-rail section has no contact height to state", code="electrical_contact"
        )
    return voltage, current, contact


def register_electrical(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    name: str,
    section_from: str,
    section_to: str,
    start_chainage_m: int,
    end_chainage_m: int,
    feeder_code: str | None = None,
    voltage_v: int = 0,
    max_current_a: int = 0,
    contact_height_mm: int | None = None,
    condition_grade: str = "fair",
    asset_code: str | None = None,
) -> ElectricalSection:
    """Register one electrical section over its track section.

    The track section must itself be electrified, the chainages must
    lie inside it, a live section's voltage must match its feeder's
    supply, and no two live sections of the same kind may overlap on
    the same track -- overlapping supplies are how a pantograph
    bridges two feeders. A linked asset must be overhead line
    equipment on the same section.
    """
    electrical_code = values.require_code(code, field="electrical code")
    chosen_kind = values.require_choice(kind, ELECTRICAL_KINDS, field="kind")
    heading = values.require_text(name, field="electrical name", max_length=200)
    start = values.int_range(start_chainage_m, "start_chainage_m", 0, 500000)
    end = values.int_range(end_chainage_m, "end_chainage_m", 1, 500000)
    if end <= start:
        raise ValidationError(
            "end chainage must be after start chainage", code="electrical_chainage"
        )
    grade = assets.require_condition(condition_grade)
    voltage, current, contact = _checked_electrical_shape(
        chosen_kind,
        feeder_code=feeder_code,
        voltage_v=voltage_v,
        max_current_a=max_current_a,
        contact_height_mm=contact_height_mm,
    )
    with store.mutation(actor) as who:
        section = network.require_section(store, section_from, section_to)
        if not section.electrified:
            raise ConflictError(
                f"section {section.label} is not electrified; "
                "an electrical section cannot be laid over it",
                code="section_not_electrified",
            )
        if end > section.length_m:
            raise ConflictError(
                f"{electrical_code} ends at {end}m beyond section "
                f"{section.label} ({section.length_m}m)",
                code="electrical_chainage",
            )
        feeder = None
        if feeder_code:
            feeder = get_feeder(store, feeder_code)
            if feeder.status == "retired":
                raise StateError(f"feeder {feeder.code} is retired", code="feeder_retired")
            if feeder.supply_voltage_v != voltage:
                raise ConflictError(
                    f"feeder {feeder.code} supplies {feeder.supply_voltage_v}V, "
                    f"not the stated {voltage}V",
                    code="feeder_voltage",
                )
        linked = None
        if asset_code:
            asset = assets.get_asset(store, asset_code)
            if asset.kind != "overhead_line" or asset.section_id != section.id:
                raise ConflictError(
                    f"asset {asset.code} is not overhead line equipment on {section.label}",
                    code="electrical_asset",
                )
            linked = asset.code
        overlap = store.fetchone(
            "SELECT code FROM electrical_sections WHERE section_id = ? AND kind = ? "
            "AND status <> 'retired' AND start_chainage_m < ? AND ? < end_chainage_m",
            (section.id, chosen_kind, end, start),
        )
        if overlap is not None:
            raise ConflictError(
                f"{chosen_kind} section {overlap['code']} already covers part of "
                f"{start}-{end}m on {section.label}",
                code="electrical_overlap",
            )
        if store.fetchone(
            "SELECT code FROM electrical_sections WHERE code = ?", (electrical_code,)
        ):
            raise ConflictError(
                f"electrical section {electrical_code} already exists", code="electrical_exists"
            )
        store.execute(
            "INSERT INTO electrical_sections(code, name, kind, section_id, feeder_code, "
            "asset_code, start_chainage_m, end_chainage_m, voltage_v, max_current_a, "
            "contact_height_mm, condition_grade, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'energised', ?, ?)",
            (
                electrical_code,
                heading,
                chosen_kind,
                section.id,
                feeder.code if feeder else None,
                linked,
                start,
                end,
                voltage,
                current,
                contact,
                grade,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{chosen_kind} on {section.label} {start}-{end}m {voltage}V"
        store.audit(who, "power.electrical_register", "electrical_section", electrical_code, detail)
    return get_electrical(store, electrical_code)


def list_electrical(
    store: Store,
    *,
    kind: str | None = None,
    status: str | None = None,
    feeder_code: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    on_date: str | None = None,
) -> list[ElectricalSection]:
    """The register, worst condition first, optionally dated."""
    section_id = network.section_filter_id(store, section_from, section_to)
    rows = records.filtered_list(
        store,
        _ELECTRICAL_SELECT,
        ("e.kind", "e.status", "e.feeder_code", "e.section_id"),
        (
            values.choice_or_none(kind, ELECTRICAL_KINDS, field="kind"),
            values.choice_or_none(status, ELECTRICAL_STATUSES, field="status"),
            feeder_code_or_none(store, feeder_code),
            section_id,
        ),
        "CASE e.condition_grade WHEN 'critical' THEN 0 WHEN 'poor' THEN 1 "
        "WHEN 'fair' THEN 2 ELSE 3 END, e.code",
        _electrical_from_row,
    )
    if on_date:
        values.on_day(on_date)
    return rows


def set_electrical_status(
    store: Store, actor: str | None, code: str, status: str, *, reason: str = ""
) -> ElectricalSection:
    """Degrade, isolate, re-energise or retire an electrical section.

    Re-energising under an active isolation permit is refused: the
    permit is the enforceable record that people are working earthed
    under it, and it must be surrendered first. Retiring with open
    power events is refused for the same reason.
    """
    wanted = values.require_choice(status, ELECTRICAL_STATUSES, field="status")
    why = values.note_text(reason, max_length=500)
    if wanted in ("degraded", "isolated") and not why:
        raise ValidationError(
            f"marking an electrical section {wanted} needs a reason", code="electrical_reason"
        )
    with store.mutation(actor) as who:
        electrical = get_electrical(store, code)
        require_transition(
            f"electrical section {electrical.code}",
            electrical.status,
            wanted,
            _ELECTRICAL_TRANSITIONS,
        )
        if wanted == "energised" and electrical.active_permits:
            raise ConflictError(
                f"{electrical.code} has {electrical.active_permits} active isolation "
                "permit(s); surrender them before re-energising",
                code="electrical_permit_live",
            )
        if wanted == "retired" and (electrical.open_events or electrical.active_permits):
            raise ConflictError(
                f"{electrical.code} has open power events or active permits; "
                "close them before retiring it",
                code="electrical_live_records",
            )
        store.execute(
            "UPDATE electrical_sections SET status = ? WHERE code = ?", (wanted, electrical.code)
        )
        store.audit(
            who,
            f"power.electrical_{wanted}",
            "electrical_section",
            electrical.code,
            why or f"{electrical.status}->{wanted}",
        )
    return get_electrical(store, code)


def electrical_on_section(store: Store, section_id: int) -> list[ElectricalSection]:
    """Live electrical sections on one track section, chainage order."""
    return store.query(
        _ELECTRICAL_SELECT + "WHERE e.section_id = ? AND e.status <> 'retired' "
        "ORDER BY e.start_chainage_m, e.code",
        (section_id,),
        _electrical_from_row,
    )

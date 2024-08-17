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
from railora.errors import (
    ConflictError,
    StateError,
    ValidationError,
    require_transition,
)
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
    stated_voltage_v = values.int_range(voltage_v, "voltage_v", 0, 50000)
    stated_current_a = values.int_range(max_current_a, "max_current_a", 0, 20000)
    stated_contact_mm = (
        values.int_range(contact_height_mm, "contact_height_mm", 3000, 8000)
        if contact_height_mm is not None
        else None
    )
    if kind == "neutral":
        if (
            feeder_code
            or stated_voltage_v
            or stated_current_a
            or stated_contact_mm is not None
        ):
            raise ValidationError(
                "a neutral section is dead: no feeder, voltage, current or contact height",
                code="neutral_supply",
            )
        return 0, 0, None
    if not feeder_code:
        raise ValidationError(
            f"a {kind} section must name its feeder", code="electrical_feeder"
        )
    if not stated_voltage_v or not stated_current_a:
        raise ValidationError(
            f"a {kind} section must state voltage and current limit",
            code="electrical_supply",
        )
    if kind == "overhead" and stated_contact_mm is None:
        raise ValidationError(
            "an overhead section must state its contact height",
            code="electrical_contact",
        )
    if kind == "third_rail" and stated_contact_mm is not None:
        raise ValidationError(
            "a third-rail section has no contact height to state",
            code="electrical_contact",
        )
    return stated_voltage_v, stated_current_a, stated_contact_mm


def register_electrical(
    store: Store,
    actor: str | None,
    code: str,
    *,
    name: str,
    kind: str,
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
    new_electrical_code = values.require_code(code, field="electrical code")
    section_kind = values.require_choice(kind, ELECTRICAL_KINDS, field="kind")
    section_name = values.require_text(name, field="electrical name", max_length=200)
    start_chainage = values.int_range(start_chainage_m, "start_chainage_m", 0, 500000)
    end_chainage = values.int_range(end_chainage_m, "end_chainage_m", 1, 500000)
    if end_chainage <= start_chainage:
        raise ValidationError(
            "end chainage must be after start chainage", code="electrical_chainage"
        )
    section_condition = assets.require_condition(condition_grade)
    section_voltage_v, section_current_a, contact_height = _checked_electrical_shape(
        section_kind,
        feeder_code=feeder_code,
        voltage_v=voltage_v,
        max_current_a=max_current_a,
        contact_height_mm=contact_height_mm,
    )
    with store.mutation(actor) as who:
        track_section = network.require_section(store, section_from, section_to)
        if not track_section.electrified:
            raise ConflictError(
                f"section {track_section.label} is not electrified; "
                "an electrical section cannot be laid over it",
                code="section_not_electrified",
            )
        if end_chainage > track_section.length_m:
            raise ConflictError(
                f"{new_electrical_code} ends at {end_chainage}m beyond section "
                f"{track_section.label} ({track_section.length_m}m)",
                code="electrical_chainage",
            )
        supplying_feeder = None
        if feeder_code:
            supplying_feeder = get_feeder(store, feeder_code)
            if supplying_feeder.status == "retired":
                raise StateError(
                    f"feeder {supplying_feeder.code} is retired", code="feeder_retired"
                )
            if supplying_feeder.supply_voltage_v != section_voltage_v:
                raise ConflictError(
                    f"feeder {supplying_feeder.code} supplies "
                    f"{supplying_feeder.supply_voltage_v}V, "
                    f"not the stated {section_voltage_v}V",
                    code="feeder_voltage",
                )
        linked_asset_code = None
        if asset_code:
            linked_asset = assets.get_asset(store, asset_code)
            if (
                linked_asset.kind != "overhead_line"
                or linked_asset.section_id != track_section.id
            ):
                raise ConflictError(
                    f"asset {linked_asset.code} is not overhead line "
                    f"equipment on {track_section.label}",
                    code="electrical_asset",
                )
            linked_asset_code = linked_asset.code
        overlapping_section = store.fetchone(
            "SELECT code FROM electrical_sections WHERE section_id = ? AND kind = ? "
            "AND status <> 'retired' AND start_chainage_m < ? AND ? < end_chainage_m",
            (track_section.id, section_kind, end_chainage, start_chainage),
        )
        if overlapping_section is not None:
            raise ConflictError(
                f"{section_kind} section {overlapping_section['code']} already covers part of "
                f"{start_chainage}-{end_chainage}m on {track_section.label}",
                code="electrical_overlap",
            )
        if store.fetchone(
            "SELECT code FROM electrical_sections WHERE code = ?",
            (new_electrical_code,),
        ):
            raise ConflictError(
                f"electrical section {new_electrical_code} already exists",
                code="electrical_exists",
            )
        store.execute(
            "INSERT INTO electrical_sections(code, name, kind, section_id, feeder_code, "
            "asset_code, start_chainage_m, end_chainage_m, voltage_v, max_current_a, "
            "contact_height_mm, condition_grade, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'energised', ?, ?)",
            (
                new_electrical_code,
                section_name,
                section_kind,
                track_section.id,
                supplying_feeder.code if supplying_feeder else None,
                linked_asset_code,
                start_chainage,
                end_chainage,
                section_voltage_v,
                section_current_a,
                contact_height,
                section_condition,
                who,
                utc_now_iso(),
            ),
        )
        register_detail = (
            f"{section_kind} on {track_section.label} "
            f"{start_chainage}-{end_chainage}m {section_voltage_v}V"
        )
        store.audit(
            who,
            "power.electrical_register",
            "electrical_section",
            new_electrical_code,
            register_detail,
        )
    return get_electrical(store, new_electrical_code)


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
    filter_section_id = network.section_filter_id(store, section_from, section_to)
    electrical_rows = records.filtered_list(
        store,
        _ELECTRICAL_SELECT,
        ("e.kind", "e.status", "e.feeder_code", "e.section_id"),
        (
            values.choice_or_none(kind, ELECTRICAL_KINDS, field="kind"),
            values.choice_or_none(status, ELECTRICAL_STATUSES, field="status"),
            feeder_code_or_none(store, feeder_code),
            filter_section_id,
        ),
        "CASE e.condition_grade WHEN 'critical' THEN 0 WHEN 'poor' THEN 1 "
        "WHEN 'fair' THEN 2 ELSE 3 END, e.code",
        _electrical_from_row,
    )
    if on_date:
        values.on_day(on_date)
    return electrical_rows


def apply_electrical_status(store: Store, code: str, status: str) -> None:
    """Restate an electrical section's status inside a transaction.

    Permits, events and the register itself all move a section
    between energised, degraded and isolated as a consequence of
    their own records; the write lives here so no other register
    updates this table directly.
    """
    store.execute(
        "UPDATE electrical_sections SET status = ? WHERE code = ?", (status, code)
    )


def set_electrical_status(
    store: Store, actor: str | None, code: str, status: str, *, reason: str = ""
) -> ElectricalSection:
    """Degrade, isolate, re-energise or retire an electrical section.

    Re-energising under an active isolation permit is refused: the
    permit is the enforceable record that people are working earthed
    under it, and it must be surrendered first. Retiring with open
    power events is refused for the same reason.
    """
    target_status = values.require_choice(status, ELECTRICAL_STATUSES, field="status")
    status_reason = values.note_text(reason, max_length=500)
    if target_status in ("degraded", "isolated") and not status_reason:
        raise ValidationError(
            f"marking an electrical section {target_status} needs a reason",
            code="electrical_reason",
        )
    with store.mutation(actor) as who:
        moving_section = get_electrical(store, code)
        require_transition(
            f"electrical section {moving_section.code}",
            moving_section.status,
            target_status,
            _ELECTRICAL_TRANSITIONS,
        )
        if target_status == "energised" and moving_section.active_permits:
            raise ConflictError(
                f"{moving_section.code} has {moving_section.active_permits} active isolation "
                "permit(s); surrender them before re-energising",
                code="electrical_permit_live",
            )
        if target_status == "retired" and (
            moving_section.open_events or moving_section.active_permits
        ):
            raise ConflictError(
                f"{moving_section.code} has open power events or active permits; "
                "close them before retiring it",
                code="electrical_live_records",
            )
        apply_electrical_status(store, moving_section.code, target_status)
        store.audit(
            who,
            f"power.electrical_{target_status}",
            "electrical_section",
            moving_section.code,
            status_reason or f"{moving_section.status}->{target_status}",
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

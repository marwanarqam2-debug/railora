"""Feeder stations: the grid connection behind every live section.

A feeder states its supply voltage, total capacity and firm (N-1)
capacity -- what remains with the largest transformer out of
service. Demand is judged against both figures in
:mod:`railora.power_capacity`; electrical sections name exactly one
feeder in :mod:`railora.electrification`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import assets, network, records, values
from railora.errors import ConflictError, ValidationError, require_transition
from railora.store import Store, utc_now_iso

FEEDER_STATUSES = ("active", "degraded", "offline", "retired")
_FEEDER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("degraded", "offline", "retired"),
    "degraded": ("active", "offline", "retired"),
    "offline": ("active", "degraded", "retired"),
    "retired": (),
}


@dataclass(frozen=True)
class FeederStation(records.Record):
    code: str
    name: str
    station_code: str
    supply_voltage_v: int
    capacity_kw: int
    firm_capacity_kw: int
    condition_grade: str
    status: str
    commissioned_on: str | None
    created_by: str
    electrical_sections: int = 0
    live_sections: int = 0

    @property
    def firm_percent(self) -> float:
        """Firm capacity as a share of total, percent."""
        return round(self.firm_capacity_kw * 100 / self.capacity_kw, 1)

    def presentation_extra(self) -> values.Report:
        return {"firm_percent": self.firm_percent}


_FEEDER_SELECT = (
    "SELECT f.*, (SELECT COUNT(*) FROM electrical_sections e "
    "WHERE e.feeder_code = f.code) AS electrical_sections, "
    "(SELECT COUNT(*) FROM electrical_sections e WHERE e.feeder_code = f.code "
    "AND e.status IN ('energised', 'degraded')) AS live_sections "
    "FROM feeder_stations f "
)
_feeder_from_row = records.row_factory(FeederStation)

get_feeder = records.key_getter(
    _FEEDER_SELECT + "WHERE f.code = ?",
    _feeder_from_row,
    "feeder station",
    prepare=lambda code: values.require_code(str(code), field="feeder code"),
)


def feeder_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional feeder filter, validated when given."""
    return get_feeder(store, code).code if code else None


def register_feeder(
    store: Store,
    actor: str | None,
    code: str,
    *,
    name: str,
    station_code: str,
    supply_voltage_v: int,
    capacity_kw: int,
    firm_capacity_kw: int,
    condition_grade: str = "fair",
    commissioned_on: str | None = None,
) -> FeederStation:
    """Register one feeder station at its station."""
    feeder_code = values.require_code(code, field="feeder code")
    heading = values.require_text(name, field="feeder name", max_length=200)
    voltage = values.int_range(supply_voltage_v, "supply_voltage_v", 100, 50000)
    capacity = values.int_range(capacity_kw, "capacity_kw", 1, 500000)
    firm = values.int_range(firm_capacity_kw, "firm_capacity_kw", 0, 500000)
    if firm > capacity:
        raise ValidationError(
            "firm capacity cannot exceed total capacity", code="feeder_firm_capacity"
        )
    grade = assets.require_condition(condition_grade)
    commissioned = (
        values.parse_date(commissioned_on, field="commissioned_on") if commissioned_on else None
    )
    with store.mutation(actor) as who:
        station = network.get_station(store, station_code)
        if store.fetchone("SELECT code FROM feeder_stations WHERE code = ?", (feeder_code,)):
            raise ConflictError(
                f"feeder station {feeder_code} already exists", code="feeder_exists"
            )
        store.execute(
            "INSERT INTO feeder_stations(code, name, station_code, supply_voltage_v, "
            "capacity_kw, firm_capacity_kw, condition_grade, status, commissioned_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                feeder_code,
                heading,
                station.code,
                voltage,
                capacity,
                firm,
                grade,
                commissioned.isoformat() if commissioned else None,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{voltage}V {capacity}kW firm {firm}kW at {station.code}"
        store.audit(who, "power.feeder_register", "feeder_station", feeder_code, detail)
    return get_feeder(store, feeder_code)


list_feeders = records.list_factory(
    _FEEDER_SELECT,
    _feeder_from_row,
    "f.code",
    (
        records.choice_filter("status", "f.status", FEEDER_STATUSES, field="status"),
        records.choice_filter(
            "condition_grade", "f.condition_grade", assets.CONDITION_GRADES, field="condition"
        ),
        records.station_filter("f.station_code"),
    ),
)


def set_feeder_status(
    store: Store, actor: str | None, code: str, status: str, *, reason: str = ""
) -> FeederStation:
    """Degrade, take offline, restore or retire a feeder station.

    Retiring while electrical sections still name the feeder is
    refused: those sections would claim a supply that no longer
    exists, so they must be retired or re-fed first.
    """
    wanted = values.require_choice(status, FEEDER_STATUSES, field="status")
    why = values.note_text(reason, max_length=500)
    if wanted in ("degraded", "offline") and not why:
        raise ValidationError(f"marking a feeder {wanted} needs a reason", code="feeder_reason")
    with store.mutation(actor) as who:
        feeder = get_feeder(store, code)
        require_transition(f"feeder {feeder.code}", feeder.status, wanted, _FEEDER_TRANSITIONS)
        if wanted == "retired" and feeder.electrical_sections:
            raise ConflictError(
                f"feeder {feeder.code} still feeds {feeder.electrical_sections} "
                "electrical section(s); retire or re-feed them first",
                code="feeder_in_use",
            )
        store.execute("UPDATE feeder_stations SET status = ? WHERE code = ?", (wanted, feeder.code))
        store.audit(
            who, f"power.feeder_{wanted}", "feeder_station", feeder.code, why or feeder.status
        )
    return get_feeder(store, code)

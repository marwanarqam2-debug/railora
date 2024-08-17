"""The wagon fleet register: profiles, suitability and compatibility.

A wagon is a stock unit first -- identity, capacity, gauge, height,
length and status live there and are never restated. The profile
adds what the formation never needed to know: what sort of wagon it
is, its tare and volume, the brake system and coupler it must match
in a train, its loading gauge, who owns it, which dangerous-goods
classes it is permitted to carry, and how often it must be
inspected. Suitability is judged from the type as well as the
permit: a tank may carry flammable liquid, an open wagon may not,
whatever a profile claims, so registering a profile that permits
what the type cannot carry is refused at the door.

Compatibility answers one question whole -- may this wagon take
this load, in this train, on this gauge -- as a problem list rather
than a first-failure exception, because a planner fixing a consist
needs every reason at once. Assignment in
:mod:`railora.wagon_cycles` refuses on the same list.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import freight_flows, invoicing_customers, records, stock, values
from railora.errors import ConflictError, NotFoundError
from railora.records import choice_filters, insert_register, store_filter
from railora.store import Store, utc_now_iso

WAGON_TYPES = (
    "open",
    "covered",
    "flat",
    "tank",
    "hopper",
    "container",
    "refrigerated",
    "bulk",
    "car_carrier",
    "timber",
)
BRAKE_SYSTEMS = ("air", "vacuum", "electropneumatic", "dual", "none")
COUPLER_KINDS = ("screw", "automatic", "buckeye", "bar")
LOADING_GAUGES = ("standard", "wide", "narrow", "continental")
HAZARD_CLASSES = freight_flows.HAZARD_CLASSES
DEFAULT_INSPECTION_INTERVAL_DAYS = 180

# Which dangerous-goods classes each wagon type may physically
# carry. The profile permit can only narrow this, never widen it.
TYPE_HAZARDS: dict[str, tuple[str, ...]] = {
    "open": ("none",),
    "covered": ("none", "flammable", "toxic"),
    "flat": ("none", "flammable"),
    "tank": ("none", "flammable", "corrosive", "toxic"),
    "hopper": ("none", "corrosive"),
    "container": ("none", "flammable", "corrosive", "toxic"),
    "refrigerated": ("none",),
    "bulk": ("none", "corrosive"),
    "car_carrier": ("none", "flammable"),
    "timber": ("none",),
}
# Types that must state a volume to mean anything, and types whose
# load is measured by weight alone.
VOLUME_TYPES = ("tank", "hopper", "covered", "refrigerated", "bulk")


@dataclass(frozen=True)
class WagonProfile(records.Record):
    """One wagon: unit identity joined to its fleet profile."""

    unit_id: int
    unit_code: str
    wagon_type: str
    tare_kg: int
    volume_litres: int
    brake_system: str
    coupler_kind: str
    loading_gauge: str
    owner_code: str | None
    permitted_hazards: str
    inspection_interval_days: int
    built_year: int | None
    capacity_kg: int
    gauge_mm: int
    height_mm: int
    length_m: int
    home_station: str
    status: str
    created_by: str

    presentation_drop = ("unit_id", "permitted_hazards")

    @property
    def hazards(self) -> tuple[str, ...]:
        return tuple(part for part in self.permitted_hazards.split(",") if part)

    @property
    def gross_kg(self) -> int:
        """Tare plus payload capacity: the heaviest it may run."""
        return self.tare_kg + self.capacity_kg

    def presentation_extra(self) -> values.Report:
        return {
            "permitted_hazards": list(self.hazards),
            "gross_kg": self.gross_kg,
            "volume_m3": round(self.volume_litres / 1000, 1),
        }


_PROFILE_SELECT = (
    "SELECT p.unit_id, u.code AS unit_code, p.wagon_type, p.tare_kg, "
    "p.volume_litres, p.brake_system, p.coupler_kind, p.loading_gauge, "
    "p.owner_code, p.permitted_hazards, p.inspection_interval_days, "
    "p.built_year, u.capacity_kg, u.gauge_mm, u.height_mm, u.length_m, "
    "u.home_station, u.status, p.created_by FROM wagon_profiles p "
    "JOIN stock_units u ON u.id = p.unit_id "
)
_profile_from_row = records.row_factory(WagonProfile)


def require_wagon(store: Store, code: str) -> stock.StockUnit:
    """The named unit, refusing anything that is not a wagon."""
    unit = stock.get_unit(store, code)
    if unit.kind != "wagon":
        raise ConflictError(
            f"unit {unit.code} is a {unit.kind}, not a wagon", code="not_a_wagon"
        )
    return unit


def get_profile(store: Store, unit_code: str) -> WagonProfile:
    unit = require_wagon(store, unit_code)
    row = store.fetchone(_PROFILE_SELECT + "WHERE p.unit_id = ?", (unit.id,))
    if row is None:
        raise NotFoundError(
            f"wagon {unit.code} has no fleet profile", code="wagon_profile_not_found"
        )
    return _profile_from_row(row)


def profile_or_none(store: Store, unit_id: int) -> WagonProfile | None:
    return store.optional(
        _PROFILE_SELECT + "WHERE p.unit_id = ?", (unit_id,), _profile_from_row
    )


def unit_filter(column: str) -> records.StoreFilterSpec:
    """The unit_code list filter every wagon register shares."""
    return store_filter(
        "unit_code", column, lambda s, c: require_wagon(s, c).id if c else None
    )


list_profiles = records.list_factory(
    _PROFILE_SELECT,
    _profile_from_row,
    "u.code",
    (
        *choice_filters(
            ("wagon_type", "p.wagon_type", WAGON_TYPES),
            ("brake_system", "p.brake_system", BRAKE_SYSTEMS, "brake"),
            ("status", "u.status", stock.UNIT_STATUSES),
        ),
        records.code_filter("owner_code", "p.owner_code", field="owner code"),
    ),
)


def parse_hazards(text: str, wagon_type: str) -> str:
    """A permitted-hazard list, canonical and within the type's reach."""
    parts = [part.strip().lower() for part in text.split(",") if part.strip()]
    if not parts:
        raise ConflictError(
            "permitted hazards must name at least 'none'", code="hazard_permit"
        )
    chosen: list[str] = []
    for part in parts:
        hazard = values.require_choice(part, HAZARD_CLASSES, field="hazard_class")
        if hazard not in chosen:
            chosen.append(hazard)
    if "none" not in chosen:
        chosen.insert(0, "none")
    allowed = TYPE_HAZARDS[wagon_type]
    beyond = [hazard for hazard in chosen if hazard not in allowed]
    if beyond:
        raise ConflictError(
            f"a {wagon_type} wagon cannot carry {', '.join(beyond)}; "
            f"its type allows {', '.join(allowed)}",
            code="hazard_type_unsuitable",
        )
    return ",".join(hazard for hazard in HAZARD_CLASSES if hazard in chosen)


@dataclass(frozen=True)
class ProfileDraft:
    """A wagon profile as the fleet register states it."""

    wagon_type: str
    tare_kg: int = 0
    volume_litres: int = 0
    brake_system: str = "air"
    coupler_kind: str = "screw"
    loading_gauge: str = "standard"
    owner_code: str | None = None
    permitted_hazards: str = "none"
    inspection_interval_days: int = DEFAULT_INSPECTION_INTERVAL_DAYS
    built_year: int | None = None


def _validated(draft: ProfileDraft) -> tuple[object, ...]:
    wagon_type = values.require_choice(
        draft.wagon_type, WAGON_TYPES, field="wagon_type"
    )
    tare = values.int_range(draft.tare_kg, "tare_kg", 0, 200000)
    volume = values.int_range(draft.volume_litres, "volume_litres", 0, 10000000)
    if wagon_type in VOLUME_TYPES and not volume:
        raise ConflictError(
            f"a {wagon_type} wagon must state its volume", code="wagon_volume_required"
        )
    brake = values.require_choice(
        draft.brake_system, BRAKE_SYSTEMS, field="brake_system"
    )
    coupler = values.require_choice(
        draft.coupler_kind, COUPLER_KINDS, field="coupler_kind"
    )
    gauge = values.require_choice(
        draft.loading_gauge, LOADING_GAUGES, field="loading_gauge"
    )
    hazards = parse_hazards(draft.permitted_hazards, wagon_type)
    interval = values.int_range(
        draft.inspection_interval_days, "inspection_interval_days", 1, 3650
    )
    built = (
        values.int_range(draft.built_year, "built_year", 1900, 2100)
        if draft.built_year is not None
        else None
    )
    return wagon_type, tare, volume, brake, coupler, gauge, hazards, interval, built


def register_wagon(
    store: Store, actor: str | None, unit_code: str, draft: ProfileDraft
) -> WagonProfile:
    """Give a wagon unit its fleet profile; one profile per wagon."""
    fields = _validated(draft)
    with store.mutation(actor) as who:
        unit = require_wagon(store, unit_code)
        if not unit.capacity_kg:
            raise ConflictError(
                f"wagon {unit.code} states no freight capacity",
                code="wagon_no_capacity",
            )
        if profile_or_none(store, unit.id) is not None:
            raise ConflictError(
                f"wagon {unit.code} already has a fleet profile",
                code="wagon_profile_exists",
            )
        owner = (
            invoicing_customers.get_customer(store, draft.owner_code).code
            if draft.owner_code
            else None
        )
        insert_register(
            store,
            who,
            "wagon_profiles",
            ("wagon.register", "wagon", unit.code, str(fields[0])),
            unit_id=unit.id,
            wagon_type=fields[0],
            tare_kg=fields[1],
            volume_litres=fields[2],
            brake_system=fields[3],
            coupler_kind=fields[4],
            loading_gauge=fields[5],
            owner_code=owner,
            permitted_hazards=fields[6],
            inspection_interval_days=fields[7],
            built_year=fields[8],
        )
    return get_profile(store, unit_code)


def update_profile(
    store: Store, actor: str | None, unit_code: str, draft: ProfileDraft
) -> WagonProfile:
    """Restate a profile whole, audited; assignments already made stand."""
    fields = _validated(draft)
    with store.mutation(actor) as who:
        profile = get_profile(store, unit_code)
        owner = (
            invoicing_customers.get_customer(store, draft.owner_code).code
            if draft.owner_code
            else None
        )
        store.execute(
            "UPDATE wagon_profiles SET wagon_type = ?, tare_kg = ?, "
            "volume_litres = ?, brake_system = ?, coupler_kind = ?, "
            "loading_gauge = ?, owner_code = ?, permitted_hazards = ?, "
            "inspection_interval_days = ?, built_year = ?, updated_by = ?, "
            "updated_at = ? WHERE unit_id = ?",
            (*fields[:6], owner, *fields[6:], who, utc_now_iso(), profile.unit_id),
        )
        store.audit(
            who, "wagon.profile_update", "wagon", profile.unit_code, str(fields[0])
        )
    return get_profile(store, unit_code)


def unprofiled_wagons(store: Store) -> list[stock.StockUnit]:
    """Wagon units with no fleet profile yet, code order."""
    return [
        unit
        for unit in stock.list_units(store)
        if unit.kind == "wagon" and profile_or_none(store, unit.id) is None
    ]


def brake_compatible(wagon_brake: str, train_brake: str) -> bool:
    """Dual-braked wagons run in either system; unbraked in none."""
    if wagon_brake == "none" or train_brake == "none":
        return False
    return wagon_brake == train_brake or "dual" in (wagon_brake, train_brake)


def coupler_compatible(wagon_coupler: str, train_coupler: str) -> bool:
    """Buckeye and automatic couple together; bar only to itself."""
    if wagon_coupler == train_coupler:
        return True
    return {wagon_coupler, train_coupler} == {"buckeye", "automatic"}


def compatibility(
    store: Store,
    unit_code: str,
    *,
    hazard_class: str = "none",
    weight_kg: int = 0,
    brake_system: str | None = None,
    coupler_kind: str | None = None,
    gauge_mm: int | None = None,
    loading_gauge: str | None = None,
) -> values.Report:
    """May this wagon take this load in this train: every problem."""
    profile = get_profile(store, unit_code)
    hazard = values.require_choice(hazard_class, HAZARD_CLASSES, field="hazard_class")
    weight = values.int_range(weight_kg, "weight_kg", 0, 200000)
    problems: list[values.Report] = []

    def problem(code: str, detail: str) -> None:
        problems.append({"code": code, "detail": detail})

    if profile.status != "available":
        problem("wagon_not_available", f"wagon is {profile.status}")
    if weight > profile.capacity_kg:
        problem(
            "wagon_overloaded",
            f"{weight} kg exceeds capacity {profile.capacity_kg} kg",
        )
    if hazard not in TYPE_HAZARDS[profile.wagon_type]:
        problem(
            "hazard_type_unsuitable",
            f"a {profile.wagon_type} wagon cannot carry {hazard} freight",
        )
    elif hazard not in profile.hazards:
        problem(
            "hazard_not_permitted",
            f"wagon is not permitted for {hazard} freight",
        )
    if brake_system is not None:
        wanted = values.require_choice(
            brake_system, BRAKE_SYSTEMS, field="brake_system"
        )
        if not brake_compatible(profile.brake_system, wanted):
            problem(
                "brake_incompatible",
                f"{profile.brake_system} brakes do not run in a {wanted} train",
            )
    if coupler_kind is not None:
        wanted_coupler = values.require_choice(
            coupler_kind, COUPLER_KINDS, field="coupler_kind"
        )
        if not coupler_compatible(profile.coupler_kind, wanted_coupler):
            problem(
                "coupler_incompatible",
                f"{profile.coupler_kind} coupler does not mate with {wanted_coupler}",
            )
    if gauge_mm is not None:
        wanted_gauge = values.int_range(gauge_mm, "gauge_mm", 600, 3000)
        if profile.gauge_mm != wanted_gauge:
            problem(
                "gauge_mismatch",
                f"wagon gauge {profile.gauge_mm}mm, route gauge {wanted_gauge}mm",
            )
    if loading_gauge is not None:
        wanted_loading = values.require_choice(
            loading_gauge, LOADING_GAUGES, field="loading_gauge"
        )
        if profile.loading_gauge != wanted_loading:
            problem(
                "loading_gauge_mismatch",
                f"wagon loading gauge {profile.loading_gauge}, route {wanted_loading}",
            )
    return {
        "wagon": profile.unit_code,
        "wagon_type": profile.wagon_type,
        "hazard_class": hazard,
        "weight_kg": weight,
        "compatible": not problems,
        "problems": problems,
        "partial": bool(problems),
    }


def require_compatible(store: Store, unit_code: str, **judged: object) -> WagonProfile:
    """The profile, refusing with the first compatibility problem."""
    verdict = compatibility(store, unit_code, **judged)  # type: ignore[arg-type]
    problems = values.report_rows(verdict["problems"])
    if problems:
        raise ConflictError(str(problems[0]["detail"]), code=str(problems[0]["code"]))
    return get_profile(store, unit_code)


def identity_fields(
    profile: WagonProfile, *, owner: bool = True, status: bool = False
) -> values.Report:
    """The wagon/type/owner/status head every wagon report row shares."""
    fields: values.Report = {
        "wagon": profile.unit_code,
        "wagon_type": profile.wagon_type,
    }
    if owner:
        fields["owner"] = profile.owner_code
    if status:
        fields["status"] = profile.status
    return fields


def fleet_summary(store: Store) -> values.Report:
    """Fleet size by type, brake and status, capacity and owners."""
    profiles = list_profiles(store)
    by_type = records.tally(profiles, "wagon_type")
    by_brake = records.tally(profiles, "brake_system")
    by_status = records.tally(profiles, "status")
    unprofiled = unprofiled_wagons(store)
    return {
        "wagons": len(profiles),
        "unprofiled": len(unprofiled),
        "unprofiled_codes": [unit.code for unit in unprofiled],
        "by_type": by_type,
        "by_brake": by_brake,
        "by_status": by_status,
        "capacity_kg": sum(profile.capacity_kg for profile in profiles),
        "available_capacity_kg": sum(
            profile.capacity_kg for profile in profiles if profile.status == "available"
        ),
        "owners": sorted(
            {profile.owner_code for profile in profiles if profile.owner_code}
        ),
        "partial": bool(unprofiled),
    }

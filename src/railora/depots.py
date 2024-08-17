"""Depot operations: depots, roads and unit stabling allocations.

A depot sits at one station and holds roads (sidings) of stated
length; a unit stabled on a road occupies its own length of that
road, one live allocation per unit, and an electric unit needs an
electrified road. Stabling is tied to the timetable at both ends:
arrival names the service that brought the unit in (its destination
is the depot station, the unit in its formation, stabling no earlier
than the service ends) and departure names the service taking it out
(origin the depot station, departure no later than it starts). A
unit booked on any other service inside the stabling window cannot
be stabled at all -- a unit is never in service and in the depot at
once. Formation stabling and departure move every unit of one
service together onto, or off, one road, atomically.

Stabling allocations live in :mod:`railora.stabling`, shunt moves
between roads in :mod:`railora.shunt_moves` and occupancy reporting
in :mod:`railora.depot_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, stock, values
from railora.errors import ConflictError, StateError
from railora.records import store_filter
from railora.store import Store, utc_now_iso

ROAD_KINDS = ("stabling", "maintenance", "reception", "wash", "fuel")
DEPOT_STATUSES = ("active", "closed")
ROAD_STATUSES = ("open", "closed")


@dataclass(frozen=True)
class Depot(records.Record):
    code: str
    station_code: str
    name: str
    status: str


@dataclass(frozen=True)
class DepotRoad(records.Record):
    id: int
    depot_code: str
    code: str
    kind: str
    length_m: int
    electrified: bool
    status: str


_depot_from_row = records.row_factory(Depot)
_road_from_row = records.row_factory(DepotRoad)

get_depot = records.key_getter(
    "SELECT * FROM depots WHERE code = ?",
    _depot_from_row,
    "depot",
    prepare=lambda code: values.require_code(str(code), field="depot code"),
)


def audit_depot(
    store: Store, who: str, action: str, entity: str, ref: str, detail: str
) -> None:
    store.audit(who, f"depot.{action}", entity, ref, detail)


def add_depot(
    store: Store, actor: str | None, code: str, *, station_code: str, name: str
) -> Depot:
    depot_code = values.require_code(code, field="depot code")
    depot_name = values.require_text(name, field="depot name")
    with store.mutation(actor) as who:
        depot_station = network.get_station(store, station_code)
        if store.fetchone("SELECT code FROM depots WHERE code = ?", (depot_code,)):
            raise ConflictError(
                f"depot {depot_code} already exists", code="depot_exists"
            )
        store.execute(
            "INSERT INTO depots(code, station_code, name, created_by, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (depot_code, depot_station.code, depot_name, who, utc_now_iso()),
        )
        audit_depot(store, who, "add", "depot", depot_code, depot_station.code)
    return get_depot(store, depot_code)


def depot_filter(column: str, keyword: str = "depot") -> records.StoreFilterSpec:
    """A list filter naming a depot, validated against the register."""
    return store_filter(
        keyword,
        column,
        lambda store, code: (
            get_depot(store, values.code_or_none(code, field="depot code")).code
            if code
            else None
        ),
    )


list_depots = records.list_factory(
    "SELECT * FROM depots ",
    _depot_from_row,
    "code",
    (
        records.choice_filter("status", "status", DEPOT_STATUSES, field="status"),
        records.station_filter("station_code"),
    ),
)


def close_depot(store: Store, actor: str | None, code: str) -> Depot:
    with store.mutation(actor) as who:
        closing_depot = get_depot(store, code)
        if closing_depot.status == "closed":
            raise StateError(
                f"depot {closing_depot.code} is already closed", code="depot_closed"
            )
        stabled = store.scalar_int(
            "SELECT COUNT(*) AS n FROM stabling_allocations a "
            "JOIN depot_roads r ON r.id = a.road_id "
            "WHERE r.depot_code = ? AND a.status = 'stabled'",
            (closing_depot.code,),
            "n",
        )
        moves = store.scalar_int(
            "SELECT COUNT(*) AS n FROM shunt_moves WHERE depot_code = ? "
            "AND status IN ('planned', 'authorised')",
            (closing_depot.code,),
            "n",
        )
        if stabled or moves:
            raise StateError(
                f"depot {closing_depot.code} still holds {stabled} stabled unit(s) and "
                f"{moves} live shunt move(s); clear them before closing",
                code="depot_not_empty",
            )
        store.execute(
            "UPDATE depots SET status = 'closed' WHERE code = ?", (closing_depot.code,)
        )
        audit_depot(
            store, who, "close", "depot", closing_depot.code, closing_depot.station_code
        )
    return get_depot(store, code)


def add_road(
    store: Store,
    actor: str | None,
    depot_code: str,
    code: str,
    *,
    kind: str,
    length_m: int,
    road_electrified: bool = False,
) -> DepotRoad:
    road_code = values.require_code(code, field="road code")
    road_kind = values.require_choice(kind, ROAD_KINDS, field="kind")
    length = values.require_int_range(
        length_m, field="length_m", minimum=10, maximum=5000
    )
    with store.mutation(actor) as who:
        depot = active_depot(store, depot_code)
        if store.fetchone(
            "SELECT id FROM depot_roads WHERE depot_code = ? AND code = ?",
            (depot.code, road_code),
        ):
            raise ConflictError(
                f"road {road_code} already exists at {depot.code}", code="road_exists"
            )
        store.execute(
            "INSERT INTO depot_roads(depot_code, code, kind, length_m, electrified, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                depot.code,
                road_code,
                road_kind,
                length,
                int(road_electrified),
                who,
                utc_now_iso(),
            ),
        )
        audit_depot(store, who, "road_add", "depot", depot.code, road_code)
    return get_road(store, depot_code, road_code)


def get_road(store: Store, depot_code: str, road_code: str) -> DepotRoad:
    road_depot = get_depot(store, depot_code)
    wanted = values.require_code(road_code, field="road code")
    road_row = store.fetchone(
        "SELECT * FROM depot_roads WHERE depot_code = ? AND code = ?",
        (road_depot.code, wanted),
    )
    return _road_from_row(
        records.require_found(
            road_row,
            f"road {wanted} does not exist at {road_depot.code}",
            "road_not_found",
        )
    )


_list_roads = records.list_factory(
    "SELECT * FROM depot_roads ",
    _road_from_row,
    "code",
    (
        records.value_filter("depot_code", "depot_code"),
        records.choice_filter("status", "status", ROAD_STATUSES, field="status"),
    ),
)


def list_roads(
    store: Store, depot_code: str, *, status: str | None = None
) -> list[DepotRoad]:
    return _list_roads(
        store, depot_code=get_depot(store, depot_code).code, status=status
    )


def set_road_status(
    store: Store, actor: str | None, depot_code: str, road_code: str, status: str
) -> DepotRoad:
    wanted = values.require_choice(status, ROAD_STATUSES, field="status")
    with store.mutation(actor) as who:
        target_road = get_road(store, depot_code, road_code)
        if wanted == "closed" and road_used_m(store, target_road.id):
            raise StateError(
                f"road {target_road.code} at {target_road.depot_code} still holds stabled units",
                code="road_not_empty",
            )
        store.execute(
            "UPDATE depot_roads SET status = ? WHERE id = ?", (wanted, target_road.id)
        )
        audit_depot(
            store,
            who,
            f"road_{wanted}",
            "depot",
            target_road.depot_code,
            target_road.code,
        )
    return get_road(store, depot_code, road_code)


def active_depot(store: Store, code: str) -> Depot:
    found_depot = get_depot(store, code)
    if found_depot.status != "active":
        raise StateError(f"depot {found_depot.code} is closed", code="depot_closed")
    return found_depot


def open_road(store: Store, depot_code: str, road_code: str) -> DepotRoad:
    road = get_road(store, depot_code, road_code)
    if road.status != "open":
        raise StateError(
            f"road {road.code} at {depot_code} is closed", code="road_closed"
        )
    return road


def road_used_m(store: Store, road_id: int) -> int:
    """Metres of one road occupied by live stabling allocations."""
    return store.scalar_int(
        "SELECT COALESCE(SUM(u.length_m), 0) AS n FROM stabling_allocations a "
        "JOIN stock_units u ON u.id = a.unit_id "
        "WHERE a.road_id = ? AND a.status = 'stabled'",
        (road_id,),
        "n",
    )


def check_road_fits(
    store: Store, road: DepotRoad, units: list[stock.StockUnit]
) -> None:
    """Length capacity and electrification for units joining a road."""
    for unit in units:
        if unit.power == "electric" and not road.electrified:
            raise ConflictError(
                f"electric unit {unit.code} needs an electrified road; "
                f"{road.code} at {road.depot_code} is not",
                code="road_not_electrified",
            )
    needed = sum(unit.length_m for unit in units)
    free = road.length_m - road_used_m(store, road.id)
    if needed > free:
        raise ConflictError(
            f"road {road.code} at {road.depot_code} has {free} m free; "
            f"{needed} m of stock does not fit",
            code="road_full",
        )

"""Unit stabling allocations: entry and formation stabling.

An allocation ties a unit to one depot road from a dated start,
optionally to a planned departure, and to the services at both ends:
arrival names the service that brought the unit in and departure the
service taking it out. A unit booked on any other service inside the
window cannot be stabled -- never in service and in the depot at
once. Formation stabling and departure move every unit of one
service together onto, or off, one road, atomically. Depots and
roads themselves live in :mod:`railora.depots`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import depots, records, stock, timetable, values
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso

STABLING_STATUSES = ("stabled", "departed")


@dataclass(frozen=True)
class Stabling(records.Record):
    id: int
    reference: str
    unit_code: str
    depot_code: str
    road_code: str
    status: str
    starts_on: str
    starts_min: int
    planned_out_on: str | None
    planned_out_min: int | None
    departed_on: str | None
    departed_min: int | None
    arrival_service: str | None
    arrival_date: str | None
    departure_service: str | None
    departure_date: str | None

    presentation_drop = ("starts_min", "planned_out_min", "departed_min")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "starts": values.format_clock(self.starts_min),
            "planned_out": (
                values.format_clock(self.planned_out_min)
                if self.planned_out_min is not None
                else None
            ),
            "departed": (
                values.format_clock(self.departed_min) if self.departed_min is not None else None
            ),
        }


_stabling_from_row = records.row_factory(Stabling)
_STABLING_SELECT = (
    "SELECT a.*, u.code AS unit_code, r.depot_code AS depot_code, "
    "r.code AS road_code, arr.code AS arrival_service, "
    "arr.service_date AS arrival_date, dep.code AS departure_service, "
    "dep.service_date AS departure_date FROM stabling_allocations a "
    "JOIN stock_units u ON u.id = a.unit_id "
    "JOIN depot_roads r ON r.id = a.road_id "
    "LEFT JOIN services arr ON arr.id = a.arrival_service_id "
    "LEFT JOIN services dep ON dep.id = a.departure_service_id "
)

get_allocation = records.reference_getter(
    _STABLING_SELECT + "WHERE a.reference = ?", _stabling_from_row, "stabling allocation"
)


def absolute_moment(day: date, minute: int) -> int:
    return day.toordinal() * 24 * 60 + minute


def _check_not_in_service(
    store: Store, unit: stock.StockUnit, start: int, end: int | None, arrival_service_id: int | None
) -> None:
    booked_rows = store.fetchall(
        "SELECT s.id AS id FROM formations f JOIN services s ON s.id = f.service_id "
        "WHERE f.unit_id = ? AND s.status <> 'cancelled'",
        (unit.id,),
    )
    for service in timetable.services_by_ids(store, [row["id"] for row in booked_rows]):
        if service.id == arrival_service_id:
            continue
        booked_window = stock.service_window(service)
        if booked_window and booked_window[1] > start and (end is None or booked_window[0] < end):
            raise ConflictError(
                f"unit {unit.code} works {service.code} on {service.service_date}; "
                "it cannot be stabled over that service",
                code="unit_in_service",
            )


def _arrival_service(
    store: Store,
    arrival_depot: depots.Depot,
    arrival_code: str | None,
    arrival_date: str | None,
    start: int,
) -> timetable.Service | None:
    if bool(arrival_code) != bool(arrival_date):
        raise ConflictError(
            "an arrival service needs both its code and date", code="depot_service_pair"
        )
    if not arrival_code or not arrival_date:
        return None
    arriving_service = timetable.get_service(store, arrival_code, arrival_date)
    if (
        arriving_service.status == "cancelled"
        or arriving_service.destination != arrival_depot.station_code
    ):
        raise ConflictError(
            f"{arriving_service.code} on {arriving_service.service_date} does not arrive at "
            f"{arrival_depot.station_code}, the station of depot {arrival_depot.code}",
            code="depot_arrival_station",
        )
    arrival_window = stock.service_window(arriving_service)
    if arrival_window and start < arrival_window[1]:
        raise ConflictError(
            f"stabling starts before {arriving_service.code} arrives", code="depot_arrival_early"
        )
    return arriving_service


def _check_not_stabled(store: Store, unit: stock.StockUnit) -> None:
    if store.fetchone(
        "SELECT id FROM stabling_allocations WHERE unit_id = ? AND status = 'stabled'", (unit.id,)
    ):
        raise ConflictError(f"unit {unit.code} is already stabled", code="unit_already_stabled")


def formation_units(store: Store, service: timetable.Service, verb: str) -> list[stock.StockUnit]:
    units = stock.formation(store, service)
    if not units:
        raise ConflictError(
            f"{service.code} on {service.service_date} has no formation to {verb}",
            code="formation_empty",
        )
    return units


def require_in_formation(
    store: Store, formed_unit: stock.StockUnit, service: timetable.Service
) -> None:
    if formed_unit.id not in {formed.id for formed in stock.formation(store, service)}:
        raise ConflictError(
            f"unit {formed_unit.code} is not in the formation of {service.code}",
            code="unit_not_in_formation",
        )


def _stable_one(
    store: Store,
    who: str,
    road: depots.DepotRoad,
    unit: stock.StockUnit,
    window: tuple[date, int, date | None, int | None, int | None],
    arrival: timetable.Service | None,
) -> str:
    starts_on, starts_min, planned_out_on, planned_out_min, planned_out = window
    if unit.status == "withdrawn":
        raise StateError(f"unit {unit.code} is withdrawn", code="unit_withdrawn")
    _check_not_stabled(store, unit)
    if arrival is not None:
        require_in_formation(store, unit, arrival)
    _check_not_in_service(
        store,
        unit,
        absolute_moment(starts_on, starts_min),
        planned_out,
        arrival.id if arrival else None,
    )
    reference = records.new_reference(store, "stabling_allocations", "STB")
    store.execute(
        "INSERT INTO stabling_allocations(reference, unit_id, road_id, starts_on, "
        "starts_min, planned_out_on, planned_out_min, arrival_service_id, "
        "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            reference,
            unit.id,
            road.id,
            starts_on.isoformat(),
            starts_min,
            planned_out_on.isoformat() if planned_out_on else None,
            planned_out_min,
            arrival.id if arrival else None,
            who,
            utc_now_iso(),
        ),
    )
    depots.audit_depot(store, who, "stable", "stabling", reference, unit.code)
    return reference


def _window(
    starts_on: str, starts_min: int, planned_out_on: str | None, planned_out_min: int | None
) -> tuple[date, int, date | None, int | None, int | None]:
    start_day = values.parse_date(starts_on, field="starts_on")
    start_min = values.require_int_range(starts_min, field="starts_min", minimum=0, maximum=1439)
    if (planned_out_on is None) != (planned_out_min is None):
        raise ConflictError(
            "a planned departure needs both its date and time", code="depot_planned_out_pair"
        )
    out_day = values.parse_date(planned_out_on, field="planned_out_on") if planned_out_on else None
    out_min = (
        values.require_int_range(planned_out_min, field="planned_out_min", minimum=0, maximum=1439)
        if planned_out_min is not None
        else None
    )
    planned_out = (
        absolute_moment(out_day, out_min) if out_day is not None and out_min is not None else None
    )
    if planned_out is not None and planned_out <= absolute_moment(start_day, start_min):
        raise ConflictError("planned departure is not after stabling starts", code="depot_window")
    return start_day, start_min, out_day, out_min, planned_out


def stable_unit(
    store: Store,
    actor: str | None,
    depot_code: str,
    road_code: str,
    unit_code: str,
    *,
    starts_on: str,
    starts_min: int,
    planned_out_on: str | None = None,
    planned_out_min: int | None = None,
    arrival_code: str | None = None,
    arrival_date: str | None = None,
) -> Stabling:
    window = _window(starts_on, starts_min, planned_out_on, planned_out_min)
    start_day, start_min = window[0], window[1]
    with store.mutation(actor) as who:
        home_depot = depots.active_depot(store, depot_code)
        road = depots.open_road(store, home_depot.code, road_code)
        arriving_unit = stock.get_unit(store, unit_code)
        arrival = _arrival_service(
            store, home_depot, arrival_code, arrival_date, absolute_moment(start_day, start_min)
        )
        _check_not_stabled(store, arriving_unit)
        depots.check_road_fits(store, road, [arriving_unit])
        reference = _stable_one(store, who, road, arriving_unit, window, arrival)
    return get_allocation(store, reference)


def stable_formation(
    store: Store,
    actor: str | None,
    depot_code: str,
    road_code: str,
    service_code: str,
    service_date: str,
    *,
    starts_min: int,
    formation_out_on: str | None = None,
    formation_out_min: int | None = None,
) -> list[Stabling]:
    """Stable every unit of one arriving service together on one road."""
    window = _window(service_date, starts_min, formation_out_on, formation_out_min)
    formation_day, formation_min = window[0], window[1]
    with store.mutation(actor) as who:
        formation_depot = depots.active_depot(store, depot_code)
        formation_road = depots.open_road(store, formation_depot.code, road_code)
        arriving_formation = _arrival_service(
            store,
            formation_depot,
            service_code,
            service_date,
            absolute_moment(formation_day, formation_min),
        )
        if arriving_formation is None:  # service pair validated above
            raise ConflictError("an arrival service is required", code="depot_service_pair")
        units = formation_units(store, arriving_formation, "stable")
        for unit in units:
            _check_not_stabled(store, unit)
        depots.check_road_fits(store, formation_road, units)
        references = [
            _stable_one(store, who, formation_road, unit, window, arriving_formation)
            for unit in units
        ]
    return [get_allocation(store, reference) for reference in references]


def list_stabling(
    store: Store,
    *,
    depot: str | None = None,
    road: str | None = None,
    unit: str | None = None,
    stabling_status: str | None = None,
) -> list[Stabling]:
    depot = values.code_or_none(depot, field="depot code")
    if depot:
        depots.get_depot(store, depot)
    road = values.code_or_none(road, field="road code")
    unit = values.code_or_none(unit, field="unit code")
    wanted = values.choice_or_none(stabling_status, STABLING_STATUSES, field="status")
    return store.query(
        _STABLING_SELECT + "WHERE (? IS NULL OR r.depot_code = ?) AND (? IS NULL OR r.code = ?) "
        "AND (? IS NULL OR u.code = ?) AND (? IS NULL OR a.status = ?) "
        "ORDER BY r.depot_code, r.code, a.starts_on, a.starts_min, u.code",
        records.nullable_params(depot, road, unit, wanted),
        _stabling_from_row,
    )

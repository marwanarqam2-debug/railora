"""Unit stabling allocations: entry, departure and formation moves.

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


def _absolute(day: date, minute: int) -> int:
    return day.toordinal() * 24 * 60 + minute


def _check_not_in_service(
    store: Store,
    unit: stock.StockUnit,
    start: int,
    end: int | None,
    arrival_service_id: int | None,
) -> None:
    rows = store.fetchall(
        "SELECT s.id AS id FROM formations f JOIN services s ON s.id = f.service_id "
        "WHERE f.unit_id = ? AND s.status <> 'cancelled'",
        (unit.id,),
    )
    for service in timetable.services_by_ids(store, [row["id"] for row in rows]):
        if service.id == arrival_service_id:
            continue
        window = stock.service_window(service)
        if window and window[1] > start and (end is None or window[0] < end):
            raise ConflictError(
                f"unit {unit.code} works {service.code} on {service.service_date}; "
                "it cannot be stabled over that service",
                code="unit_in_service",
            )


def _arrival_service(
    store: Store,
    depot: depots.Depot,
    service_code: str | None,
    service_date: str | None,
    start: int,
) -> timetable.Service | None:
    if bool(service_code) != bool(service_date):
        raise ConflictError(
            "an arrival service needs both its code and date", code="depot_service_pair"
        )
    if not service_code or not service_date:
        return None
    service = timetable.get_service(store, service_code, service_date)
    if service.status == "cancelled" or service.destination != depot.station_code:
        raise ConflictError(
            f"{service.code} on {service.service_date} does not arrive at "
            f"{depot.station_code}, the station of depot {depot.code}",
            code="depot_arrival_station",
        )
    window = stock.service_window(service)
    if window and start < window[1]:
        raise ConflictError(
            f"stabling starts before {service.code} arrives", code="depot_arrival_early"
        )
    return service


def _stable_one(
    store: Store,
    who: str,
    road: depots.DepotRoad,
    unit: stock.StockUnit,
    *,
    starts_on: date,
    starts_min: int,
    planned_out: int | None,
    planned_out_on: date | None,
    planned_out_min: int | None,
    arrival: timetable.Service | None,
) -> str:
    if unit.status == "withdrawn":
        raise StateError(f"unit {unit.code} is withdrawn", code="unit_withdrawn")
    if store.fetchone(
        "SELECT id FROM stabling_allocations WHERE unit_id = ? AND status = 'stabled'",
        (unit.id,),
    ):
        raise ConflictError(f"unit {unit.code} is already stabled", code="unit_already_stabled")
    if arrival is not None and unit.id not in {
        formed.id for formed in stock.formation(store, arrival)
    }:
        raise ConflictError(
            f"unit {unit.code} is not in the formation of {arrival.code}",
            code="unit_not_in_formation",
        )
    _check_not_in_service(
        store, unit, _absolute(starts_on, starts_min), planned_out, arrival.id if arrival else None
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
        _absolute(out_day, out_min) if out_day is not None and out_min is not None else None
    )
    if planned_out is not None and planned_out <= _absolute(start_day, start_min):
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
    service_code: str | None = None,
    service_date: str | None = None,
) -> Stabling:
    start_day, start_min, out_day, out_min, planned_out = _window(
        starts_on, starts_min, planned_out_on, planned_out_min
    )
    with store.mutation(actor) as who:
        depot = depots.active_depot(store, depot_code)
        road = depots.open_road(store, depot.code, road_code)
        unit = stock.get_unit(store, unit_code)
        arrival = _arrival_service(
            store, depot, service_code, service_date, _absolute(start_day, start_min)
        )
        depots.check_road_fits(store, road, [unit])
        reference = _stable_one(
            store,
            who,
            road,
            unit,
            starts_on=start_day,
            starts_min=start_min,
            planned_out=planned_out,
            planned_out_on=out_day,
            planned_out_min=out_min,
            arrival=arrival,
        )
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
    planned_out_on: str | None = None,
    planned_out_min: int | None = None,
) -> list[Stabling]:
    """Stable every unit of one arriving service together on one road."""
    start_day, start_min, out_day, out_min, planned_out = _window(
        service_date, starts_min, planned_out_on, planned_out_min
    )
    with store.mutation(actor) as who:
        depot = depots.active_depot(store, depot_code)
        road = depots.open_road(store, depot.code, road_code)
        arrival = _arrival_service(
            store, depot, service_code, service_date, _absolute(start_day, start_min)
        )
        if arrival is None:  # service pair validated above
            raise ConflictError("an arrival service is required", code="depot_service_pair")
        units = stock.formation(store, arrival)
        if not units:
            raise ConflictError(
                f"{arrival.code} on {arrival.service_date} has no formation to stable",
                code="formation_empty",
            )
        depots.check_road_fits(store, road, units)
        references = [
            _stable_one(
                store,
                who,
                road,
                unit,
                starts_on=start_day,
                starts_min=start_min,
                planned_out=planned_out,
                planned_out_on=out_day,
                planned_out_min=out_min,
                arrival=arrival,
            )
            for unit in units
        ]
    return [get_allocation(store, reference) for reference in references]


def _departure_service(
    store: Store,
    depot: depots.Depot,
    unit: stock.StockUnit,
    service_code: str | None,
    service_date: str | None,
    departed: int,
) -> timetable.Service | None:
    if bool(service_code) != bool(service_date):
        raise ConflictError(
            "a departure service needs both its code and date", code="depot_service_pair"
        )
    if not service_code or not service_date:
        return None
    service = timetable.get_service(store, service_code, service_date)
    if service.status == "cancelled" or service.origin != depot.station_code:
        raise ConflictError(
            f"{service.code} on {service.service_date} does not depart from "
            f"{depot.station_code}, the station of depot {depot.code}",
            code="depot_departure_station",
        )
    if unit.id not in {formed.id for formed in stock.formation(store, service)}:
        raise ConflictError(
            f"unit {unit.code} is not in the formation of {service.code}",
            code="unit_not_in_formation",
        )
    window = stock.service_window(service)
    if window and departed > window[0]:
        raise ConflictError(
            f"departure is after {service.code} leaves", code="depot_departure_late"
        )
    return service


def _depart_one(
    store: Store,
    who: str,
    allocation: Stabling,
    *,
    departed_on: date,
    departed_min: int,
    service: timetable.Service | None,
) -> None:
    store.execute(
        "UPDATE stabling_allocations SET status = 'departed', departed_on = ?, "
        "departed_min = ?, departure_service_id = ? WHERE id = ?",
        (
            departed_on.isoformat(),
            departed_min,
            service.id if service else None,
            allocation.id,
        ),
    )
    depots.audit_depot(store, who, "depart", "stabling", allocation.reference, allocation.unit_code)


def depart_unit(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    departed_on: str,
    departed_min: int,
    service_code: str | None = None,
    service_date: str | None = None,
) -> Stabling:
    day = values.parse_date(departed_on, field="departed_on")
    minute = values.require_int_range(departed_min, field="departed_min", minimum=0, maximum=1439)
    with store.mutation(actor) as who:
        allocation = get_allocation(store, reference)
        if allocation.status != "stabled":
            raise StateError(
                f"allocation {allocation.reference} has already departed",
                code="stabling_departed",
            )
        started = _absolute(date.fromisoformat(allocation.starts_on), allocation.starts_min)
        if _absolute(day, minute) < started:
            raise ConflictError("departure is before stabling starts", code="depot_window")
        depot = depots.get_depot(store, allocation.depot_code)
        unit = stock.get_unit(store, allocation.unit_code)
        service = _departure_service(
            store, depot, unit, service_code, service_date, _absolute(day, minute)
        )
        _depart_one(store, who, allocation, departed_on=day, departed_min=minute, service=service)
    return get_allocation(store, reference)


def depart_formation(
    store: Store,
    actor: str | None,
    depot_code: str,
    service_code: str,
    service_date: str,
    *,
    departed_min: int,
) -> list[Stabling]:
    """Depart every unit of one service together from its road."""
    minute = values.require_int_range(departed_min, field="departed_min", minimum=0, maximum=1439)
    with store.mutation(actor) as who:
        depot = depots.active_depot(store, depot_code)
        service = timetable.get_service(store, service_code, service_date)
        units = stock.formation(store, service)
        if not units:
            raise ConflictError(
                f"{service.code} on {service.service_date} has no formation to depart",
                code="formation_empty",
            )
        day = date.fromisoformat(service.service_date)
        allocations = []
        for unit in units:
            live = [
                row
                for row in list_stabling(store, depot_code=depot.code, unit_code=unit.code)
                if row.status == "stabled"
            ]
            if not live:
                raise ConflictError(
                    f"unit {unit.code} is not stabled at {depot.code}",
                    code="unit_not_stabled",
                )
            allocations.append(live[0])
        if len({row.road_code for row in allocations}) != 1:
            raise ConflictError(
                "the formation is split across roads; shunt it together first",
                code="formation_split",
            )
        for unit, allocation in zip(units, allocations, strict=True):
            _departure_service(
                store, depot, unit, service_code, service_date, _absolute(day, minute)
            )
            _depart_one(
                store, who, allocation, departed_on=day, departed_min=minute, service=service
            )
    return [get_allocation(store, row.reference) for row in allocations]


def list_stabling(
    store: Store,
    *,
    depot_code: str | None = None,
    road_code: str | None = None,
    unit_code: str | None = None,
    status: str | None = None,
) -> list[Stabling]:
    depot = values.code_or_none(depot_code, field="depot code")
    if depot:
        depots.get_depot(store, depot)
    road = values.code_or_none(road_code, field="road code")
    unit = values.code_or_none(unit_code, field="unit code")
    wanted = values.choice_or_none(status, STABLING_STATUSES, field="status")
    return store.query(
        _STABLING_SELECT + "WHERE (? IS NULL OR r.depot_code = ?) AND (? IS NULL OR r.code = ?) "
        "AND (? IS NULL OR u.code = ?) AND (? IS NULL OR a.status = ?) "
        "ORDER BY r.depot_code, r.code, a.starts_on, a.starts_min, u.code",
        records.nullable_params(depot, road, unit, wanted),
        _stabling_from_row,
    )

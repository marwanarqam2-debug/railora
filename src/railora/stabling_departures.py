"""Stabling departures: units and formations leaving depot roads.

Split from :mod:`railora.stabling` at the departure seam: arrival
and allocation stay there, while checking a departure service,
refusing a departure before stabling started or after its service
leaves, and moving a whole formation off one road together live
here. Allocations are still read through :mod:`railora.stabling`.
"""

from __future__ import annotations

from datetime import date

from railora import depots, stabling, stock, timetable, values
from railora.errors import ConflictError, StateError
from railora.store import Store


def _departure_service(
    store: Store,
    departure_depot: depots.Depot,
    departing_unit: stock.StockUnit,
    departure_code: str | None,
    departure_date: str | None,
    departed: int,
) -> timetable.Service | None:
    if bool(departure_code) != bool(departure_date):
        raise ConflictError(
            "a departure service needs both its code and date",
            code="depot_service_pair",
        )
    if not departure_code or not departure_date:
        return None
    departing_service = timetable.get_service(store, departure_code, departure_date)
    if (
        departing_service.status == "cancelled"
        or departing_service.origin != departure_depot.station_code
    ):
        raise ConflictError(
            f"{departing_service.code} on {departing_service.service_date} does not depart from "
            f"{departure_depot.station_code}, the station of depot {departure_depot.code}",
            code="depot_departure_station",
        )
    stabling.require_in_formation(store, departing_unit, departing_service)
    departure_window = stock.service_window(departing_service)
    if departure_window and departed > departure_window[0]:
        raise ConflictError(
            f"departure is after {departing_service.code} leaves",
            code="depot_departure_late",
        )
    return departing_service


def _depart_one(
    store: Store,
    who: str,
    allocation: stabling.Stabling,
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
    depots.audit_depot(
        store, who, "depart", "stabling", allocation.reference, allocation.unit_code
    )


def _departed_minute(departed_min: int) -> int:
    return values.require_int_range(
        departed_min, field="departed_min", minimum=0, maximum=1439
    )


def depart_unit(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    departed_on: str,
    departed_min: int,
    departure_code: str | None = None,
    departure_date: str | None = None,
) -> stabling.Stabling:
    day = values.parse_date(departed_on, field="departed_on")
    minute = _departed_minute(departed_min)
    with store.mutation(actor) as who:
        allocation = stabling.get_allocation(store, reference)
        if allocation.status != "stabled":
            raise StateError(
                f"allocation {allocation.reference} has already departed",
                code="stabling_departed",
            )
        started = stabling.absolute_moment(
            date.fromisoformat(allocation.starts_on), allocation.starts_min
        )
        if stabling.absolute_moment(day, minute) < started:
            raise ConflictError(
                "departure is before stabling starts", code="depot_window"
            )
        departure_depot = depots.get_depot(store, allocation.depot_code)
        departing_unit = stock.get_unit(store, allocation.unit_code)
        service = _departure_service(
            store,
            departure_depot,
            departing_unit,
            departure_code,
            departure_date,
            stabling.absolute_moment(day, minute),
        )
        _depart_one(
            store,
            who,
            allocation,
            departed_on=day,
            departed_min=minute,
            service=service,
        )
    return stabling.get_allocation(store, reference)


def depart_formation(
    store: Store,
    actor: str | None,
    depot_code: str,
    service_code: str,
    service_date: str,
    *,
    departed_min: int,
) -> list[stabling.Stabling]:
    """Depart every unit of one service together from its road."""
    formation_minute = _departed_minute(departed_min)
    with store.mutation(actor) as who:
        depot = depots.active_depot(store, depot_code)
        formed_service = timetable.get_service(store, service_code, service_date)
        units = stabling.formation_units(store, formed_service, "depart")
        departure_day = date.fromisoformat(formed_service.service_date)
        allocations = []
        for unit in units:
            live = [
                row
                for row in stabling.list_stabling(
                    store, depot=depot.code, unit=unit.code
                )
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
                store,
                depot,
                unit,
                service_code,
                service_date,
                stabling.absolute_moment(departure_day, formation_minute),
            )
            _depart_one(
                store,
                who,
                allocation,
                departed_on=departure_day,
                departed_min=formation_minute,
                service=formed_service,
            )
    return [stabling.get_allocation(store, row.reference) for row in allocations]

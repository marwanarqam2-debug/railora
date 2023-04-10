"""Traction energy rates and per-service consumption.

Quantities are integer milli-units throughout -- milli-kWh for
electric traction, milli-litres for diesel -- and money is integer
USD cents, so every figure here is exact. A rate per power kind
states the expected consumption per service-kilometre, the price per
unit and the carbon factor in grams per unit; consumption records
freeze the expected quantity, cost and carbon computed from the rate
in force when they were recorded, so repricing a rate never rewrites
history. Regenerative-braking credit is only accepted from electric
units fitted for it, and is netted against consumption before
pricing. Meters and readings live in :mod:`railora.energy_meters`; depot
fuel stock lives in :mod:`railora.fuel`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from railora import network, records, stock, timetable, values
from railora.errors import ConflictError
from railora.records import get_one
from railora.store import Store, utc_now_iso

ENERGY_KINDS = ("electric", "diesel")


@dataclass(frozen=True)
class EnergyRate(records.Record):
    kind: str
    expected_milli_per_km: int
    price_cents_per_unit: int
    carbon_grams_per_unit: int
    updated_by: str
    updated_at: str

    def presentation_extra(self) -> dict[str, object]:
        unit = "kWh" if self.kind == "electric" else "litre"
        return {
            "unit": unit,
            "expected_per_km": values.format_milli(self.expected_milli_per_km),
            "price_per_unit": values.format_money(self.price_cents_per_unit),
        }


@dataclass(frozen=True)
class Consumption(records.Record):
    id: int
    service_code: str
    service_date: str
    unit_code: str
    kind: str
    quantity_milli: int
    regenerated_milli: int
    distance_m: int
    expected_milli: int
    cost_cents: int
    carbon_grams: int
    recorded_by: str

    @property
    def net_milli(self) -> int:
        return self.quantity_milli - self.regenerated_milli

    @property
    def variance_percent(self) -> float:
        """Net consumption against expectation, percent, signed."""
        return round((self.net_milli - self.expected_milli) * 100 / self.expected_milli, 1)

    def presentation_extra(self) -> dict[str, object]:
        return {
            "quantity": values.format_milli(self.quantity_milli),
            "regenerated": values.format_milli(self.regenerated_milli),
            "net": values.format_milli(self.net_milli),
            "expected": values.format_milli(self.expected_milli),
            "variance_percent": self.variance_percent,
            "cost": values.format_money(self.cost_cents),
            "carbon_kg": round(self.carbon_grams / 1000, 3),
        }


_rate_from_row = records.row_factory(EnergyRate)
_consumption_from_row = records.row_factory(Consumption)

_CONSUMPTION_SELECT = (
    "SELECT c.*, s.code AS service_code, s.service_date AS service_date, "
    "u.code AS unit_code FROM energy_consumption c "
    "JOIN services s ON s.id = c.service_id JOIN stock_units u ON u.id = c.unit_id "
)


def _bounded(value: int, field: str, maximum: int) -> int:
    """Non-negative bounded quantity, the shape every energy input takes."""
    return values.require_int_range(value, field=field, minimum=0, maximum=maximum)


def list_rates(store: Store) -> list[EnergyRate]:
    return store.query("SELECT * FROM energy_rates ORDER BY kind", (), _rate_from_row)


def get_rate(store: Store, kind: str) -> EnergyRate:
    wanted = values.require_choice(kind, ENERGY_KINDS, field="kind")
    return get_one(
        store, "SELECT * FROM energy_rates WHERE kind = ?", wanted, _rate_from_row, "rate"
    )


def set_rate(
    store: Store,
    actor: str | None,
    kind: str,
    *,
    expected_milli_per_km: int,
    price_cents_per_unit: int,
    carbon_grams_per_unit: int,
) -> EnergyRate:
    wanted = values.require_choice(kind, ENERGY_KINDS, field="kind")
    expected = values.require_int_range(
        expected_milli_per_km, field="expected_milli_per_km", minimum=1, maximum=1000000
    )
    price = values.require_int_range(
        price_cents_per_unit, field="price_cents_per_unit", minimum=0, maximum=100000
    )
    carbon = values.require_int_range(
        carbon_grams_per_unit, field="carbon_grams_per_unit", minimum=0, maximum=100000
    )
    with store.mutation(actor) as who:
        store.execute(
            "UPDATE energy_rates SET expected_milli_per_km = ?, price_cents_per_unit = ?, "
            "carbon_grams_per_unit = ?, updated_by = ?, updated_at = ? WHERE kind = ?",
            (expected, price, carbon, who, utc_now_iso(), wanted),
        )
        store.audit(who, "energy.rate", "energy_rate", wanted, f"{expected}/{price}/{carbon}")
    return get_rate(store, wanted)


def service_distance_m(store: Store, service: timetable.Service) -> int:
    """Route metres over known sections between consecutive stops."""
    sections = network.sections_by_pair(store)
    total = 0
    for previous, current in zip(service.stops, service.stops[1:], strict=False):
        section = sections.get((previous.station_code, current.station_code))
        if section is not None:
            total += section.length_m
    return total


def record_consumption(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    unit_code: str,
    *,
    quantity_milli: int,
    regenerated_milli: int = 0,
) -> Consumption:
    """Record one unit's consumption on one service it actually worked.

    The unit must be in the service formation, its power decides the
    kind, and a regenerative credit needs a fitted electric unit.
    Expected quantity is the rate's per-kilometre figure over the
    route distance; cost and carbon price the net quantity.
    """
    quantity = values.require_int_range(
        quantity_milli, field="quantity_milli", minimum=1, maximum=10**9
    )
    regenerated = _bounded(regenerated_milli, "regenerated_milli", 10**9)
    if regenerated > quantity:
        raise ConflictError(
            "regenerated energy cannot exceed gross consumption", code="regen_exceeds_gross"
        )
    with store.mutation(actor) as who:
        service = timetable.get_service(store, service_code, service_date)
        unit = stock.get_unit(store, unit_code)
        if unit.power not in ENERGY_KINDS:
            raise ConflictError(
                f"unit {unit.code} is unpowered and consumes no traction energy",
                code="unit_unpowered",
            )
        if unit.id not in {formed.id for formed in stock.formation(store, service)}:
            raise ConflictError(
                f"unit {unit.code} is not in the formation of {service.code}",
                code="unit_not_formed",
            )
        if regenerated and not unit.regenerative:
            raise ConflictError(
                f"unit {unit.code} has no regenerative braking fitted",
                code="regen_not_fitted",
            )
        distance = service_distance_m(store, service)
        if distance == 0:
            raise ConflictError(
                f"service {service.code} runs over no known section; distance unknown",
                code="distance_unknown",
            )
        rate = get_rate(store, unit.power)
        expected = (rate.expected_milli_per_km * distance + 500) // 1000
        net = quantity - regenerated
        try:
            record_id = store.insert_id(
                "INSERT INTO energy_consumption(service_id, unit_id, kind, quantity_milli, "
                "regenerated_milli, distance_m, expected_milli, cost_cents, carbon_grams, "
                "recorded_by, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    service.id,
                    unit.id,
                    unit.power,
                    quantity,
                    regenerated,
                    distance,
                    expected,
                    (net * rate.price_cents_per_unit + 500) // 1000,
                    (net * rate.carbon_grams_per_unit + 500) // 1000,
                    who,
                    utc_now_iso(),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"consumption for {unit.code} on {service.code} is already recorded",
                code="consumption_exists",
            ) from exc
        store.audit(who, "energy.consumption", "service", service.ref, unit.code)
    return get_consumption(store, record_id)


def get_consumption(store: Store, record_id: int) -> Consumption:
    return get_one(
        store,
        _CONSUMPTION_SELECT + "WHERE c.id = ?",
        record_id,
        _consumption_from_row,
        "consumption record",
        "consumption_not_found",
    )


def list_consumption(
    store: Store, *, service_code: str | None = None, unit_code: str | None = None
) -> list[Consumption]:
    service = values.require_code(service_code, field="service code") if service_code else None
    unit = stock.get_unit(store, unit_code).code if unit_code else None
    return store.query(
        _CONSUMPTION_SELECT + "WHERE (? IS NULL OR s.code = ?) AND (? IS NULL OR u.code = ?) "
        "ORDER BY s.service_date, s.code, u.code",
        (service, service, unit, unit),
        _consumption_from_row,
    )

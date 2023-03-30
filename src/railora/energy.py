"""Traction energy: rates, meters, readings and service consumption.

Quantities are integer milli-units throughout -- milli-kWh for
electric traction, milli-litres for diesel -- and money is integer
USD cents, so every figure here is exact. A rate per power kind
states the expected consumption per service-kilometre, the price per
unit and the carbon factor in grams per unit; consumption records
freeze the expected quantity, cost and carbon computed from the rate
in force when they were recorded, so repricing a rate never rewrites
history. Regenerative-braking credit is only accepted from electric
units fitted for it, and is netted against consumption before
pricing. Depot fuel stock lives in :mod:`railora.fuel`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import ClassVar

from railora import network, records, stock, timetable, values
from railora.errors import ConflictError, StateError
from railora.records import get_one
from railora.store import Store, utc_now_iso

ENERGY_KINDS = ("electric", "diesel")
METER_KINDS = ("section", "unit")
METER_STATUSES = ("active", "retired")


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
class EnergyMeter(records.Record):
    code: str
    kind: str
    section_id: int | None
    unit_id: int | None
    installed_on: str
    status: str
    section: str | None = None
    unit_code: str | None = None

    presentation_drop: ClassVar[tuple[str, ...]] = ("section_id", "unit_id")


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
_meter_from_row = records.row_factory(EnergyMeter)
_consumption_from_row = records.row_factory(Consumption)

_METER_SELECT = (
    "SELECT m.*, CASE WHEN s.id IS NULL THEN NULL "
    "ELSE s.from_code || '-' || s.to_code END AS section, u.code AS unit_code "
    "FROM energy_meters m LEFT JOIN sections s ON s.id = m.section_id "
    "LEFT JOIN stock_units u ON u.id = m.unit_id "
)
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


def add_meter(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    installed_on: str,
    section_from: str | None = None,
    section_to: str | None = None,
    unit_code: str | None = None,
) -> EnergyMeter:
    meter_code = values.require_code(code, field="meter code")
    meter_kind = values.require_choice(kind, METER_KINDS, field="kind")
    installed = values.parse_date(installed_on, field="installed_on").isoformat()
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM energy_meters WHERE code = ?", (meter_code,)):
            raise ConflictError(f"meter {meter_code} already exists", code="meter_exists")
        section_id = unit_id = None
        if meter_kind == "section":
            if not section_from or not section_to or unit_code:
                raise ConflictError(
                    "a section meter needs --section-from/--section-to and no unit",
                    code="meter_target",
                )
            section = network.section_between(store, section_from, section_to)
            if section is None:
                raise ConflictError(
                    f"no section between {section_from} and {section_to}",
                    code="section_not_found",
                )
            if not section.electrified:
                raise ConflictError(
                    "a traction meter on a non-electrified section measures nothing",
                    code="section_not_electrified",
                )
            section_id = section.id
        else:
            if not unit_code or section_from or section_to:
                raise ConflictError("a unit meter needs a unit and no section", code="meter_target")
            unit = stock.get_unit(store, unit_code)
            if unit.power != "electric":
                raise ConflictError(
                    f"unit {unit.code} is {unit.power}; a kWh meter needs an electric unit",
                    code="meter_unit_not_electric",
                )
            unit_id = unit.id
        try:
            store.execute(
                "INSERT INTO energy_meters(code, kind, section_id, unit_id, installed_on, "
                "status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
                (meter_code, meter_kind, section_id, unit_id, installed, who, utc_now_iso()),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                "that section or unit already has an active meter", code="meter_duplicate"
            ) from exc
        store.audit(who, "energy.meter_add", "energy_meter", meter_code, meter_kind)
    return get_meter(store, meter_code)


def get_meter(store: Store, code: str) -> EnergyMeter:
    wanted = values.require_code(code, field="meter code")
    return get_one(
        store,
        _METER_SELECT + "WHERE m.code = ?",
        wanted,
        _meter_from_row,
        "meter",
        "meter_not_found",
    )


def list_meters(store: Store, *, status: str | None = None) -> list[EnergyMeter]:
    wanted = values.require_choice(status, METER_STATUSES, field="status") if status else None
    return store.query(
        _METER_SELECT + "WHERE (? IS NULL OR m.status = ?) ORDER BY m.code",
        (wanted, wanted),
        _meter_from_row,
    )


def retire_meter(store: Store, actor: str | None, code: str) -> EnergyMeter:
    with store.mutation(actor) as who:
        meter = get_meter(store, code)
        if meter.status != "active":
            raise StateError(f"meter {meter.code} is already retired", code="meter_retired")
        store.execute("UPDATE energy_meters SET status = 'retired' WHERE code = ?", (meter.code,))
        store.audit(who, "energy.meter_retire", "energy_meter", meter.code, meter.kind)
    return get_meter(store, code)


def record_reading(
    store: Store,
    actor: str | None,
    meter_code: str,
    *,
    read_on: str,
    cumulative_milli_kwh: int,
    regenerated_milli_kwh: int = 0,
) -> dict[str, object]:
    """Append a cumulative reading; both counters only move forward.

    A reading is checked against its neighbours on both sides, so a
    backdated entry cannot quietly break monotonicity either.
    """
    day = values.parse_date(read_on, field="read_on").isoformat()
    cumulative = _bounded(cumulative_milli_kwh, "cumulative_milli_kwh", 10**12)
    regenerated = _bounded(regenerated_milli_kwh, "regenerated_milli_kwh", 10**12)
    with store.mutation(actor) as who:
        meter = get_meter(store, meter_code)
        if meter.status != "active":
            raise StateError(f"meter {meter.code} is retired", code="meter_retired")
        if day < meter.installed_on:
            raise ConflictError(
                f"reading predates meter installation {meter.installed_on}",
                code="reading_before_install",
            )
        neighbours = store.fetchall(
            "SELECT read_on, cumulative_milli_kwh, regenerated_milli_kwh FROM energy_readings "
            "WHERE meter_code = ? AND read_on <> ? ORDER BY read_on",
            (meter.code, day),
        )
        for row in neighbours:
            before = row["read_on"] < day
            for field, value in (
                ("cumulative_milli_kwh", cumulative),
                ("regenerated_milli_kwh", regenerated),
            ):
                if (before and row[field] > value) or (not before and row[field] < value):
                    raise ConflictError(
                        f"{field} would move backwards against the {row['read_on']} reading",
                        code="reading_not_monotonic",
                    )
        try:
            store.execute(
                "INSERT INTO energy_readings(meter_code, read_on, cumulative_milli_kwh, "
                "regenerated_milli_kwh, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (meter.code, day, cumulative, regenerated, who, utc_now_iso()),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"meter {meter.code} already has a reading on {day}", code="reading_exists"
            ) from exc
        store.audit(who, "energy.reading", "energy_meter", meter.code, day)
    return reading_entry(store, meter.code, day)


def reading_entry(store: Store, meter_code: str, read_on: str) -> dict[str, object]:
    row = store.fetchone(
        "SELECT meter_code, read_on, cumulative_milli_kwh, regenerated_milli_kwh, created_by "
        "FROM energy_readings WHERE meter_code = ? AND read_on = ?",
        (meter_code, read_on),
    )
    entry = dict(records.require_row(row, "reading"))
    entry["cumulative_kwh"] = values.format_milli(int(entry["cumulative_milli_kwh"]))
    entry["regenerated_kwh"] = values.format_milli(int(entry["regenerated_milli_kwh"]))
    return entry


def list_readings(store: Store, meter_code: str) -> list[dict[str, object]]:
    meter = get_meter(store, meter_code)
    rows = store.fetchall(
        "SELECT read_on FROM energy_readings WHERE meter_code = ? ORDER BY read_on",
        (meter.code,),
    )
    return [reading_entry(store, meter.code, str(row["read_on"])) for row in rows]


def meter_usage(store: Store, meter_code: str, from_date: str, to_date: str) -> dict[str, object]:
    """Net kWh between the readings bracketing a range, priced at the rate.

    Usage is the counter delta between the last reading on or before
    ``from_date`` and the last on or before ``to_date``; without both
    brackets the honest answer is an error, not an interpolation.
    """
    start, end = values.parse_date_range(from_date, to_date, max_days=3660)
    meter = get_meter(store, meter_code)
    brackets = []
    for bound in (start, end):
        row = store.fetchone(
            "SELECT read_on, cumulative_milli_kwh, regenerated_milli_kwh FROM energy_readings "
            "WHERE meter_code = ? AND read_on <= ? ORDER BY read_on DESC LIMIT 1",
            (meter.code, bound.isoformat()),
        )
        if row is None:
            raise ConflictError(
                f"meter {meter.code} has no reading on or before {bound.isoformat()}",
                code="reading_missing",
            )
        brackets.append(row)
    gross = int(brackets[1]["cumulative_milli_kwh"]) - int(brackets[0]["cumulative_milli_kwh"])
    regen = int(brackets[1]["regenerated_milli_kwh"]) - int(brackets[0]["regenerated_milli_kwh"])
    rate = get_rate(store, "electric")
    net = gross - regen
    return values.range_entry(
        start,
        end,
        meter=meter.code,
        from_reading=brackets[0]["read_on"],
        to_reading=brackets[1]["read_on"],
        gross_kwh=values.format_milli(gross),
        regenerated_kwh=values.format_milli(regen),
        net_milli_kwh=net,
        net_kwh=values.format_milli(net),
        cost_cents=(net * rate.price_cents_per_unit + 500) // 1000,
        carbon_grams=(net * rate.carbon_grams_per_unit + 500) // 1000,
    )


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

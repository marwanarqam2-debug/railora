"""Energy dispatch: rates, meters, consumption and depot fuel.

Split from :mod:`railora.cli_commands_operations` at the energy seam
so each dispatch file stays readable whole. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

import argparse

from railora import energy, energy_meters, energy_reports, fuel
from railora.cli_handlers import Handler, listed
from railora.values import parse_milli


def _milli(args: argparse.Namespace, attr: str, field: str) -> int:
    """One decimal quantity option as integer milli-units."""
    return parse_milli(getattr(args, attr), field=field)


ENERGY_COMMANDS: dict[str, Handler] = {
    "rate-list": listed(lambda _a, s: energy.list_rates(s)),
    "rate-set": lambda a, s: energy.set_rate(
        s,
        a.actor,
        a.kind,
        expected_milli_per_km=_milli(a, "expected_per_km", "expected-per-km"),
        price_cents_per_unit=int(a.price_cents),
        carbon_grams_per_unit=int(a.carbon_grams),
    ).to_dict(),
    "meter-add": lambda a, s: energy_meters.add_meter(
        s,
        a.actor,
        a.code,
        kind=a.kind,
        installed_on=a.installed,
        section_from=a.section_from,
        section_to=a.section_to,
        unit_code=a.unit,
    ).to_dict(),
    "meter-list": listed(lambda a, s: energy_meters.list_meters(s, status=a.status)),
    "meter-retire": lambda a, s: energy_meters.retire_meter(s, a.actor, a.code).to_dict(),
    "reading-add": lambda a, s: energy_meters.record_reading(
        s,
        a.actor,
        a.code,
        read_on=a.on_date,
        cumulative_milli_kwh=_milli(a, "kwh", "kwh"),
        regenerated_milli_kwh=_milli(a, "regenerated_kwh", "regenerated-kwh"),
    ),
    "reading-list": lambda a, s: energy_meters.list_readings(s, a.code),
    "meter-usage": lambda a, s: energy_meters.meter_usage(s, a.code, a.from_date, a.to_date),
    "consumption-record": lambda a, s: energy.record_consumption(
        s,
        a.actor,
        a.service,
        a.date,
        a.unit,
        quantity_milli=_milli(a, "quantity", "quantity"),
        regenerated_milli=_milli(a, "regenerated", "regenerated"),
    ).to_dict(),
    "consumption-list": listed(
        lambda a, s: energy.list_consumption(s, service_code=a.service, unit_code=a.unit)
    ),
    "report": lambda a, s: energy_reports.energy_report(s, a.from_date, a.to_date),
    "depot-add": lambda a, s: fuel.add_depot(
        s,
        a.actor,
        a.code,
        station_code=a.station,
        name=a.name,
        capacity_milli_litres=_milli(a, "capacity_litres", "capacity-litres"),
        reorder_milli_litres=_milli(a, "reorder_litres", "reorder-litres"),
    ).to_dict(),
    "depot-list": listed(lambda a, s: fuel.list_depots(s, status=a.status)),
    "depot-close": lambda a, s: fuel.close_depot(s, a.actor, a.code).to_dict(),
    "fuel-deliver": lambda a, s: fuel.deliver_fuel(
        s,
        a.actor,
        a.code,
        quantity_milli_litres=_milli(a, "litres", "litres"),
        unit_price_cents_per_litre=int(a.price_cents),
        moved_on=a.on_date,
    ).to_dict(),
    "fuel-issue": lambda a, s: fuel.issue_fuel(
        s,
        a.actor,
        a.code,
        a.unit,
        quantity_milli_litres=_milli(a, "litres", "litres"),
        moved_on=a.on_date,
    ).to_dict(),
    "fuel-stock": lambda _a, s: fuel.stock_report(s),
    "fuel-movements": listed(lambda a, s: fuel.list_movements(s, depot_code=a.depot, kind=a.kind)),
}

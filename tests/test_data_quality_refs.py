"""Orphan reference families: role-spelled and register references.

The first coherence round covered ``station_code`` and
``service_code``. References spelled by role (a ticket's origin,
a section's ends) and references into other registers (a unit, a
depot, a programme) dangle just as incoherently, so these suites
corrupt one of each shape and expect the family to count it.
"""

from __future__ import annotations

import unittest

from railora import data_quality, fuel
from railora_fixtures import ServiceTestCase


def findings_for(report: dict[str, object], check: str) -> list[dict[str, object]]:
    findings = report["findings"]
    assert isinstance(findings, list)
    return [finding for finding in findings if finding["check"] == check]


class OrphanRouteStationTests(ServiceTestCase):
    def test_section_end_naming_no_station_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE sections SET to_code = 'ZZZ' WHERE from_code = 'ALP'")
        dangling_section = data_quality.report(self.store)
        orphans = findings_for(dangling_section, "orphan_route_station")
        self.assertEqual(len(orphans), 1)
        self.assertEqual(orphans[0]["table"], "sections")
        self.assertEqual(orphans[0]["column"], "to_code")
        self.assertEqual(orphans[0]["severity"], "error")
        self.assertTrue(dangling_section["partial"])

    def test_null_route_reference_is_not_an_orphan(self) -> None:
        # A network-wide allocation agreement stores null origin
        # and destination; absence is a stated scope, not a
        # dangling reference, and must stay unflagged.
        checks = data_quality.orphan_route_station_checks(
            self.store, data_quality._schema(self.store)
        )
        self.assertEqual(checks, [])

    def test_every_station_column_is_declared(self) -> None:
        declared = set(data_quality.STATION_REFERENCE_COLUMNS)
        self.assertTrue(
            {"origin_code", "destination_code", "from_code", "to_code", "home_station"} <= declared
        )
        self.assertTrue(
            all(target == "stations" for target in data_quality.STATION_REFERENCE_COLUMNS.values())
        )


class OrphanRegisterTests(ServiceTestCase):
    def test_unit_reference_naming_no_unit_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute(
            "INSERT INTO protection_fitments "
            "(unit_code, system, level, fitted_on, fitted_by, updated_at) "
            "VALUES ('ZZ9', 'aws', 1, '2026-12-01', 'sam', '2026-12-01T08:00:00+00:00')"
        )
        dangling_unit = data_quality.report(self.store)
        orphans = findings_for(dangling_unit, "orphan_register_code")
        self.assertEqual(len(orphans), 1)
        self.assertEqual(orphans[0]["table"], "protection_fitments")
        self.assertEqual(orphans[0]["column"], "unit_code")
        self.assertTrue(dangling_unit["partial"])

    def test_declared_targets_all_carry_a_code(self) -> None:
        # The mapping is only honest while every target register
        # really is keyed by code; a renamed register must fail
        # here rather than silently stop being checked.
        for column, target in data_quality.REGISTER_REFERENCE_COLUMNS.items():
            schema = data_quality._schema(self.store)
            self.assertIn(target, schema, column)
            self.assertIn("code", schema[target], column)

    def test_crew_roles_share_the_crew_register(self) -> None:
        for column in ("crew_code", "driver_code", "shunter_code", "inspector_code"):
            self.assertEqual(
                data_quality.REGISTER_REFERENCE_COLUMNS[column], "crew_members", column
            )

    def test_fuel_ledger_depot_is_a_fuel_depot_not_a_train_depot(self) -> None:
        # depot_code means the train-depot register everywhere
        # except the fuel ledger; a delivery into a fuel depot
        # with no train depot of that code is coherent.
        fuel.add_depot(
            self.store,
            "sam",
            "DEP1",
            station_code="ALP",
            name="Alpine fuel point",
            capacity_milli_litres=10_000_000,
            reorder_milli_litres=1_000_000,
        )
        fuel.deliver_fuel(
            self.store,
            "sam",
            "DEP1",
            quantity_milli_litres=5_000_000,
            unit_price_cents_per_litre=110,
            moved_on="2026-12-24",
        )
        ledger = data_quality.report(self.store)
        self.assertEqual(findings_for(ledger, "orphan_register_code"), [])
        self.assertEqual(
            data_quality.REGISTER_REFERENCE_OVERRIDES[("fuel_movements", "depot_code")],
            "fuel_depots",
        )


if __name__ == "__main__":
    unittest.main()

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
from railora_fixtures import RailoraTestCase, ServiceTestCase


def findings_for(report: dict[str, object], check: str) -> list[dict[str, object]]:
    findings = report["findings"]
    assert isinstance(findings, list)
    return [finding for finding in findings if finding["check"] == check]


def assert_families_wired(case: RailoraTestCase, families: object, first: str) -> None:
    """A family tuple reaches the catalogue, in order, once each."""
    names = [name for name, _severity, _runner in families]  # type: ignore[union-attr]
    case.assertEqual(names[0], first)
    case.assertEqual(len(names), len(set(names)))
    catalogue_names = data_quality.check_names()
    for name in names:
        case.assertIn(name, catalogue_names)


def assert_spans_ordered(
    case: RailoraTestCase, tables: tuple[dict[str, tuple[int, int]], ...]
) -> None:
    """Every declared span states an ordered floor and ceiling."""
    for table in tables:
        for column, (floor, ceiling) in table.items():
            with case.subTest(column=column):
                case.assertLessEqual(0, floor)
                case.assertLess(floor, ceiling)


def assert_ceilings_positive(
    case: RailoraTestCase, tables: tuple[dict[str, int], ...]
) -> None:
    """Every declared ceiling states a positive bound."""
    for table in tables:
        for column, ceiling in table.items():
            with case.subTest(column=column):
                case.assertGreater(ceiling, 0)


def assert_single_ceilings_positive(
    case: RailoraTestCase, ceilings: tuple[int, ...]
) -> None:
    """Every single declared ceiling states a positive bound."""
    for ceiling in ceilings:
        with case.subTest(ceiling=ceiling):
            case.assertGreater(ceiling, 0)


def assert_span_tuples_ordered(
    case: RailoraTestCase,
    spans: tuple[tuple[int, int], ...],
    *,
    nonnegative: bool = False,
) -> None:
    """Every declared span tuple states an ordered floor and ceiling."""
    for floor, ceiling in spans:
        with case.subTest(span=(floor, ceiling)):
            if nonnegative:
                case.assertLessEqual(0, floor)
            case.assertLess(floor, ceiling)


def assert_only_error_family(
    case: RailoraTestCase, families: object, error_family: str
) -> None:
    """One named family is the tuple's only error; the rest warn."""
    severities = {name: severity for name, severity, _runner in families}  # type: ignore[union-attr]
    case.assertEqual(severities[error_family], "error")
    case.assertEqual(
        {severity for name, severity in severities.items() if name != error_family},
        {"warning"},
    )


class ScratchCase(RailoraTestCase):
    """One scratch register judged family by family.

    The coherence suites each write the corrupt shape a
    damaged restore would hold, then check the family that
    claims the column and the neighbours it must leave
    alone; stating that scaffolding once here keeps each
    suite a declaration of shapes rather than a restated
    harness.
    """

    def judge(self, ddl_text: str, rows_text: str, family: str):  # type: ignore[no-untyped-def]
        for statement in (ddl_text, rows_text):
            self.store.execute(statement)
        report = data_quality.report(self.store)
        return report, findings_for(report, family)

    def expect(
        self,
        ddl: str,
        rows: str,
        family: str,
        counts: dict[str, int],
        severity: str,
        *,
        partial: bool,
    ) -> None:
        """The family counts exactly these columns, at this severity."""
        report, found = self.judge(ddl, rows, family)
        self.assertEqual({str(f["column"]): int(f["issues"]) for f in found}, counts)  # type: ignore[arg-type]
        self.assertEqual({str(f["severity"]) for f in found}, {severity})
        self.assertEqual(report["partial"], partial)

    def expect_scenarios(self, scenarios: tuple[tuple[object, ...], ...]) -> None:
        """Family scenarios stated as a table, judged one by one.

        Each row is a scratch register, its corrupt rows, the
        family claiming the shape, its counts, severity and
        partial verdict. A fresh register per row keeps the
        verdict the row's own, the same reason the CLI
        dispatch scenarios reset between rows.
        """
        for ddl, rows, family, counts, severity, partial in scenarios:
            with self.subTest(family=family, ddl=ddl):
                self.tearDown()
                self.setUp()
                self.expect(ddl, rows, family, counts, severity, partial=partial)  # type: ignore[arg-type]

    def expect_groups(
        self,
        groups: tuple[tuple[str, tuple[tuple[str, str, dict[str, int]], ...]], ...],
        severity: str,
        *,
        partial: bool,
    ) -> None:
        """Family groups stated as tables, judged one by one.

        Each group names its family once, beside its
        scenarios, so a leaf suite states the severity
        once per table rather than per scenario.
        """
        self.expect_scenarios(
            tuple(
                (ddl, rows, family, counts, severity, partial)
                for family, scenarios in groups
                for ddl, rows, counts in scenarios
            )
        )

    def expect_clean(self, scenarios: tuple[tuple[str, str, str], ...]) -> None:
        """Stated shapes the family must leave entirely alone."""
        for ddl, rows, family in scenarios:
            with self.subTest(family=family, ddl=ddl):
                self.tearDown()
                self.setUp()
                self.clean(ddl, rows, family)

    def expect_neighbours(
        self, scenarios: tuple[tuple[str, str, str, str], ...]
    ) -> None:
        """Shapes left to the neighbour family claiming them."""
        for ddl, rows, family, neighbour in scenarios:
            with self.subTest(family=family, neighbour=neighbour):
                self.tearDown()
                self.setUp()
                self.left_to(ddl, rows, family, neighbour)

    def left_to(self, ddl: str, rows: str, family: str, neighbour: str) -> None:
        """The family leaves the shape to the neighbour claiming it."""
        report, found = self.judge(ddl, rows, family)
        self.assertEqual(found, [], family)
        self.assertEqual(len(findings_for(report, neighbour)), 1, neighbour)

    def clean(self, ddl: str, rows: str, family: str) -> None:
        """The family leaves this register entirely alone."""
        _report, found = self.judge(ddl, rows, family)
        self.assertEqual(found, [], family)


class OrphanRouteStationTests(ServiceTestCase):
    def test_section_end_naming_no_station_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE sections SET to_code = 'ZZZ' WHERE from_code = 'ALP'"
        )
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
            {"origin_code", "destination_code", "from_code", "to_code", "home_station"}
            <= declared
        )
        self.assertTrue(
            all(
                target == "stations"
                for target in data_quality.STATION_REFERENCE_COLUMNS.values()
            )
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

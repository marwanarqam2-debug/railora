"""Contract quantities and dimensions: validator and schema agree.

The stored-data families judge negative rates and out-of-span
dimensions after the fact; the contract must refuse them on the
way in, and the published schema must state the same bounds so
an outside consumer refuses what the importer refuses.
"""

from __future__ import annotations

import unittest

from railora import interchange
from railora.contract_validation import field_constraints, semantic_problem


class QuantitySemanticsTests(unittest.TestCase):
    def test_negative_quantities_and_rates_are_refused(self) -> None:
        for field in (
            "trains_per_day",
            "added_paths_per_hour",
            "extra_minutes_per_leg",
            "capacity_kw",
            "quantity_milli",
            "life_km",
            "planned_units",
        ):
            with self.subTest(field=field):
                problem = semantic_problem(field, -1)
                self.assertIsNotNone(problem)
                assert problem is not None
                self.assertIn("non-negative quantity", problem)
                self.assertEqual(field_constraints(field), {"minimum": 0})

    def test_zero_and_positive_quantities_pass(self) -> None:
        self.assertIsNone(semantic_problem("trains_per_day", 0))
        self.assertIsNone(semantic_problem("capacity_kw", 11000))
        self.assertIsNone(semantic_problem("quantity_milli", None))


class DimensionSemanticsTests(unittest.TestCase):
    def test_dimensions_state_their_declared_bounds(self) -> None:
        self.assertEqual(field_constraints("platforms"), {"minimum": 1, "maximum": 40})
        self.assertEqual(field_constraints("zone"), {"minimum": 1, "maximum": 99})
        self.assertEqual(field_constraints("tracks"), {"minimum": 1, "maximum": 4})

    def test_out_of_span_dimensions_are_refused(self) -> None:
        for field, value in (("platforms", 0), ("platforms", 41), ("zone", 100), ("tracks", 9)):
            with self.subTest(field=field, value=value):
                self.assertIsNotNone(semantic_problem(field, value))

    def test_boundary_dimensions_pass(self) -> None:
        for field, value in (("platforms", 1), ("platforms", 40), ("zone", 99), ("tracks", 4)):
            with self.subTest(field=field, value=value):
                self.assertIsNone(semantic_problem(field, value))

    def test_export_schema_bounds_station_dimensions(self) -> None:
        properties = interchange.import_schema()["properties"]
        assert isinstance(properties, dict)
        stations = properties["stations"]["items"]["properties"]  # type: ignore[index]
        self.assertEqual(stations["platforms"]["maximum"], 40)  # type: ignore[index]
        self.assertEqual(stations["zone"]["minimum"], 1)  # type: ignore[index]
        sections = properties["sections"]["items"]["properties"]  # type: ignore[index]
        self.assertEqual(sections["tracks"]["maximum"], 4)  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()

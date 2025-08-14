"""Negative quantities: rates and ratings below zero.

The measure family spells counts, weights and speeds; quantities
spelled as rates (trains per day), scaled amounts (milli-litres)
and power ratings (kilowatts) sat outside it. A negative one is
a magnitude with the wrong sign, counted as a warning, while
``quantity_kg`` stays judged once, by the measure family whose
suffix already covers it.
"""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase
from test_data_quality_shapes import findings_for


class NegativeQuantityTests(ServiceTestCase):
    def scratch_rates(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_rates (trains_per_day INTEGER, "
            "quantity_milli_litres INTEGER, capacity_kw INTEGER, "
            "life_km INTEGER, quantity_kg INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_rates VALUES (-2, -500, -11000, -1, -3)")

    def test_negative_rates_and_ratings_are_counted(self) -> None:
        self.scratch_rates()
        found = [
            f for f in findings_for(self, "negative_quantity") if f["table"] == "scratch_rates"
        ]
        self.assertEqual(
            {f["column"] for f in found},
            {"trains_per_day", "capacity_kw", "life_km"},
        )

    def test_kg_and_litre_quantities_are_judged_once_by_measures(self) -> None:
        self.scratch_rates()
        quantities = findings_for(self, "negative_quantity")
        self.assertNotIn("quantity_kg", {f["column"] for f in quantities})
        measures = [
            f for f in findings_for(self, "negative_measure") if f["table"] == "scratch_rates"
        ]
        self.assertEqual({f["column"] for f in measures}, {"quantity_kg", "quantity_milli_litres"})

    def test_zero_and_positive_quantities_are_honest(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_ok (trains_per_day INTEGER, planned_units INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_ok VALUES (0, 12)")
        found = [f for f in findings_for(self, "negative_quantity") if f["table"] == "scratch_ok"]
        self.assertEqual(found, [])

    def test_seeded_quantities_are_non_negative(self) -> None:
        self.assertEqual(findings_for(self, "negative_quantity"), [])


if __name__ == "__main__":
    unittest.main()

"""Contract value semantics beyond cents, minutes, dates and codes.

Shares, measures, years and timestamps each carry a shape the
field name already declares. These cases pin what is refused
and -- just as deliberately -- what stays legitimate: a
benefit-cost ratio over 10000bp, a first-class percent over
100, a signed pricing adjustment, an overnight minute count.
"""

from __future__ import annotations

import unittest

from railora.contract_validation import semantic_problem

REFUSED = (
    ("share_bp", -1, "non-negative basis points"),
    ("discount_bp", -250, "non-negative basis points"),
    ("score_percent", -5, "non-negative percent"),
    ("weight_kg", -10, "non-negative measure"),
    ("volume_litres", -1, "non-negative measure"),
    ("advance_min_days", -2, "non-negative measure"),
    ("row_count", -1, "non-negative measure"),
    ("safety_points", -3, "non-negative measure"),
    ("max_speed_kmh", -40, "non-negative measure"),
    ("length_m", -12000, "non-negative length"),
    ("span_m", -1, "non-negative length"),
    ("starts_year", 1200, "calendar year"),
    ("target_year", 2301, "calendar year"),
    ("year", 0, "calendar year"),
    ("created_at", "yesterday-ish", "ISO timestamp"),
    ("generated_at", "2026-13-01T08:00:00+00:00", "ISO timestamp"),
)

ACCEPTED = (
    ("benefit_cost_bp", 17500),  # benefit can exceed cost
    ("utilisation_bp", 11200),  # a path can be over capacity
    ("adjustment_bp", -2000),  # a discount adjustment is signed
    ("adjustment_bp", 15000),  # and a surcharge can pass the fare
    ("first_class_percent", 150),
    ("delay_min", -7),  # early is a fact
    ("starts_min", 1500),  # overnight minutes are legitimate
    ("temp_at_least_tenths", -50),  # a cold threshold is signed
    ("span_years", 3),  # a duration, not a calendar year
    ("maintenance_cents_per_year", 500000),  # a rate, not a year
    ("failure_cents_per_year", 0),
    ("built_year", 1897),  # heritage stock predates the network
    ("created_at", "2026-12-24T08:00:00+00:00"),
    ("created_at", ""),  # absence stated blank is not a stamp
    ("weight_kg", 0),
    ("length_m", 0),
)


class ContractValueTests(unittest.TestCase):
    def test_impossible_values_are_refused_by_name(self) -> None:
        for field, value, fragment in REFUSED:
            with self.subTest(field=field, value=value):
                problem = semantic_problem(field, value)
                self.assertIsNotNone(problem)
                self.assertIn(fragment, str(problem))

    def test_legitimate_extremes_are_accepted(self) -> None:
        for field, value in ACCEPTED:
            with self.subTest(field=field, value=value):
                self.assertIsNone(semantic_problem(field, value))

    def test_wrong_types_stay_with_the_type_check(self) -> None:
        self.assertIsNone(semantic_problem("share_bp", "7000"))
        self.assertIsNone(semantic_problem("created_at", 20221224))
        self.assertIsNone(semantic_problem("starts_year", "2027"))
        self.assertIsNone(semantic_problem("weight_kg", None))


if __name__ == "__main__":
    unittest.main()

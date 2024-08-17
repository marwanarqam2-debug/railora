"""Data-contract rows are judged on values, not only JSON types."""

from __future__ import annotations

import unittest

from railora.contract_validation import (
    row_problems,
    semantic_problem,
    specs_from_field_types,
)

SPECS = specs_from_field_types(
    {
        "rows": {
            "code": "text!",
            "amount_cents": "int!",
            "starts_min": "int",
            "delay_min": "int",
            "service_date": "text!",
            "opened_on": "text",
        }
    }
)


def problems(row: dict[str, object]) -> list[str]:
    return [str(item["problem"]) for item in row_problems(SPECS, "rows", 1, row)]


class SemanticProblemTests(unittest.TestCase):
    def test_valid_row_passes(self) -> None:
        row = {
            "code": "ALP",
            "amount_cents": 0,
            "starts_min": 1500,  # overnight minutes are legitimate
            "delay_min": -5,  # early is a fact
            "service_date": "2026-12-24",
            "opened_on": None,
        }
        self.assertEqual(problems(row), [])

    def test_negative_cents_and_minutes_are_refused(self) -> None:
        row = {
            "code": "ALP",
            "amount_cents": -1,
            "starts_min": -1,
            "service_date": "2026-12-24",
        }
        found = problems(row)
        self.assertTrue(any("non-negative cents" in item for item in found))
        self.assertTrue(any("non-negative minutes" in item for item in found))

    def test_impossible_and_malformed_dates_are_refused(self) -> None:
        for bad in ("2026-02-30", "24/12/2026", "not-a-date"):
            row = {"code": "ALP", "amount_cents": 1, "service_date": bad}
            self.assertTrue(any("ISO date" in item for item in problems(row)), bad)

    def test_blank_or_spaced_codes_are_refused(self) -> None:
        for bad in ("", "  ", "AL P"):
            self.assertIsNotNone(semantic_problem("station_code", bad))

    def test_wrong_types_are_left_to_the_type_check(self) -> None:
        self.assertIsNone(semantic_problem("amount_cents", "12"))
        self.assertIsNone(semantic_problem("service_date", 20221224))


if __name__ == "__main__":
    unittest.main()

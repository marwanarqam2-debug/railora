"""Report-envelope decorators: envelope, validation, loud renames."""

from __future__ import annotations

import unittest
from datetime import date

from railora import values
from railora.errors import ValidationError
from railora.report_decorators import dated_report, range_report


class DecoratorTests(unittest.TestCase):
    def test_values_reexports_the_same_decorators(self) -> None:
        self.assertIs(values.range_report, range_report)
        self.assertIs(values.dated_report, dated_report)

    def test_range_report_adds_envelope_and_validates(self) -> None:
        @range_report
        def report(store: object, start: date, end: date) -> values.Report:
            return {"days": (end - start).days}

        self.assertEqual(
            report(None, "2026-01-01", "2026-01-10"),
            {"from": "2026-01-01", "to": "2026-01-10", "days": 9},
        )
        with self.assertRaises(ValidationError):
            report(None, "2026-01-10", "2026-01-01")

    def test_dated_report_adds_envelope_under_key(self) -> None:
        @dated_report(key="on")
        def report(store: object, day: date) -> values.Report:
            return {"day": day.isoformat()}

        self.assertEqual(
            report(None, "2026-01-05"), {"on": "2026-01-05", "day": "2026-01-05"}
        )

    def test_renamed_bound_parameters_fail_at_decoration(self) -> None:
        def renamed(store: object, begins: str, finishes: str) -> values.Report:
            return {}

        with self.assertRaises(TypeError):
            range_report(renamed)


if __name__ == "__main__":
    unittest.main()

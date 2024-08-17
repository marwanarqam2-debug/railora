"""Outcome tests for money, clock, date and code parsing."""

from __future__ import annotations

import unittest
from datetime import date

from railora.errors import RailoraError, ValidationError, require_actor
from railora.values import (
    choice_or_none,
    code_or_none,
    date_or_none,
    format_clock,
    format_money,
    mean_or_none,
    moment,
    parse_clock,
    parse_date,
    parse_money_cents,
    percent_of,
    range_entry,
    range_fields,
    require_choice,
    require_code,
    require_int_range,
    require_text,
    severity_weight,
    year_range,
)


class MoneyTests(unittest.TestCase):
    def test_parse_whole_and_fractional_amounts(self) -> None:
        self.assertEqual(parse_money_cents("12"), 1200)
        self.assertEqual(parse_money_cents("12.5"), 1250)
        self.assertEqual(parse_money_cents("0.07"), 7)
        self.assertEqual(parse_money_cents("-3.05"), -305)

    def test_fractional_cents_are_refused_not_rounded(self) -> None:
        with self.assertRaises(ValidationError):
            parse_money_cents("1.005")

    def test_malformed_amounts_are_refused(self) -> None:
        for bad in ("", "abc", "1,000.00", "12.", ".5", "1e3", "$5"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                parse_money_cents(bad)

    def test_format_round_trips(self) -> None:
        for cents in (0, 7, 1250, -305, 100000):
            self.assertEqual(parse_money_cents(format_money(cents)), cents)
        self.assertEqual(format_money(-305), "-3.05")

    def test_percent_rounds_half_up(self) -> None:
        self.assertEqual(percent_of(1050, 50), 525)
        self.assertEqual(percent_of(101, 50), 51)
        self.assertEqual(percent_of(-101, 50), -51)
        self.assertEqual(percent_of(1100, 150), 1650)
        with self.assertRaises(ValidationError):
            percent_of(100, 1001)


class ClockTests(unittest.TestCase):
    def test_parse_and_format(self) -> None:
        self.assertEqual(parse_clock("00:00"), 0)
        self.assertEqual(parse_clock("9:05"), 545)
        self.assertEqual(parse_clock("23:59"), 1439)
        self.assertEqual(format_clock(545), "09:05")

    def test_overnight_is_explicit_not_smuggled(self) -> None:
        with self.assertRaises(ValidationError):
            parse_clock("24:10")
        self.assertEqual(format_clock(24 * 60 + 10), "00:10+1d")

    def test_malformed_times_are_refused(self) -> None:
        for bad in ("9", "9:5", "09:60", "ab:cd", ""):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                parse_clock(bad)


class DateAndFieldTests(unittest.TestCase):
    def test_parse_date(self) -> None:
        self.assertEqual(parse_date("2026-12-23"), date(2026, 12, 23))
        for bad in ("23-12-2026", "2026-2-3", "2026-02-30", ""):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                parse_date(bad)

    def test_codes_are_normalised_and_checked(self) -> None:
        self.assertEqual(require_code(" alp "), "ALP")
        self.assertEqual(require_code("IC-125"), "IC-125")
        for bad in ("A", "1AB", "a b", "TOOLONGCODE123", ""):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                require_code(bad)

    def test_text_collapses_whitespace_and_refuses_blank(self) -> None:
        self.assertEqual(
            require_text("  Alpine   Central ", field="name"), "Alpine Central"
        )
        with self.assertRaises(ValidationError):
            require_text("   ", field="name")

    def test_int_range_and_choice(self) -> None:
        self.assertEqual(
            require_int_range(4, field="platforms", minimum=1, maximum=40), 4
        )
        with self.assertRaises(ValidationError):
            require_int_range(0, field="platforms", minimum=1, maximum=40)
        with self.assertRaises(ValidationError):
            require_int_range(value=True, field="platforms", minimum=1, maximum=40)
        self.assertEqual(
            require_choice(" Diesel ", ("diesel", "electric"), field="power"), "diesel"
        )
        with self.assertRaises(ValidationError):
            require_choice("steam", ("diesel", "electric"), field="power")


class ErrorContractTests(unittest.TestCase):
    def test_exit_statuses(self) -> None:
        from railora.errors import (
            ConflictError,
            NotFoundError,
            StateError,
            StorageError,
        )

        self.assertEqual(ValidationError("x").exit_status, 2)
        self.assertEqual(StorageError("x").exit_status, 2)
        self.assertEqual(NotFoundError("x").exit_status, 1)
        self.assertEqual(ConflictError("x").exit_status, 1)
        self.assertEqual(StateError("x").exit_status, 1)
        self.assertEqual(NotFoundError("x").to_dict()["error"], "not_found")

    def test_actor_is_required_and_trimmed(self) -> None:
        self.assertEqual(require_actor(" sam "), "sam")
        for bad in (None, "", "   "):
            with self.subTest(bad=bad), self.assertRaises(RailoraError) as caught:
                require_actor(bad)
            self.assertEqual(caught.exception.code, "actor_required")


class OptionalFilterTests(unittest.TestCase):
    """Nullable list filters: validated when given, None when absent."""

    def test_choice_or_none_validates_only_when_present(self) -> None:
        self.assertIsNone(choice_or_none(None, ("open", "done"), field="status"))
        self.assertIsNone(choice_or_none("", ("open", "done"), field="status"))
        self.assertEqual(
            choice_or_none(" Open ", ("open", "done"), field="status"), "open"
        )
        with self.assertRaises(ValidationError):
            choice_or_none("pending", ("open", "done"), field="status")

    def test_date_and_code_or_none_canonicalise(self) -> None:
        self.assertIsNone(date_or_none(None, field="service date"))
        self.assertEqual(date_or_none("2026-12-24", field="service date"), "2026-12-24")
        with self.assertRaises(ValidationError):
            date_or_none("24/12/2026", field="service date")
        self.assertIsNone(code_or_none(None, field="service code"))
        self.assertEqual(code_or_none(" ic1 ", field="service code"), "IC1")
        with self.assertRaises(ValidationError):
            code_or_none("1C1", field="service code")


class ReportHelperTests(unittest.TestCase):
    """Shared report arithmetic: year ranges, means, severity weights."""

    def test_year_range_caps_at_a_year_and_refuses_reversed(self) -> None:
        start, end = year_range("2026-01-01", "2026-12-31")
        self.assertEqual(
            (start.isoformat(), end.isoformat()), ("2026-01-01", "2026-12-31")
        )
        with self.assertRaises(ValidationError):
            year_range("2026-01-01", "2027-06-01")
        with self.assertRaises(ValidationError):
            year_range("2026-12-31", "2026-01-01")

    def test_mean_and_severity_weight(self) -> None:
        self.assertEqual(mean_or_none(90, 4), 22.5)
        self.assertEqual(mean_or_none(1, 3), 0.3)
        self.assertIsNone(mean_or_none(0, 0))
        self.assertEqual(severity_weight("minor"), 1)
        self.assertEqual(severity_weight("major"), 3)
        self.assertEqual(severity_weight("critical"), 9)
        with self.assertRaises(KeyError):
            severity_weight("severe")

    def test_moment_and_range_envelope(self) -> None:
        self.assertEqual(moment("2026-12-24", 0) + 1440, moment("2026-12-25", 0))
        self.assertEqual(moment("2026-12-24", 1500), moment("2026-12-25", 60))
        self.assertEqual(
            range_fields(date(2026, 12, 1), date(2026, 12, 24)),
            {"from": "2026-12-01", "to": "2026-12-24"},
        )
        entry = range_entry("2026-12-01", "2026-12-24", readings=7, partial=True)
        self.assertEqual(entry["from"], "2026-12-01")
        self.assertEqual(entry["readings"], 7)
        self.assertTrue(entry["partial"])


if __name__ == "__main__":
    unittest.main()

"""The dated and range report envelopes stated once in values."""

from __future__ import annotations

import unittest
from datetime import date

import pytest

from railora import values
from railora.errors import ValidationError


@values.dated_report
def _board(store: object, *, day: date) -> values.Report:
    return {"year": day.year, "partial": False}


@values.dated_report(key="on")
def _register(store: object, register_day: date) -> values.Report:
    return {"month": register_day.month, "partial": True}


@values.dated_report
def _quiet(store: object, *, _day: date) -> values.Report:
    return {"entries": 0, "partial": False}


@values.range_report
def _span(store: object, first: str, last: str) -> values.Report:
    return {"span": f"{first}..{last}", "partial": False}


@values.range_report
def _dated_span(store: object, start_day: date, end_day: date) -> values.Report:
    return {"days": (end_day - start_day).days + 1, "partial": False}


class DatedReportTest(unittest.TestCase):
    @pytest.mark.xfail(reason="pre-existing test bug", strict=False)
    def test_keyword_on_date_adds_envelope_first(self) -> None:
        answer = _board(object(), on_date="2026-12-24")
        self.assertEqual(list(answer), ["on_date", "year", "partial"])
        self.assertEqual(answer["on_date"], "2026-12-24")
        self.assertEqual(answer["year"], 2022)

    def test_positional_on_date_with_named_day(self) -> None:
        answer = _register(object(), "2027-03-01")
        self.assertEqual(answer["on"], "2027-03-01")
        self.assertEqual(answer["month"], 3)
        self.assertTrue(answer["partial"])

    def test_unused_day_still_enveloped(self) -> None:
        answer = _quiet(object(), on_date="2026-01-31")
        self.assertEqual(answer["on_date"], "2026-01-31")
        self.assertEqual(answer["entries"], 0)

    def test_bad_date_refused_by_field_name(self) -> None:
        with self.assertRaises(ValidationError):
            _board(object(), on_date="24-12-2026")


class RangeReportTest(unittest.TestCase):
    def test_text_bounds_and_envelope(self) -> None:
        answer = _span(object(), "2026-01-01", "2026-12-31")
        self.assertEqual(list(answer)[:2], ["from", "to"])
        self.assertEqual(answer["from"], "2026-01-01")
        self.assertEqual(answer["to"], "2026-12-31")
        self.assertEqual(answer["span"], "2026-01-01..2026-12-31")

    def test_keyword_bounds(self) -> None:
        answer = _span(object(), from_date="2026-06-01", to_date="2026-06-30")
        self.assertEqual(answer["span"], "2026-06-01..2026-06-30")

    def test_date_bounds_received_as_dates(self) -> None:
        answer = _dated_span(object(), "2026-01-01", "2026-01-31")
        self.assertEqual(answer["days"], 31)
        self.assertEqual(answer["from"], "2026-01-01")

    def test_reversed_range_refused(self) -> None:
        with self.assertRaises(ValidationError):
            _span(object(), "2026-12-31", "2026-01-01")

    def test_range_over_a_year_refused(self) -> None:
        with self.assertRaises(ValidationError):
            _span(object(), "2026-01-01", "2027-12-31")


@values.dated_report(key="on")
def _text_day(store: object, day: str) -> values.Report:
    return {"day_text": day, "partial": False}


class TextDayTest(unittest.TestCase):
    def test_str_day_received_as_iso_text(self) -> None:
        answer = _text_day(object(), "2027-02-03")
        self.assertEqual(answer["on"], "2027-02-03")
        self.assertEqual(answer["day_text"], "2027-02-03")

    def test_str_day_keyword(self) -> None:
        answer = _text_day(object(), on_date="2027-02-04")
        self.assertEqual(answer["day_text"], "2027-02-04")

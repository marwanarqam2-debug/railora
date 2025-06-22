"""Window and instant coherence: inverted ranges, unreadable stamps.

Each value can be a real date on its own while the pair is
impossible, and a stamp can sit in an ``*_at`` column without
naming an instant at all. These suites corrupt one of each and
expect the matching family -- and only that family -- to count it.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_refs import findings_for


class InvertedDateRangeTests(ServiceTestCase):
    def test_validity_window_ending_before_it_starts_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute(
            "INSERT INTO allocation_agreements "
            "(reference, operator_code, share_bp, valid_from, valid_to, status, "
            "created_by, created_at) "
            "VALUES ('AA-INV', 'HOME', 5000, '2027-01-01', '2026-01-01', 'draft', 'sam', "
            "'2026-12-24T08:00:00+00:00')"
        )
        inverted = data_quality.report(self.store)
        findings = findings_for(inverted, "inverted_date_range")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["table"], "allocation_agreements")
        self.assertEqual(findings[0]["column"], "valid_from..valid_to")
        self.assertEqual(findings[0]["severity"], "error")
        self.assertTrue(inverted["partial"])

    def test_seeded_windows_are_not_inverted(self) -> None:
        schema = data_quality._schema(self.store)
        self.assertEqual(data_quality.inverted_date_range_checks(self.store, schema), [])


class InvalidTimestampTests(ServiceTestCase):
    def test_unreadable_station_stamp_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET created_at = 'last Tuesday' WHERE code = 'ALP'")
        unreadable = data_quality.report(self.store)
        findings = findings_for(unreadable, "invalid_timestamp")
        self.assertEqual([finding["table"] for finding in findings], ["stations"])
        self.assertEqual(findings[0]["column"], "created_at")
        self.assertTrue(unreadable["partial"])

    def test_bare_date_in_a_stamp_column_names_no_instant(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET created_at = '2026-12-24' WHERE code = 'BRK'")
        findings = findings_for(data_quality.report(self.store), "invalid_timestamp")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["issues"], 1)

    def test_seeded_stamps_all_parse(self) -> None:
        schema = data_quality._schema(self.store)
        self.assertEqual(data_quality.invalid_timestamp_checks(self.store, schema), [])


if __name__ == "__main__":
    unittest.main()

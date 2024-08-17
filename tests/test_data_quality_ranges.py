"""Window and instant coherence: inverted ranges, unreadable stamps.

Each value can be a real date on its own while the pair is
impossible, and a stamp can sit in an ``*_at`` column without
naming an instant at all. These suites corrupt one of each and
expect the matching family -- and only that family -- to count it.
"""

from __future__ import annotations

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
        self.assertEqual(findings[0]["table"], "allocation_agreements")
        self.assertEqual(findings[0]["column"], "valid_from..valid_to")
        self.assertEqual(findings[0]["severity"], "error")
        self.assertTrue(inverted["partial"])

    def test_seeded_windows_are_not_inverted(self) -> None:
        self.assertEqual(
            data_quality.inverted_date_range_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


class InvalidTimestampTests(ServiceTestCase):
    def test_unreadable_station_stamp_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE stations SET created_at = 'last Tuesday' WHERE code = 'ALP'"
        )
        unreadable = data_quality.report(self.store)
        findings = findings_for(unreadable, "invalid_timestamp")
        self.assertEqual([finding["table"] for finding in findings], ["stations"])
        self.assertEqual(findings[0]["column"], "created_at")
        self.assertTrue(unreadable["partial"])

    def test_bare_date_in_a_stamp_column_names_no_instant(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE stations SET created_at = '2026-12-24' WHERE code = 'BRK'"
        )
        findings = findings_for(data_quality.report(self.store), "invalid_timestamp")
        self.assertEqual(findings[0]["issues"], 1)

    def test_seeded_stamps_all_parse(self) -> None:
        self.assertEqual(
            data_quality.invalid_timestamp_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


class InvertedSpanTests(ServiceTestCase):
    """Stop, metre and year spans must not run backwards."""

    def test_backwards_spans_are_errors_where_they_sit(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_spans (from_seq INTEGER, to_seq INTEGER, "
            "from_year INTEGER, to_year INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_spans VALUES (9, 4, 2030, 2028)")
        self.store.execute("INSERT INTO scratch_spans VALUES (4, 4, 2028, 2030)")
        self.store.execute("INSERT INTO scratch_spans VALUES (NULL, 7, NULL, NULL)")
        report = data_quality.report(self.store, check="inverted_span")
        found = [f for f in report["findings"] if f["table"] == "scratch_spans"]  # type: ignore[union-attr]
        self.assertEqual(
            {f["column"]: f["issues"] for f in found},
            {"from_seq..to_seq": 1, "from_year..to_year": 1},
        )
        self.assertTrue(report["partial"])

    def test_clock_minute_pairs_are_not_span_judged(self) -> None:
        # A night window may run past midnight in next-day minutes;
        # its order belongs to the owning register, not this family.
        self.store.execute(
            "CREATE TABLE scratch_night (start_min INTEGER, end_min INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_night VALUES (1380, 1500)")
        report = data_quality.report(self.store, check="inverted_span")
        self.assertTrue(
            all(f["table"] != "scratch_night" for f in report["findings"])  # type: ignore[union-attr]
        )

    def test_seeded_spans_run_forwards(self) -> None:
        self.assertEqual(
            data_quality.report(self.store, check="inverted_span")["findings"], []
        )

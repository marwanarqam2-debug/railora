"""Value-shape coherence: stored dates, minutes and basis points.

References can all resolve while the values themselves are
impossible: a February 30th, a negative headway, a 140% share.
These suites write each shape past the domain guards and expect
the matching family -- and only that family -- to count it.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_refs import findings_for


class InvalidDateTests(ServiceTestCase):
    def test_impossible_service_date_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE services SET service_date = '2026-02-30' WHERE code = 'IC1'"
        )
        impossible_date = data_quality.report(self.store)
        invalid = findings_for(impossible_date, "invalid_date")
        self.assertEqual(len(invalid), 1)
        self.assertEqual(invalid[0]["table"], "services")
        self.assertEqual(invalid[0]["column"], "service_date")
        self.assertEqual(invalid[0]["severity"], "error")
        self.assertTrue(impossible_date["partial"])

    def test_timestamp_in_a_date_column_is_invalid(self) -> None:
        self.corrupt()
        self.store.execute(
            "UPDATE services SET service_date = '2026-12-24T09:00:00' WHERE code = 'IC1'"
        )
        invalid = findings_for(data_quality.report(self.store), "invalid_date")
        self.assertEqual([finding["table"] for finding in invalid], ["services"])

    def test_seeded_dates_are_all_real(self) -> None:
        self.assertEqual(
            data_quality.invalid_date_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


class NegativeMinutesTests(ServiceTestCase):
    def test_negative_stop_minute_is_a_warning(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stops SET departure_min = -5 WHERE seq = 1")
        negative_minute = data_quality.report(self.store)
        warnings = findings_for(negative_minute, "negative_minutes")
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["table"], "stops")
        self.assertEqual(warnings[0]["severity"], "warning")
        self.assertEqual(negative_minute["errors"], 0)
        self.assertFalse(negative_minute["partial"])

    def test_delay_min_is_signed_and_unflagged(self) -> None:
        self.assertIn("delay_min", data_quality.SIGNED_MINUTE_COLUMNS)
        self.assertEqual(
            data_quality.negative_minutes_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


class BasisPointTests(ServiceTestCase):
    def test_share_over_the_whole_is_a_warning(self) -> None:
        self.corrupt()
        self.store.execute(
            "INSERT INTO allocation_agreements "
            "(reference, operator_code, share_bp, valid_from, valid_to, status, "
            "created_by, created_at) "
            "VALUES ('AA-BAD', 'HOME', 14000, '2026-01-01', '2027-12-31', 'draft', 'sam', "
            "'2026-12-24T08:00:00+00:00')"
        )
        warnings = findings_for(
            data_quality.report(self.store), "basis_points_out_of_range"
        )
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["column"], "share_bp")
        self.assertEqual(warnings[0]["severity"], "warning")

    def test_adjustment_bp_is_signed_and_unflagged(self) -> None:
        self.assertIn("adjustment_bp", data_quality.SIGNED_BP_COLUMNS)
        self.assertEqual(
            data_quality.basis_point_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


class MalformedEmailTests(ServiceTestCase):
    def test_undeliverable_addresses_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_members (email TEXT)")
        for address in (
            "sam.example.test",
            "sam@localhost",
            "sam @example.test",
            "@x.test",
        ):
            self.store.execute("INSERT INTO scratch_members VALUES (?)", (address,))
        self.store.execute(
            "INSERT INTO scratch_members VALUES ('sam@example.test'), (NULL), ('  ')"
        )
        email_report = data_quality.report(self.store)
        found = [
            f
            for f in findings_for(email_report, "malformed_email")
            if f["table"] == "scratch_members"
        ]
        self.assertEqual([f["issues"] for f in found], [4])
        self.assertFalse(email_report["partial"])


if __name__ == "__main__":
    unittest.main()

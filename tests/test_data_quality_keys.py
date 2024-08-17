"""Duplicate keys and inverted instants: identity and time order.

A duplicate natural key needs a register whose unique index a
restore dropped, simulated here with a scratch register the
schema scan picks up exactly as it would a real one. An inverted
instant pair is written over a genuinely reported incident.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_shapes import findings_for


class DuplicateKeyTests(ServiceTestCase):
    def scratch_register(self) -> None:
        self.store.execute("CREATE TABLE scratch_keys (code TEXT, reference TEXT)")
        rows = [("A1", "R-1"), ("A1", "R-2"), ("B2", "R-2"), ("C3", "R-3"), ("", "")]
        for code, reference in rows:
            self.store.execute(
                "INSERT INTO scratch_keys (code, reference) VALUES (?, ?)",
                (code, reference),
            )

    def test_both_twins_are_counted_per_column(self) -> None:
        self.scratch_register()
        found = findings_for(self, "duplicate_key")
        by_column = {
            f["column"]: f["issues"] for f in found if f["table"] == "scratch_keys"
        }
        # Two rows share code A1 and two share reference R-2;
        # the blank pair belongs to the blank families instead.
        self.assertEqual(by_column, {"code": 2, "reference": 2})
        self.assertTrue(data_quality.report(self.store)["partial"])

    def test_seeded_registers_hold_no_duplicate_keys(self) -> None:
        self.assertEqual(findings_for(self, "duplicate_key"), [])


class InvertedTimestampTests(ServiceTestCase):
    def test_resolution_before_report_is_an_error(self) -> None:
        incident = self.report("signal", "major", 12, "points failure at the junction")
        self.corrupt()
        self.store.execute(
            "UPDATE incidents SET reported_at = '2026-12-24T10:00:00+00:00', "
            "resolved_at = '2026-12-24T09:00:00+00:00' WHERE id = ?",
            (incident.id,),
        )
        found = findings_for(self, "inverted_timestamp_range")
        self.assertTrue(
            any(
                f["table"] == "incidents" and f["column"] == "reported_at..resolved_at"
                for f in found
            )
        )

    def test_unset_resolution_is_not_inversion(self) -> None:
        self.report("signal", "major", 12, "signal failure")
        self.assertEqual(findings_for(self, "inverted_timestamp_range"), [])

    def test_equal_instants_are_not_inverted(self) -> None:
        incident = self.report("signal", "minor", 3, "signal check")
        self.corrupt()
        stamp = "2026-12-24T10:00:00+00:00"
        self.store.execute(
            "UPDATE incidents SET reported_at = ?, resolved_at = ? WHERE id = ?",
            (stamp, stamp, incident.id),
        )
        self.assertEqual(findings_for(self, "inverted_timestamp_range"), [])


class NonPositiveIdTests(ServiceTestCase):
    """An id of zero names a row that never existed."""

    def test_zero_and_negative_ids_are_errors(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_links (id INTEGER, entity_id INTEGER, parent_id INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_links VALUES (0, -3, NULL)")
        self.store.execute("INSERT INTO scratch_links VALUES (7, 7, 1)")
        found = [
            f
            for f in findings_for(self, "non_positive_id")
            if f["table"] == "scratch_links"
        ]
        self.assertEqual({f["column"] for f in found}, {"id", "entity_id"})
        self.assertEqual({f["severity"] for f in found}, {"error"})
        self.assertTrue(
            data_quality.report(self.store, check="non_positive_id")["partial"]
        )

    def test_null_reference_is_an_honest_absence(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_unlinked (id INTEGER, owner_id INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_unlinked VALUES (1, NULL)")
        found = findings_for(self, "non_positive_id")
        self.assertTrue(all(f["table"] != "scratch_unlinked" for f in found))

    def test_seeded_ids_are_all_positive(self) -> None:
        self.assertEqual(findings_for(self, "non_positive_id"), [])


if __name__ == "__main__":
    unittest.main()

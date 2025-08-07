"""Bounds families: metres, sequences and scaled tenths.

The signed neighbours are the point of half these tests: a
frost threshold in negative temperature tenths is a real
instruction, and the family must walk past it while still
catching a punctuality share larger than the whole service.
"""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase
from test_data_quality_shapes import findings_for


class MetreBoundTests(ServiceTestCase):
    def test_negative_section_length_is_a_negative_measure(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE sections SET length_m = -1 WHERE from_code = 'ALP'")
        found = findings_for(self, "negative_measure")
        self.assertTrue(any(f["table"] == "sections" and f["column"] == "length_m" for f in found))


class SequenceBoundTests(ServiceTestCase):
    def test_zero_sequence_cannot_be_ordered(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stops SET seq = 0 WHERE id = (SELECT MIN(id) FROM stops)")
        found = findings_for(self, "non_positive_sequence")
        self.assertTrue(any(f["column"] == "seq" for f in found))

    def test_seeded_sequences_start_at_one(self) -> None:
        self.assertEqual(findings_for(self, "non_positive_sequence"), [])


class TenthsBoundTests(ServiceTestCase):
    def scratch_tenths(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_tenths (ppm_tenths INTEGER, "
            "mean_delay_tenths INTEGER, temp_at_least_tenths INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_tenths VALUES (1001, -5, -40)")

    def test_over_whole_and_negative_tenths_are_counted(self) -> None:
        self.scratch_tenths()
        columns = {
            f["column"]
            for f in findings_for(self, "tenths_out_of_range")
            if f["table"] == "scratch_tenths"
        }
        self.assertEqual(columns, {"ppm_tenths", "mean_delay_tenths"})

    def test_frost_threshold_tenths_are_signed_and_unflagged(self) -> None:
        self.store.execute(
            "CREATE TABLE frost_tenths (temp_at_least_tenths INTEGER, ppm_tenths INTEGER)"
        )
        self.store.execute("INSERT INTO frost_tenths VALUES (-40, 950)")
        frost = findings_for(self, "tenths_out_of_range")
        self.assertEqual([f for f in frost if f["table"] == "frost_tenths"], [])

    def test_seeded_tenths_are_within_bounds(self) -> None:
        self.assertEqual(findings_for(self, "tenths_out_of_range"), [])


if __name__ == "__main__":
    unittest.main()

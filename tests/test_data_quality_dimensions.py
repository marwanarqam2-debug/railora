"""Dimension bounds: platforms, zones and tracks out of span.

The seeded network sits inside every declared bound -- ALP has
four platforms in zone 1, its sections carry one or two tracks.
Corrupting each dimension raw, past both ends of its span, must
be counted where it sits, and the boundary values themselves
must stay honest.
"""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase
from test_data_quality_shapes import findings_for


class DimensionBoundTests(ServiceTestCase):
    def test_zero_platforms_and_three_digit_zone_are_counted(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET platforms = 0 WHERE code = 'ALP'")
        self.store.execute("UPDATE stations SET zone = 100 WHERE code = 'CRD'")
        found = [
            f for f in findings_for(self, "dimension_out_of_range") if f["table"] == "stations"
        ]
        self.assertEqual({f["column"] for f in found}, {"platforms", "zone"})

    def test_nine_tracks_is_out_of_span(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE sections SET tracks = 9 WHERE from_code = 'ALP'")
        found = [
            f for f in findings_for(self, "dimension_out_of_range") if f["table"] == "sections"
        ]
        self.assertEqual([f["column"] for f in found], ["tracks"])
        self.assertEqual(found[0]["issues"], 1)

    def test_boundary_dimensions_are_honest(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_dims (platforms INTEGER, zone INTEGER, tracks INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_dims VALUES (1, 1, 1)")
        self.store.execute("INSERT INTO scratch_dims VALUES (40, 99, 4)")
        found = [
            f for f in findings_for(self, "dimension_out_of_range") if f["table"] == "scratch_dims"
        ]
        self.assertEqual(found, [])

    def test_seeded_dimensions_are_in_span(self) -> None:
        self.assertEqual(findings_for(self, "dimension_out_of_range"), [])


if __name__ == "__main__":
    unittest.main()

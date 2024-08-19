"""Structural overlap predicates: declared columns, bound values."""

from __future__ import annotations

import unittest

from railora_fixtures import RailoraTestCase

from railora import records
from railora.errors import ValidationError


class OverlapClashTests(RailoraTestCase):
    def clash(self, gate: str) -> object:
        return records.overlap_clash(
            self.store,
            "gateline_counts",
            ("reference",),
            (
                ("station_code", "ALP"),
                ("gate_code", gate),
                ("counted_on", "2026-12-24"),
            ),
            600,
            660,
        )

    def test_injection_shaped_value_is_a_bound_value_not_sql(self) -> None:
        # The old free-form where fragment was blacklist-guarded; a
        # hostile value now simply matches no row.
        self.assertIsNone(self.clash("G1' OR '1'='1"))
        self.assertIsNone(self.clash("G1; DROP TABLE gateline_counts"))

    def test_unknown_columns_are_refused_by_the_schema_allowlist(self) -> None:
        with self.assertRaises(ValidationError):
            records.overlap_clash(
                self.store,
                "gateline_counts",
                ("reference; DROP TABLE gateline_counts",),
                (("gate_code", "G1"),),
                600,
                660,
            )
        with self.assertRaises(ValidationError):
            records.overlap_clash(
                self.store,
                "gateline_counts",
                ("reference",),
                (("gate_code OR 1=1", "G1"),),
                600,
                660,
            )


if __name__ == "__main__":
    unittest.main()

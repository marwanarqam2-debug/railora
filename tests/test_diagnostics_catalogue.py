"""Coherence catalogue counts in the bundle, and gauge coverage.

A clean verdict only transfers between builds that asked the
same questions; the bundle states how many families judged it,
and the metrics exposition states every family at zero so an
alert on a new family cannot go silent by absence.
"""

from __future__ import annotations

import unittest

from railora import data_quality, diagnostics, observability
from railora_fixtures import ServiceTestCase


class DiagnosticsCatalogueTests(ServiceTestCase):
    def test_bundle_states_family_counts(self) -> None:
        bundle = diagnostics.report(self.store)
        summary = bundle["coherence_catalogue"]
        assert isinstance(summary, dict)
        catalogue = data_quality.catalogue()
        self.assertEqual(summary["families"], catalogue["count"])
        self.assertEqual(
            int(summary["error_families"]) + int(summary["warning_families"]),
            int(summary["families"]),
        )
        quality = bundle["data_quality"]
        assert isinstance(quality, dict)
        self.assertEqual(quality["checks_run"], summary["families"])

    def test_shape_families_publish_zero_gauges(self) -> None:
        text = observability.metrics_text(self.store)
        for family in (
            "padded_identifier",
            "blank_actor",
            "duplicate_key",
            "inverted_timestamp_range",
            "non_positive_sequence",
            "tenths_out_of_range",
        ):
            self.assertIn(f'railora_data_quality_by_check{{check="{family}"}} 0', text)

    def test_gauge_moves_with_a_shape_finding(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET created_by = ' ' WHERE code = 'ALP'")
        text = observability.metrics_text(self.store)
        self.assertIn('railora_data_quality_by_check{check="blank_actor"} 1', text)


if __name__ == "__main__":
    unittest.main()

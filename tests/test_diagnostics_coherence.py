"""Coherence summary: one family's corruption or every family's.

A clean seeded bundle states every family clean with no worst
family. Padding one service status concentrates the findings in
a single family; blanking an actor beside it spreads them over
two, and the summary must say so without row contents.
"""

from __future__ import annotations

import unittest

from railora import diagnostics
from railora_fixtures import ServiceTestCase


class CoherenceSummaryTests(ServiceTestCase):
    def summary(self) -> dict[str, object]:
        bundle = diagnostics.report(self.store)
        summary = bundle["coherence_summary"]
        assert isinstance(summary, dict)
        return summary

    def test_clean_bundle_states_every_family_clean(self) -> None:
        summary = self.summary()
        self.assertEqual(summary["families_with_findings"], 0)
        self.assertEqual(summary["clean_families"], summary["families"])
        self.assertIsNone(summary["worst_family"])
        self.assertEqual(summary["worst_family_issues"], 0)
        catalogue = diagnostics.report(self.store)["coherence_catalogue"]
        assert isinstance(catalogue, dict)
        self.assertEqual(summary["families"], catalogue["families"])

    def test_one_corruption_concentrates_in_one_family(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        summary = self.summary()
        self.assertEqual(summary["families_with_findings"], 1)
        self.assertEqual(summary["worst_family"], "padded_status")
        self.assertEqual(summary["worst_family_issues"], 1)

    def test_second_corruption_spreads_the_findings(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        self.store.execute("UPDATE stations SET created_by = ' ' WHERE code = 'ALP'")
        summary = self.summary()
        self.assertEqual(summary["families_with_findings"], 2)
        self.assertEqual(
            int(summary["clean_families"]),
            int(summary["families"]) - 2,  # type: ignore[arg-type]
        )


if __name__ == "__main__":
    unittest.main()

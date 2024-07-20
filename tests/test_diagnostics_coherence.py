"""Coherence summary: one family's corruption or every family's.

A clean seeded bundle states every family clean with no worst
family. Padding one service status concentrates the findings in
a single family; blanking an actor beside it spreads them over
two, and the summary must say so without row contents.
"""

from __future__ import annotations

from railora import diagnostics
from railora_fixtures import ServiceTestCase


class CoherenceSummaryTests(ServiceTestCase):
    def summary(self) -> dict[str, object]:
        bundle = diagnostics.report(self.store)
        summary = bundle["coherence_summary"]
        assert isinstance(summary, dict) and summary
        return summary

    def test_clean_bundle_states_every_family_clean(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["families_with_findings"], 0)
        self.assertEqual(clean["clean_families"], clean["families"])
        self.assertIsNone(clean["worst_family"])
        self.assertEqual(clean["worst_family_issues"], 0)
        catalogue = diagnostics.report(self.store)["coherence_catalogue"]
        assert isinstance(catalogue, dict)
        self.assertEqual(clean["families"], catalogue["families"])

    def test_one_corruption_concentrates_in_one_family(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        concentrated = self.summary()
        self.assertEqual(concentrated["families_with_findings"], 1)
        self.assertEqual(concentrated["worst_family"], "padded_status")
        self.assertEqual(concentrated["worst_family_issues"], 1)

    def test_second_corruption_spreads_the_findings(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = 'published ' WHERE code = 'IC1'")
        self.store.execute("UPDATE stations SET created_by = ' ' WHERE code = 'ALP'")
        spread = self.summary()
        self.assertEqual(spread["families_with_findings"], 2)
        self.assertEqual(
            int(spread["clean_families"]),
            int(spread["families"]) - 2,  # type: ignore[arg-type]
        )

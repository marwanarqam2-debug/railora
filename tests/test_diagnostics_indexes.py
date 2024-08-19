"""Index estate in the diagnostics storage section.

The bundle counted schema objects without saying what kind of
indexes the build maintains. These suites pin the estate's shape:
explicit migration indexes told apart from UNIQUE autoindexes,
and the most-indexed tables named so concentration is visible.
"""

from __future__ import annotations

from railora_fixtures import DAY, ServiceTestCase

from railora import diagnostics, diagnostics_storage


class IndexSummaryTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.estate = diagnostics_storage.index_summary(self.store)

    def test_estate_counts_add_up(self) -> None:
        estate = self.estate
        self.assertGreater(int(estate["indexes"]), 0)  # type: ignore[arg-type]
        self.assertEqual(
            estate["indexes"],
            int(estate["explicit_indexes"]) + int(estate["autoindexes"]),  # type: ignore[arg-type]
        )
        self.assertLessEqual(
            int(estate["unique_indexes"]),  # type: ignore[arg-type]
            int(estate["explicit_indexes"]),  # type: ignore[arg-type]
        )
        self.assertGreater(int(estate["indexed_tables"]), 0)  # type: ignore[arg-type]

    def test_most_indexed_tables_are_ranked(self) -> None:
        estate = self.estate
        ranked = estate["most_indexed"]
        assert isinstance(ranked, list)
        self.assertTrue(ranked)
        counts = [int(entry["indexes"]) for entry in ranked]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertLessEqual(len(ranked), 5)

    def test_bundle_storage_carries_the_estate(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        storage = bundle["storage"]
        assert isinstance(storage, dict) and "indexes" in storage
        estate = storage["indexes"]
        assert isinstance(estate, dict)
        objects = storage["schema_objects"]
        assert isinstance(objects, dict)
        self.assertLessEqual(int(estate["indexes"]), int(objects["index"]))

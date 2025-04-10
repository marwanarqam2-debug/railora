"""Storage section of the diagnostics bundle: pages, objects, shape."""

from __future__ import annotations

import unittest

from railora import diagnostics, diagnostics_storage
from railora_fixtures import DAY, ServiceTestCase


class DiagnosticsStorageTests(ServiceTestCase):
    def test_page_summary_math_holds(self) -> None:
        pages = diagnostics_storage.page_summary(self.store)
        self.assertGreater(int(pages["page_size"]), 0)  # type: ignore[arg-type]
        self.assertGreater(int(pages["page_count"]), 0)  # type: ignore[arg-type]
        self.assertEqual(
            pages["database_bytes"],
            int(pages["page_size"]) * int(pages["page_count"]),  # type: ignore[arg-type]
        )
        self.assertEqual(
            pages["free_bytes"],
            int(pages["page_size"]) * int(pages["freelist_pages"]),  # type: ignore[arg-type]
        )
        self.assertGreaterEqual(float(pages["free_percent"]), 0.0)  # type: ignore[arg-type]
        self.assertLessEqual(float(pages["free_percent"]), 100.0)  # type: ignore[arg-type]

    def test_schema_objects_count_registers_and_indexes(self) -> None:
        objects = diagnostics_storage.schema_objects(self.store)
        self.assertGreater(objects["table"], 200)
        self.assertGreater(objects["index"], 0)
        self.assertNotIn("sqlite_sequence", objects)

    def test_largest_tables_rank_and_share(self) -> None:
        ranked = diagnostics_storage.largest_tables({"b": 30, "a": 30, "c": 40})
        self.assertEqual([entry["table"] for entry in ranked], ["c", "a", "b"])
        self.assertEqual(ranked[0]["share_percent"], 40.0)
        self.assertEqual(diagnostics_storage.largest_tables({}), [])
        self.assertEqual(
            diagnostics_storage.largest_tables({"x": 0})[0]["share_percent"], 0.0
        )

    def test_empty_tables_are_named_in_order(self) -> None:
        self.assertEqual(
            diagnostics_storage.empty_tables({"z": 0, "a": 0, "m": 3}), ["a", "z"]
        )

    def test_bundle_carries_storage_and_data_quality(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        storage = bundle["storage"]
        assert isinstance(storage, dict)
        self.assertEqual(storage["empty_table_count"], len(storage["empty_tables"]))
        self.assertTrue(storage["largest_tables"])
        self.assertIn("journal_mode", storage)
        quality = bundle["data_quality"]
        assert isinstance(quality, dict)
        self.assertEqual(quality["errors"], 0)
        self.assertFalse(bundle["partial"])

    def test_bundle_is_partial_when_registers_are_incoherent(self) -> None:
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute("PRAGMA ignore_check_constraints = ON")
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        bundle = diagnostics.report(self.store, on_date=DAY)
        self.assertTrue(bundle["partial"])


if __name__ == "__main__":
    unittest.main()

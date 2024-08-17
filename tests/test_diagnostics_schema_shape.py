"""Schema shape in the diagnostics storage section.

Two bundles from different build generations differ in schema
shape before they differ in row counts. These suites pin the
shape summary: column totals, how many registers carry each
addressing marker, and the widest tables named in order.
"""

from __future__ import annotations

from railora import diagnostics, diagnostics_storage
from railora_fixtures import DAY, ServiceTestCase


class SchemaShapeTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.shape = diagnostics_storage.schema_shape(self.store)

    def test_shape_counts_the_live_schema(self) -> None:
        shape = self.shape
        self.assertEqual(shape["tables"], len(self.store.table_names()))
        self.assertGreater(int(shape["columns"]), 2000)  # type: ignore[arg-type]
        for marker in (
            "tables_with_code",
            "tables_with_reference",
            "tables_with_status",
        ):
            count = int(shape[marker])  # type: ignore[arg-type]
            self.assertGreater(count, 0, marker)
            self.assertLessEqual(count, int(shape["tables"]), marker)  # type: ignore[arg-type]

    def test_widest_tables_are_ranked_and_bounded(self) -> None:
        shape = self.shape
        widest = shape["widest_tables"]
        assert isinstance(widest, list)
        self.assertEqual(len(widest), 5)
        widths = [int(entry["columns"]) for entry in widest]
        self.assertEqual(widths, sorted(widths, reverse=True))
        self.assertTrue(
            all(entry["table"] in self.store.table_names() for entry in widest)
        )

    def test_bundle_storage_carries_the_shape(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        storage = bundle["storage"]
        assert isinstance(storage, dict) and "schema_shape" in storage
        shape = storage["schema_shape"]
        assert isinstance(shape, dict)
        self.assertEqual(shape["tables"], bundle["table_count"])
        quality = bundle["data_quality"]
        assert isinstance(quality, dict)
        self.assertEqual(shape["columns"], quality["columns_scanned"])

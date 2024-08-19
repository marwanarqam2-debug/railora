"""The foreign-key estate: wiring stated beside the row counts."""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase

from railora import diagnostics, diagnostics_storage


class ForeignKeyEstateTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.estate = diagnostics_storage.foreign_key_estate(self.store)

    def test_estate_counts_declarations_and_both_ends(self) -> None:
        estate = self.estate
        self.assertGreater(int(estate["declarations"]), 100)  # type: ignore[arg-type]
        self.assertGreater(int(estate["child_tables"]), 50)  # type: ignore[arg-type]
        self.assertGreater(int(estate["parent_tables"]), 20)  # type: ignore[arg-type]
        self.assertLessEqual(
            int(estate["child_tables"]),  # type: ignore[arg-type]
            len(self.store.table_names()),
        )

    def test_most_referenced_registers_are_ranked(self) -> None:
        ranked = self.estate["most_referenced"]
        assert isinstance(ranked, list) and ranked
        counts = [int(entry["references"]) for entry in ranked]
        self.assertEqual(counts, sorted(counts, reverse=True))
        names = {str(entry["table"]) for entry in ranked}
        self.assertTrue(names <= set(self.store.table_names()))

    def test_delete_rules_add_up_to_the_declarations(self) -> None:
        rules = self.estate["on_delete"]
        assert isinstance(rules, dict)
        self.assertEqual(sum(rules.values()), self.estate["declarations"])
        self.assertTrue(all(rule == rule.lower() for rule in rules))

    def test_bundle_carries_the_estate_in_storage(self) -> None:
        bundle = diagnostics.report(self.store)
        storage = bundle["storage"]
        assert isinstance(storage, dict)
        estate = storage["foreign_keys"]
        assert isinstance(estate, dict)
        self.assertEqual(estate["declarations"], self.estate["declarations"])


if __name__ == "__main__":
    unittest.main()

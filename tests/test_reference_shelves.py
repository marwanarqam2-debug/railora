"""Reference shelf merging: duplicate keys refuse instead of shadowing."""

from __future__ import annotations

import unittest

from railora import (
    capital_handbook,
    crossing_glossary,
    crossing_handbook,
    reference_table,
    revenue_glossary,
    revenue_handbook,
)


class MergeShelvesTests(unittest.TestCase):
    def test_merge_keeps_shelf_order(self) -> None:
        merged = reference_table.merge_shelves({"a": 1, "b": 2}, {"c": 3})
        self.assertEqual(list(merged), ["a", "b", "c"])
        self.assertEqual(merged, {"a": 1, "b": 2, "c": 3})

    def test_duplicate_key_refuses_by_name(self) -> None:
        with self.assertRaisesRegex(ValueError, "'penalty_recovery' is stated twice"):
            reference_table.merge_shelves(
                {"penalty_recovery": "base"}, {"penalty_recovery": "shelf"}
            )

    def test_empty_shelves_merge_to_empty(self) -> None:
        self.assertEqual(reference_table.merge_shelves(), {})
        self.assertEqual(reference_table.merge_shelves({}, {}), {})

    def test_served_tables_have_no_shadowed_entries(self) -> None:
        # Importing these modules already ran merge_shelves; the
        # counts pin the served tables so a shelf edit that drops
        # or duplicates an entry is a visible change, not a shadow.
        self.assertEqual(len(revenue_glossary.GLOSSARY), 236)
        self.assertEqual(len(revenue_handbook.HANDBOOK), 240)
        self.assertEqual(len(capital_handbook.HANDBOOK), 43)
        self.assertEqual(len(crossing_handbook.HANDBOOK), 36)
        self.assertEqual(len(crossing_glossary.glossary_terms()), 58)

    def test_formerly_shadowed_term_serves_shelf_definition(self) -> None:
        entry = revenue_glossary.GLOSSARY["penalty_recovery"]
        self.assertIn("actually collected", str(entry["definition"]))


if __name__ == "__main__":
    unittest.main()

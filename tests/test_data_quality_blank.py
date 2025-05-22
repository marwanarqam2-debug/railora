"""Blank references and the empty database.

A blank ``reference`` makes a row unaddressable by name, and a
fresh database must answer coherence cleanly rather than
tripping over its own empty registers.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import RailoraTestCase, TicketingTestCase
from test_data_quality_refs import findings_for


class BlankReferenceTests(TicketingTestCase):
    def test_blank_ticket_reference_is_an_error(self) -> None:
        sold = self.sell()
        self.corrupt()
        self.store.execute(
            "UPDATE tickets SET reference = '  ' WHERE reference = ?", (sold.reference,)
        )
        report = data_quality.report(self.store)
        blanks = findings_for(report, "blank_reference")
        self.assertEqual(len(blanks), 1)
        self.assertEqual(blanks[0]["table"], "tickets")
        self.assertEqual(blanks[0]["severity"], "error")
        self.assertTrue(report["partial"])


class EmptyDatabaseTests(RailoraTestCase):
    def test_fresh_database_is_coherent(self) -> None:
        report = data_quality.report(self.store)
        self.assertEqual(report["errors"], 0)
        self.assertEqual(report["warnings"], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["worst_tables"], [])
        catalogue = report["by_check"]
        self.assertIsInstance(catalogue, list)
        self.assertTrue(all(entry["issues"] == 0 for entry in catalogue))  # type: ignore[attr-defined]
        self.assertGreater(int(report["tables_scanned"]), 200)


if __name__ == "__main__":
    unittest.main()

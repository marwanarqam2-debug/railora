"""Form families: values outside their declared form.

Scratch registers carry the corrupt shapes a hand-edited
database would, so each family is judged on the columns it
claims and the neighbours it must leave alone.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import findings_for


class InvalidBooleanTests(RailoraTestCase):
    def test_third_truth_value_is_an_error(self) -> None:
        self.store.execute("CREATE TABLE scratch_flags (step_free INTEGER, electrified INTEGER)")
        self.store.execute("INSERT INTO scratch_flags VALUES (2, 1), (0, -1), (1, 0)")
        report = data_quality.report(self.store)
        found = findings_for(report, "invalid_boolean")
        self.assertEqual(
            {(f["column"], f["issues"]) for f in found},
            {("step_free", 1), ("electrified", 1)},
        )
        self.assertTrue(all(f["severity"] == "error" for f in found))
        self.assertTrue(report["partial"])

    def test_null_flag_is_a_stated_absence(self) -> None:
        self.store.execute("CREATE TABLE scratch_flags_null (valid INTEGER, active INTEGER)")
        self.store.execute("INSERT INTO scratch_flags_null VALUES (NULL, 1), (0, NULL)")
        self.assertEqual(findings_for(data_quality.report(self.store), "invalid_boolean"), [])

    def test_undeclared_integer_is_not_a_boolean(self) -> None:
        # A count column holding 7 is a count, not a flag; only
        # the migration-declared boolean names are judged.
        self.store.execute("CREATE TABLE scratch_counts (doors INTEGER, valid INTEGER)")
        self.store.execute("INSERT INTO scratch_counts VALUES (7, 1)")
        self.assertEqual(findings_for(data_quality.report(self.store), "invalid_boolean"), [])


if __name__ == "__main__":
    unittest.main()

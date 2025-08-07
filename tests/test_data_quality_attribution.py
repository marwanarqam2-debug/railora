"""Attribution families: blank reasons and blank owners.

A null reason or owner is an honest absence -- nothing voided
yet, nobody assigned yet. The blank-string spelling is the
corruption: a decision recorded with an empty justification, or
work owned by nobody while claiming an owner. These suites write
that spelling raw, the way a damaged restore leaves it, and
check the honest neighbours stay unflagged.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_shapes import findings_for


class BlankReasonTests(ServiceTestCase):
    def scratch_decisions(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_decisions (reason TEXT, void_reason TEXT, note TEXT)"
        )
        self.store.execute("INSERT INTO scratch_decisions VALUES ('  ', '', 'explained')")
        self.store.execute("INSERT INTO scratch_decisions VALUES (NULL, NULL, NULL)")
        self.store.execute("INSERT INTO scratch_decisions VALUES ('signal failure', NULL, NULL)")

    def test_blank_reasons_counted_where_they_sit(self) -> None:
        self.scratch_decisions()
        found = [f for f in findings_for(self, "blank_reason") if f["table"] == "scratch_decisions"]
        self.assertEqual({f["column"] for f in found}, {"reason", "void_reason"})
        self.assertTrue(all(f["issues"] == 1 for f in found))
        self.assertTrue(all(f["severity"] == "warning" for f in found))

    def test_blank_reason_alone_never_makes_the_answer_partial(self) -> None:
        self.scratch_decisions()
        whole = data_quality.report(self.store)
        self.assertEqual(whole["errors"], 0)
        self.assertIs(whole["partial"], False)
        self.assertGreaterEqual(whole["warnings"], 2)

    def test_seeded_reasons_are_stated_or_absent(self) -> None:
        self.assertEqual(findings_for(self, "blank_reason"), [])


class BlankOwnerTests(ServiceTestCase):
    def test_blank_owner_is_counted_null_owner_is_not(self) -> None:
        self.store.execute("CREATE TABLE scratch_actions (owner TEXT, owner_code TEXT)")
        self.store.execute("INSERT INTO scratch_actions VALUES (' ', 'OWN1')")
        self.store.execute("INSERT INTO scratch_actions VALUES (NULL, NULL)")
        self.store.execute("INSERT INTO scratch_actions VALUES ('sam', 'OWN2')")
        found = [f for f in findings_for(self, "blank_owner") if f["table"] == "scratch_actions"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["column"], "owner")
        self.assertEqual(found[0]["issues"], 1)

    def test_owner_code_blankness_is_not_this_family(self) -> None:
        # owner_code is a register reference; its blankness belongs
        # to the reference families, not the attribution one.
        self.store.execute("CREATE TABLE scratch_refs (owner TEXT, owner_code TEXT)")
        self.store.execute("INSERT INTO scratch_refs VALUES ('sam', '  ')")
        found = [f for f in findings_for(self, "blank_owner") if f["table"] == "scratch_refs"]
        self.assertEqual(found, [])

    def test_seeded_owners_are_named_or_absent(self) -> None:
        self.assertEqual(findings_for(self, "blank_owner"), [])


if __name__ == "__main__":
    unittest.main()

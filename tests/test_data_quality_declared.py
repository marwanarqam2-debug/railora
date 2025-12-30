"""Declared families judged on scratch registers.

Each suite writes the corrupt shape a hand-edited database
would hold -- a value outside the vocabulary or bound its
column declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora import data_quality
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import findings_for


class DeclaredCase(RailoraTestCase):
    """One scratch register judged by one named family."""

    def judge(self, ddl_text: str, rows_text: str, family: str):  # type: ignore[no-untyped-def]
        self.store.execute(ddl_text)
        self.store.execute(rows_text)
        judged = data_quality.report(self.store)
        return judged, findings_for(judged, family)


class BlankSuffixedStatusTests(DeclaredCase):
    def test_blank_compensation_and_remedial_statuses_are_errors(self) -> None:
        judged, found = self.judge(
            "CREATE TABLE scratch_sub (compensation_status TEXT, remedial_status TEXT)",
            "INSERT INTO scratch_sub VALUES (' ', 'open'), ('due', '')",
            "blank_suffixed_status",
        )
        self.assertEqual({f["column"] for f in found}, {"compensation_status", "remedial_status"})
        self.assertEqual([f["severity"] for f in found], ["error", "error"])
        self.assertTrue(judged["partial"], "blank sub-lifecycle is partial")

    def test_own_status_stays_with_blank_status(self) -> None:
        own, found = self.judge(
            "CREATE TABLE scratch_own_status (status TEXT, remedial_status TEXT)",
            "INSERT INTO scratch_own_status VALUES ('', 'none')",
            "blank_suffixed_status",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(own, "blank_status")), 1)

    def test_resting_none_and_null_are_not_blank(self) -> None:
        _resting, found = self.judge(
            "CREATE TABLE scratch_resting (compensation_status TEXT)",
            "INSERT INTO scratch_resting VALUES ('none'), (NULL), ('paid')",
            "blank_suffixed_status",
        )
        self.assertFalse(found, "resting status")


class PaddedSuffixedStatusTests(DeclaredCase):
    def test_padded_due_and_done_are_errors(self) -> None:
        judged, found = self.judge(
            "CREATE TABLE scratch_padded_sub (compensation_status TEXT, remedial_status TEXT)",
            "INSERT INTO scratch_padded_sub VALUES (' due', 'done '), ('paid', 'open')",
            "padded_suffixed_status",
        )
        self.assertEqual(
            sorted((str(f["column"]), int(f["issues"])) for f in found),
            [("compensation_status", 1), ("remedial_status", 1)],
        )
        self.assertEqual(judged["partial"], True)

    def test_blank_suffixed_status_is_not_padded(self) -> None:
        _blank, found = self.judge(
            "CREATE TABLE scratch_blank_sub (remedial_status TEXT)",
            "INSERT INTO scratch_blank_sub VALUES ('  '), (NULL), ('none')",
            "padded_suffixed_status",
        )
        self.assertEqual(found, [], "blank is the neighbour family's judgement")

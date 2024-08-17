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
        self.store.execute(
            "CREATE TABLE scratch_flags (step_free INTEGER, electrified INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_flags VALUES (2, 1), (0, -1), (1, 0)")
        report = data_quality.report(self.store)
        found = findings_for(report, "invalid_boolean")
        self.assertEqual(
            {(f["column"], f["issues"]) for f in found},
            {("step_free", 1), ("electrified", 1)},
        )
        self.assertEqual({f["severity"] for f in found}, {"error"})
        self.assertEqual((report["errors"], report["partial"]), (2, True))

    def test_null_flag_is_a_stated_absence(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_flags_null (valid INTEGER, active INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_flags_null VALUES (NULL, 1), (0, NULL)")
        self.assertEqual(
            findings_for(data_quality.report(self.store), "invalid_boolean"), []
        )

    def test_undeclared_integer_is_not_a_boolean(self) -> None:
        # A count column holding 7 is a count, not a flag; only
        # the migration-declared boolean names are judged.
        self.store.execute("CREATE TABLE scratch_counts (doors INTEGER, valid INTEGER)")
        self.store.execute("INSERT INTO scratch_counts VALUES (7, 1)")
        judged = data_quality.report(self.store)
        by_check = {entry["check"]: entry["issues"] for entry in judged["by_check"]}  # type: ignore[union-attr]
        self.assertEqual(by_check["invalid_boolean"], 0)


class BoundedRatingTests(RailoraTestCase):
    def test_score_above_the_hundred_warns(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_scores (score INTEGER, risk_score INTEGER)"
        )
        self.store.execute(
            "INSERT INTO scratch_scores VALUES (140, 55), (80, -3), (100, 0)"
        )
        found = findings_for(data_quality.report(self.store), "score_out_of_range")
        self.assertEqual({f["column"] for f in found}, {"score", "risk_score"})
        self.assertEqual([f["severity"] for f in found], ["warning", "warning"])
        self.assertEqual(sum(int(f["issues"]) for f in found), 2)

    def test_rating_outside_the_five_warns(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_risk (likelihood INTEGER, residual_severity INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_risk VALUES (9, 3), (1, 0), (5, 5)")
        found = findings_for(
            data_quality.report(self.store), "risk_rating_out_of_range"
        )
        self.assertEqual(
            {(f["column"], f["issues"]) for f in found},
            {("likelihood", 1), ("residual_severity", 1)},
        )

    def test_text_severity_is_never_a_rating(self) -> None:
        # Severity is a word in most registers; the rating
        # family must not judge the spelling it cannot read.
        self.store.execute(
            "CREATE TABLE scratch_words (severity TEXT, likelihood INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_words VALUES ('urgent', 3)")
        self.assertEqual(
            findings_for(data_quality.report(self.store), "risk_rating_out_of_range"),
            [],
        )


class MalformedWeekdaysTests(RailoraTestCase):
    def test_impossible_and_worded_days_are_errors(self) -> None:
        self.store.execute("CREATE TABLE scratch_patterns (weekdays TEXT)")
        self.store.execute(
            "INSERT INTO scratch_patterns VALUES ('0,1,2,3,4'), ('7'), ('mon,wed'), ('')"
        )
        report = data_quality.report(self.store)
        found = findings_for(report, "malformed_weekdays")
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("weekdays", 3)])
        self.assertEqual((report["errors"], report["partial"]), (3, True))

    def test_dangling_commas_are_malformed(self) -> None:
        self.store.execute("CREATE TABLE scratch_patterns2 (weekdays TEXT)")
        self.store.execute(
            "INSERT INTO scratch_patterns2 VALUES (',1'), ('1,'), ('1,,3'), ('6')"
        )
        found = findings_for(data_quality.report(self.store), "malformed_weekdays")
        self.assertEqual(found[0]["issues"], 3)

    def test_null_weekdays_stays_unflagged(self) -> None:
        self.store.execute("CREATE TABLE scratch_patterns3 (weekdays TEXT)")
        self.store.execute("INSERT INTO scratch_patterns3 VALUES (NULL), ('0,6')")
        self.assertEqual(
            findings_for(data_quality.report(self.store), "malformed_weekdays"), []
        )


class BlankNoticeTextTests(RailoraTestCase):
    def test_blank_headline_and_body_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_notices (headline TEXT, body TEXT)")
        self.store.execute(
            "INSERT INTO scratch_notices VALUES (' ', 'Trains delayed'), ('Works', '')"
        )
        found = findings_for(data_quality.report(self.store), "blank_notice_text")
        self.assertEqual({f["column"] for f in found}, {"headline", "body"})
        self.assertEqual(sorted(int(f["issues"]) for f in found), [1, 1])

    def test_null_message_is_not_a_blank_one(self) -> None:
        self.store.execute("CREATE TABLE scratch_notices2 (message TEXT)")
        self.store.execute(
            "INSERT INTO scratch_notices2 VALUES (NULL), ('Buses replace trains')"
        )
        self.assertEqual(
            findings_for(data_quality.report(self.store), "blank_notice_text"), []
        )


class PaddedLabelTests(RailoraTestCase):
    def test_padded_name_and_title_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_labels (name TEXT, title TEXT)")
        self.store.execute(
            "INSERT INTO scratch_labels VALUES (' Alpine', 'Central'), ('Brook', 'Works ')"
        )
        found = findings_for(data_quality.report(self.store), "padded_label")
        self.assertEqual({f["column"] for f in found}, {"name", "title"})
        self.assertEqual({str(f["severity"]) for f in found}, {"warning"})

    def test_blank_label_stays_with_the_blank_family(self) -> None:
        self.store.execute("CREATE TABLE scratch_labels2 (name TEXT)")
        self.store.execute("INSERT INTO scratch_labels2 VALUES ('  '), ('Carden')")
        report = data_quality.report(self.store)
        self.assertEqual(findings_for(report, "padded_label"), [])
        self.assertEqual(len(findings_for(report, "blank_label")), 1)


class BlankPersonTests(RailoraTestCase):
    def test_blank_actor_and_assignee_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_people (actor TEXT, assigned_to TEXT)")
        self.store.execute(
            "INSERT INTO scratch_people VALUES (' ', 'sam'), ('sam', '')"
        )
        report = data_quality.report(self.store)
        found = findings_for(report, "blank_person")
        self.assertEqual({f["column"] for f in found}, {"actor", "assigned_to"})
        self.assertEqual(report["worst_tables"][0]["table"], "scratch_people")  # type: ignore[index]

    def test_null_assignee_is_unassigned_not_blank(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_people2 (assigned_staff TEXT, auditor TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_people2 VALUES (NULL, 'sam'), ('jo', NULL)"
        )
        self.assertEqual(
            findings_for(data_quality.report(self.store), "blank_person"), []
        )


if __name__ == "__main__":
    unittest.main()

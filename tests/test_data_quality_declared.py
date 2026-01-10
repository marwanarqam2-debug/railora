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


class BlankDeclaredSpellingTests(DeclaredCase):
    def test_blank_confidence_and_risk_band_warn(self) -> None:
        judged, found = self.judge(
            "CREATE TABLE scratch_bands (confidence TEXT, risk_band TEXT, age_band TEXT)",
            "INSERT INTO scratch_bands VALUES ('', 'high', ''), ('low', ' ', 'adult')",
            "blank_declared_spelling",
        )
        self.assertEqual({f["column"] for f in found}, {"confidence", "risk_band"})
        self.assertEqual([str(f["severity"]) for f in found], ["warning", "warning"])
        self.assertFalse(judged["partial"], "blank band alone is not partial")

    def test_declared_blank_age_band_is_honest(self) -> None:
        # The age-band vocabulary declares '' as not stated, so
        # this family must leave it alone however blank it is.
        _ages, found = self.judge(
            "CREATE TABLE scratch_ages (age_band TEXT, confidence TEXT)",
            "INSERT INTO scratch_ages VALUES ('', 'medium'), ('', 'high')",
            "blank_declared_spelling",
        )
        self.assertEqual(found, [], "declared blank age band")


class PaddedDeclaredSpellingTests(DeclaredCase):
    def test_padded_bands_are_errors_including_age_band(self) -> None:
        judged, found = self.judge(
            "CREATE TABLE scratch_padded_bands (confidence TEXT, risk_band TEXT, age_band TEXT)",
            "INSERT INTO scratch_padded_bands VALUES (' high', 'low', 'adult'),"
            " ('low', 'intolerable ', ' adult')",
            "padded_declared_spelling",
        )
        self.assertEqual({f["column"] for f in found}, {"confidence", "risk_band", "age_band"})
        self.assertTrue(judged["partial"], "padded band is partial")

    def test_exact_spellings_and_declared_blank_pass(self) -> None:
        _exact, found = self.judge(
            "CREATE TABLE scratch_exact_bands (confidence TEXT, age_band TEXT)",
            "INSERT INTO scratch_exact_bands VALUES ('medium', ''), ('high', '5_11')",
            "padded_declared_spelling",
        )
        self.assertFalse(found, "exact declared spelling")


class GradeOutOfRangeTests(DeclaredCase):
    def test_grade_zero_and_seven_warn(self) -> None:
        judged, found = self.judge(
            "CREATE TABLE scratch_grades (grade INTEGER, condition_grade TEXT)",
            "INSERT INTO scratch_grades VALUES (0, 'good'), (7, 'poor'), (3, 'fair')",
            "grade_out_of_range",
        )
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("grade", 2)])
        self.assertEqual(found[0]["severity"], "warning")
        self.assertFalse(judged["partial"], "grade alone is not partial")

    def test_declared_steps_and_null_pass(self) -> None:
        _steps, found = self.judge(
            "CREATE TABLE scratch_steps (grade INTEGER)",
            "INSERT INTO scratch_steps VALUES (1), (5), (NULL)",
            "grade_out_of_range",
        )
        self.assertEqual(found, [], "declared grade steps")


class BlankSerialTests(DeclaredCase):
    def test_blank_serials_warn_and_group_together(self) -> None:
        judged, found = self.judge(
            "CREATE TABLE scratch_serials (serial TEXT, status TEXT)",
            "INSERT INTO scratch_serials VALUES (' ', 'installed'), ('', 'installed'),"
            " ('SN-9', 'removed')",
            "blank_serial",
        )
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("serial", 2)])
        self.assertGreaterEqual(int(judged["warnings"]), 2)  # type: ignore[arg-type]

    def test_recorded_and_null_serials_pass(self) -> None:
        _recorded, found = self.judge(
            "CREATE TABLE scratch_recorded (serial TEXT)",
            "INSERT INTO scratch_recorded VALUES ('SN-1'), (NULL)",
            "blank_serial",
        )
        self.assertFalse(found, "recorded serial")


class DeclaredFamilyWiringTests(RailoraTestCase):
    def test_declared_families_reach_the_catalogue_in_order(self) -> None:
        from railora.data_quality_declared import DECLARED_FAMILIES

        names = [name for name, _severity, _runner in DECLARED_FAMILIES]
        self.assertEqual(names[0], "blank_suffixed_status")
        self.assertEqual(names[-1], "blank_serial")
        self.assertEqual(len(names), 6)
        catalogue_names = data_quality.check_names()
        for name in names:
            self.assertIn(name, catalogue_names)
        self.assertLess(
            catalogue_names.index("malformed_checksum"),
            catalogue_names.index("blank_suffixed_status"),
        )

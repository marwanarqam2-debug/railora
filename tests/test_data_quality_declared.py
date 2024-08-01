"""Declared families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value outside the vocabulary or bound its
column declares -- then checks the family that claims the
column and the neighbours it must leave alone.
"""

from __future__ import annotations

from railora import data_quality
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import findings_for


class DeclaredCase(RailoraTestCase):
    """Scratch registers judged family by family."""

    def judge(self, ddl_text: str, rows_text: str, family: str):  # type: ignore[no-untyped-def]
        for statement in (ddl_text, rows_text):
            self.store.execute(statement)
        report = data_quality.report(self.store)
        return report, findings_for(report, family)

    def expect(
        self,
        ddl: str,
        rows: str,
        family: str,
        counts: dict[str, int],
        severity: str,
        *,
        partial: bool,
    ) -> None:
        """The family counts exactly these columns, at this severity."""
        report, found = self.judge(ddl, rows, family)
        self.assertEqual({str(f["column"]): int(f["issues"]) for f in found}, counts)  # type: ignore[arg-type]
        self.assertEqual({str(f["severity"]) for f in found}, {severity})
        self.assertEqual(report["partial"], partial)

    def clean(self, ddl: str, rows: str, family: str) -> None:
        """The family leaves this register entirely alone."""
        _report, found = self.judge(ddl, rows, family)
        self.assertEqual(found, [], family)


class BlankSuffixedStatusTests(DeclaredCase):
    def test_blank_compensation_and_remedial_statuses_are_errors(self) -> None:
        self.expect(
            "CREATE TABLE scratch_sub (compensation_status TEXT, remedial_status TEXT)",
            "INSERT INTO scratch_sub VALUES (' ', 'open'), ('due', '')",
            "blank_suffixed_status",
            {"compensation_status": 1, "remedial_status": 1},
            "error",
            partial=True,
        )

    def test_own_status_stays_with_blank_status(self) -> None:
        own, found = self.judge(
            "CREATE TABLE scratch_own_status (status TEXT, remedial_status TEXT)",
            "INSERT INTO scratch_own_status VALUES ('', 'none')",
            "blank_suffixed_status",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(own, "blank_status")), 1)

    def test_resting_none_and_null_are_not_blank(self) -> None:
        self.clean(
            "CREATE TABLE scratch_resting (compensation_status TEXT)",
            "INSERT INTO scratch_resting VALUES ('none'), (NULL), ('paid')",
            "blank_suffixed_status",
        )


class PaddedSuffixedStatusTests(DeclaredCase):
    def test_padded_due_and_done_are_errors(self) -> None:
        self.expect(
            "CREATE TABLE scratch_padded_sub (compensation_status TEXT, remedial_status TEXT)",
            "INSERT INTO scratch_padded_sub VALUES (' due', 'done '), ('paid', 'open')",
            "padded_suffixed_status",
            {"compensation_status": 1, "remedial_status": 1},
            "error",
            partial=True,
        )

    def test_blank_suffixed_status_is_not_padded(self) -> None:
        self.clean(
            "CREATE TABLE scratch_blank_sub (remedial_status TEXT)",
            "INSERT INTO scratch_blank_sub VALUES ('  '), (NULL), ('none')",
            "padded_suffixed_status",
        )


class BlankDeclaredSpellingTests(DeclaredCase):
    def test_blank_confidence_and_risk_band_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_bands (confidence TEXT, risk_band TEXT, age_band TEXT)",
            "INSERT INTO scratch_bands VALUES ('', 'high', ''), ('low', ' ', 'adult')",
            "blank_declared_spelling",
            {"confidence": 1, "risk_band": 1},
            "warning",
            partial=False,
        )

    def test_declared_blank_age_band_is_honest(self) -> None:
        # The age-band vocabulary declares '' as not stated, so
        # this family must leave it alone however blank it is.
        self.clean(
            "CREATE TABLE scratch_ages (age_band TEXT, confidence TEXT)",
            "INSERT INTO scratch_ages VALUES ('', 'medium'), ('', 'high')",
            "blank_declared_spelling",
        )


class PaddedDeclaredSpellingTests(DeclaredCase):
    def test_padded_bands_are_errors_including_age_band(self) -> None:
        self.expect(
            "CREATE TABLE scratch_padded_bands (confidence TEXT, risk_band TEXT, age_band TEXT)",
            "INSERT INTO scratch_padded_bands VALUES (' high', 'low', 'adult'),"
            " ('low', 'intolerable ', ' adult')",
            "padded_declared_spelling",
            {"confidence": 1, "risk_band": 1, "age_band": 1},
            "error",
            partial=True,
        )

    def test_exact_spellings_and_declared_blank_pass(self) -> None:
        self.clean(
            "CREATE TABLE scratch_exact_bands (confidence TEXT, age_band TEXT)",
            "INSERT INTO scratch_exact_bands VALUES ('medium', ''), ('high', '5_11')",
            "padded_declared_spelling",
        )


class GradeOutOfRangeTests(DeclaredCase):
    def test_grade_zero_and_seven_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_grades (grade INTEGER, condition_grade TEXT)",
            "INSERT INTO scratch_grades VALUES (0, 'good'), (7, 'poor'), (3, 'fair')",
            "grade_out_of_range",
            {"grade": 2},
            "warning",
            partial=False,
        )

    def test_declared_steps_and_null_pass(self) -> None:
        self.clean(
            "CREATE TABLE scratch_steps (grade INTEGER)",
            "INSERT INTO scratch_steps VALUES (1), (5), (NULL)",
            "grade_out_of_range",
        )


class BlankSerialTests(DeclaredCase):
    def test_blank_serials_warn_and_group_together(self) -> None:
        self.expect(
            "CREATE TABLE scratch_serials (serial TEXT, status TEXT)",
            "INSERT INTO scratch_serials VALUES (' ', 'installed'), ('', 'installed'),"
            " ('SN-9', 'removed')",
            "blank_serial",
            {"serial": 2},
            "warning",
            partial=False,
        )

    def test_recorded_and_null_serials_pass(self) -> None:
        self.clean(
            "CREATE TABLE scratch_recorded (serial TEXT)",
            "INSERT INTO scratch_recorded VALUES ('SN-1'), (NULL)",
            "blank_serial",
        )


class DeclaredFamilyWiringTests(RailoraTestCase):
    def test_declared_families_reach_the_catalogue_in_order(self) -> None:
        from railora.data_quality_declared import DECLARED_FAMILIES

        declared = [entry[0] for entry in DECLARED_FAMILIES]
        self.assertEqual(
            (declared[0], declared[-1], len(declared)), ("blank_suffixed_status", "blank_serial", 6)
        )
        catalogue = list(data_quality.check_names())
        self.assertTrue(set(declared) <= set(catalogue))
        self.assertLess(catalogue.index("malformed_checksum"), catalogue.index(declared[0]))

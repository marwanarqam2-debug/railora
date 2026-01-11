"""The data-quality command through the CLI: exit status branches."""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase


class DataQualityCliTests(ServiceTestCase):
    def test_clean_database_answers_zero(self) -> None:
        status, payload = self.run_cli("data-quality")
        self.assertEqual(status, 0)
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["findings"], [])
        self.assertGreater(int(payload["tables_scanned"]), 200)  # type: ignore[arg-type]

    def test_incoherent_database_answers_partial(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        status, payload = self.run_cli("data-quality")
        self.assertEqual(status, 1)
        self.assertTrue(payload["partial"])
        findings = payload["findings"]
        assert isinstance(findings, list)
        self.assertTrue(any(f["check"] == "blank_status" for f in findings))

    def test_min_severity_flag_reaches_the_report(self) -> None:
        status, payload = self.run_cli("data-quality", "--min-severity", "error")
        self.assertEqual(status, 0)
        self.assertEqual(payload["min_severity"], "error")

    def test_unknown_severity_is_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_cli("data-quality", "--min-severity", "fatal")
        self.assertEqual(caught.exception.code, 2)


class ShapeFamilyCliTests(ServiceTestCase):
    """New shape families through the parser: partial follows severity.

    Each corruption sits in a scratch register the live-schema
    scan picks up; the command must narrow to the named family,
    state its findings, and branch its exit status on whether
    that family is an error or a warning -- the contract a probe
    author wires an alert to.
    """

    def test_blank_annotation_cli_warns_clean(self) -> None:
        self.store.execute("CREATE TABLE cli_notes (note TEXT, description TEXT)")
        self.store.execute("INSERT INTO cli_notes VALUES (' ', 'stated')")
        status, payload = self.run_cli("data-quality", "--check", "blank_annotation")
        self.assertEqual((status, payload["partial"], payload["errors"]), (0, False, 0))
        self.assertEqual(payload["check"], "blank_annotation")

    def test_padded_classification_cli_answers_partial(self) -> None:
        self.store.execute("CREATE TABLE cli_triage (severity TEXT, kind TEXT)")
        self.store.execute("INSERT INTO cli_triage VALUES (' urgent', 'signal')")
        status, payload = self.run_cli("data-quality", "--check", "padded_classification")
        self.assertEqual((status, payload["partial"]), (1, True))
        self.assertGreaterEqual(int(payload["errors"]), 1)  # type: ignore[arg-type]

    def test_inverted_span_cli_names_the_pair(self) -> None:
        self.store.execute("CREATE TABLE cli_spans (from_seq INTEGER, to_seq INTEGER)")
        self.store.execute("INSERT INTO cli_spans VALUES (12, 3)")
        status, payload = self.run_cli("data-quality", "--check", "inverted_span")
        span_column = payload["findings"][0]["column"]  # type: ignore[index]
        self.assertEqual((status, span_column), (1, "from_seq..to_seq"))

    def test_non_positive_id_cli_answers_partial(self) -> None:
        self.store.execute("CREATE TABLE cli_links (id INTEGER, entity_id INTEGER)")
        self.store.execute("INSERT INTO cli_links VALUES (1, 0)")
        status, payload = self.run_cli("data-quality", "--check", "non_positive_id")
        id_columns = [f["column"] for f in payload["findings"]]  # type: ignore[union-attr]
        self.assertEqual((status, id_columns), (1, ["entity_id"]))

    def test_negative_scaled_measure_cli_warns_clean(self) -> None:
        self.store.execute("CREATE TABLE cli_energy (cumulative_milli_kwh INTEGER)")
        self.store.execute("INSERT INTO cli_energy VALUES (-42)")
        status, payload = self.run_cli("data-quality", "--check", "negative_scaled_measure")
        self.assertEqual((status, payload["partial"]), (0, False))
        self.assertGreaterEqual(int(payload["warnings"]), 1)  # type: ignore[arg-type]

    def test_diagnostics_cli_states_the_severity_split(self) -> None:
        self.store.execute("CREATE TABLE cli_bundle_notes (note TEXT, owner TEXT)")
        self.store.execute("INSERT INTO cli_bundle_notes VALUES (' ', ' ')")
        status, payload = self.run_cli("diagnostics")
        summary = payload["coherence_summary"]
        assert isinstance(summary, dict)
        self.assertEqual(status, 0)
        self.assertEqual(summary["error_families_with_findings"], 0)
        self.assertEqual(summary["warning_families_with_findings"], 2)
        self.assertIsNone(summary["worst_error_family"])


class EnumAndContactDispatchTests(ServiceTestCase):
    def test_padded_enum_cli_answers_partial(self) -> None:
        self.store.execute("CREATE TABLE cli_roles (role TEXT, channel TEXT)")
        self.store.execute("INSERT INTO cli_roles VALUES (' driver', 'phone')")
        status, payload = self.run_cli("data-quality", "--check", "padded_enum_spelling")
        columns = [f["column"] for f in payload["findings"]]  # type: ignore[union-attr]
        self.assertEqual((status, columns), (1, ["role"]))

    def test_malformed_email_cli_warns_clean(self) -> None:
        self.store.execute("CREATE TABLE cli_members (email TEXT)")
        self.store.execute("INSERT INTO cli_members VALUES ('sam.example.test')")
        status, payload = self.run_cli("data-quality", "--check", "malformed_email")
        self.assertEqual((status, payload["partial"]), (0, False))
        self.assertGreaterEqual(int(payload["warnings"]), 1)  # type: ignore[arg-type]

    def test_diagnostics_cli_states_the_worst_warning(self) -> None:
        self.store.execute("CREATE TABLE cli_warn_notes (note TEXT)")
        self.store.execute("INSERT INTO cli_warn_notes VALUES (' '), (' ')")
        status, payload = self.run_cli("diagnostics")
        summary = payload["coherence_summary"]
        assert isinstance(summary, dict)
        self.assertEqual(status, 0)
        self.assertEqual(summary["worst_warning_family"], "blank_annotation")
        self.assertEqual(summary["worst_warning_family_issues"], 2)


class FormFamilyDispatchTests(ServiceTestCase):
    """Form families through the parser: partial follows severity."""

    def check_cli(self, ddl: str, rows: str, check: str) -> tuple[int, dict[str, object]]:
        self.store.execute(ddl)
        self.store.execute(rows)
        return self.run_cli("data-quality", "--check", check)

    def test_invalid_boolean_cli_answers_partial(self) -> None:
        status, payload = self.check_cli(
            "CREATE TABLE cli_flags (refundable INTEGER, step_free INTEGER)",
            "INSERT INTO cli_flags VALUES (3, 1)",
            "invalid_boolean",
        )
        findings = payload["findings"]
        assert isinstance(findings, list)
        self.assertEqual((status, [f["column"] for f in findings]), (1, ["refundable"]))

    def test_malformed_weekdays_cli_answers_partial(self) -> None:
        status, payload = self.check_cli(
            "CREATE TABLE cli_patterns (weekdays TEXT)",
            "INSERT INTO cli_patterns VALUES ('0,7')",
            "malformed_weekdays",
        )
        self.assertEqual((status, payload["partial"], payload["errors"]), (1, True, 1))

    def test_blank_person_cli_warns_clean(self) -> None:
        status, payload = self.check_cli(
            "CREATE TABLE cli_people (assigned_to TEXT)",
            "INSERT INTO cli_people VALUES (' ')",
            "blank_person",
        )
        self.assertEqual((status, payload["partial"]), (0, False))
        self.assertGreaterEqual(int(payload["warnings"]), 1)  # type: ignore[arg-type]

    def test_diagnostics_cli_states_the_clean_split(self) -> None:
        status, payload = self.run_cli("diagnostics")
        summary, catalogue = payload["coherence_summary"], payload["coherence_catalogue"]
        assert isinstance(summary, dict) and isinstance(catalogue, dict)
        self.assertEqual(status, 0)
        self.assertEqual(summary["clean_error_families"], catalogue["error_families"])
        self.assertEqual(summary["clean_warning_families"], catalogue["warning_families"])


class LinkFamilyDispatchTests(ServiceTestCase):
    """Link families through the parser: partial follows severity."""

    def dispatch(self, ddl_text: str, rows_text: str, family: str) -> tuple[int, dict[str, object]]:
        self.store.execute(ddl_text)
        self.store.execute(rows_text)
        return self.run_cli("data-quality", "--check", family)

    def test_padded_code_reference_cli_answers_partial(self) -> None:
        status, payload = self.dispatch(
            "CREATE TABLE cli_links (station_code TEXT, asset_code TEXT)",
            "INSERT INTO cli_links VALUES (' ALP', 'AST-9')",
            "padded_code_reference",
        )
        findings = payload["findings"]
        assert isinstance(findings, list)
        self.assertEqual((status, [f["column"] for f in findings]), (1, ["station_code"]))

    def test_malformed_checksum_cli_warns_clean(self) -> None:
        status, payload = self.dispatch(
            "CREATE TABLE cli_frozen (checksum TEXT)",
            "INSERT INTO cli_frozen VALUES ('not-a-digest')",
            "malformed_checksum",
        )
        self.assertEqual((status, payload["partial"], payload["errors"]), (0, False, 0))

    def test_blank_linked_reference_cli_warns_clean(self) -> None:
        status, payload = self.dispatch(
            "CREATE TABLE cli_blank_refs (invoice_reference TEXT)",
            "INSERT INTO cli_blank_refs VALUES (' ')",
            "blank_linked_reference",
        )
        self.assertEqual((status, payload["check"]), (0, "blank_linked_reference"))

    def test_diagnostics_cli_states_the_error_issue_share(self) -> None:
        self.store.execute("CREATE TABLE cli_share (ticket_reference TEXT, note TEXT)")
        self.store.execute("INSERT INTO cli_share VALUES (' TKT-1', ' '), ('TKT-2', ' ')")
        status, payload = self.run_cli("diagnostics")
        share = payload["coherence_summary"]
        assert isinstance(share, dict)
        self.assertEqual((status, share["error_issue_share_percent"]), (1, 33.3))


class DeclaredFamilyDispatchTests(ServiceTestCase):
    """Declared families through the parser: partial follows severity."""

    def dispatch_declared(self, ddl: str, rows: str, check: str) -> tuple[int, dict[str, object]]:
        self.store.execute(ddl)
        self.store.execute(rows)
        return self.run_cli("data-quality", "--check", check)

    def test_blank_suffixed_status_cli_answers_partial(self) -> None:
        status, payload = self.dispatch_declared(
            "CREATE TABLE cli_sub (remedial_status TEXT)",
            "INSERT INTO cli_sub VALUES (' ')",
            "blank_suffixed_status",
        )
        findings = payload["findings"]
        assert isinstance(findings, list)
        self.assertEqual((status, [f["column"] for f in findings]), (1, ["remedial_status"]))

    def test_grade_out_of_range_cli_warns_clean(self) -> None:
        status, payload = self.dispatch_declared(
            "CREATE TABLE cli_grades (grade INTEGER)",
            "INSERT INTO cli_grades VALUES (9)",
            "grade_out_of_range",
        )
        self.assertEqual((status, payload["partial"]), (0, False))
        self.assertGreaterEqual(int(payload["warnings"]), 1)  # type: ignore[arg-type]

    def test_blank_serial_cli_warns_clean(self) -> None:
        status, payload = self.dispatch_declared(
            "CREATE TABLE cli_serials (serial TEXT)",
            "INSERT INTO cli_serials VALUES ('')",
            "blank_serial",
        )
        self.assertEqual((status, payload["check"]), (0, "blank_serial"))

    def test_diagnostics_cli_states_the_warning_issue_share(self) -> None:
        self.store.execute("CREATE TABLE cli_warn_share (ticket_reference TEXT, note TEXT)")
        self.store.execute("INSERT INTO cli_warn_share VALUES (' TKT-1', ' '), ('TKT-2', ' ')")
        status, payload = self.run_cli("diagnostics")
        summary = payload["coherence_summary"]
        assert isinstance(summary, dict)
        self.assertEqual(status, 1)
        self.assertEqual(summary["warning_issue_share_percent"], 66.7)


if __name__ == "__main__":
    unittest.main()

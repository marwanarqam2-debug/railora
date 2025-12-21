"""Link families judged on scratch registers.

Each suite writes the corrupt shape a hand-edited database
would hold, then checks the family that claims the column
and the neighbours it must leave alone.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora.data_quality_links import LINK_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import findings_for


class LinkCase(RailoraTestCase):
    """One scratch register judged by one named family."""

    def judge(self, ddl_text: str, rows_text: str, family: str):  # type: ignore[no-untyped-def]
        self.store.execute(ddl_text)
        self.store.execute(rows_text)
        judged = data_quality.report(self.store)
        return judged, findings_for(judged, family)


class LinkFamilyWiringTests(RailoraTestCase):
    def test_link_families_reach_the_catalogue_in_order(self) -> None:
        names = [name for name, _severity, _runner in LINK_FAMILIES]
        self.assertEqual(names[0], "padded_code_reference")
        self.assertEqual(names[-1], "malformed_checksum")
        self.assertEqual(len(names), 7)
        catalogue_names = data_quality.check_names()
        for name in names:
            self.assertIn(name, catalogue_names)


class PaddedCodeReferenceTests(LinkCase):
    def test_padded_station_and_asset_codes_are_errors(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_links (station_code TEXT, asset_code TEXT, code TEXT)",
            "INSERT INTO scratch_links VALUES (' ALP', 'AST-9', 'L1'), ('BRK', 'AST-2 ', 'L2')",
            "padded_code_reference",
        )
        self.assertEqual(
            sorted((str(f["column"]), int(f["issues"])) for f in found),
            [("asset_code", 1), ("station_code", 1)],
        )
        self.assertEqual([f["severity"] for f in found], ["error", "error"])
        self.assertTrue(report["partial"], "padded link is partial")

    def test_own_code_stays_with_padded_identifier(self) -> None:
        # A register's own code is the identifier family's
        # judgement; the link family must not count it twice.
        own, found = self.judge(
            "CREATE TABLE scratch_own (code TEXT, station_code TEXT)",
            "INSERT INTO scratch_own VALUES (' L1', 'ALP')",
            "padded_code_reference",
        )
        self.assertEqual((found, len(findings_for(own, "padded_identifier"))), ([], 1))

    def test_blank_and_null_references_are_not_padded(self) -> None:
        _unlinked, found = self.judge(
            "CREATE TABLE scratch_unlinked (station_code TEXT)",
            "INSERT INTO scratch_unlinked VALUES ('  '), (NULL), ('ALP')",
            family="padded_code_reference",
        )
        self.assertEqual(found, [], "padded link")


class BlankCodeReferenceTests(LinkCase):
    def test_blank_station_and_crew_codes_warn(self) -> None:
        blanked, found = self.judge(
            "CREATE TABLE scratch_blank_links (station_code TEXT, crew_code TEXT)",
            "INSERT INTO scratch_blank_links VALUES (' ', 'CR1'), ('ALP', '')",
            "blank_code_reference",
        )
        self.assertEqual({f["column"] for f in found}, {"station_code", "crew_code"})
        self.assertEqual([str(f["severity"]) for f in found], ["warning", "warning"])
        # Orphan families judge the named codes beside this
        # one; the blank link itself is only a warning.
        self.assertGreaterEqual(int(blanked["warnings"]), 2)  # type: ignore[arg-type]

    def test_null_code_reference_is_unlinked_not_blank(self) -> None:
        _nulls, found = self.judge(
            "CREATE TABLE scratch_null_links (depot_code TEXT)",
            "INSERT INTO scratch_null_links VALUES (NULL), ('DEP1')",
            "blank_code_reference",
        )
        self.assertFalse(found, "blank link")


class PaddedLinkedReferenceTests(LinkCase):
    def test_padded_ticket_and_invoice_references_are_errors(self) -> None:
        refs, found = self.judge(
            "CREATE TABLE scratch_refs (ticket_reference TEXT, invoice_reference TEXT)",
            "INSERT INTO scratch_refs VALUES (' TKT-1', 'INV-9'), ('TKT-2', 'INV-8 ')",
            "padded_linked_reference",
        )
        self.assertEqual(
            sorted(str(f["column"]) for f in found),
            ["invoice_reference", "ticket_reference"],
        )
        self.assertEqual((refs["errors"], refs["partial"]), (2, True))

    def test_own_reference_stays_with_padded_identifier(self) -> None:
        own_ref, found = self.judge(
            "CREATE TABLE scratch_own_ref (reference TEXT, ticket_reference TEXT)",
            "INSERT INTO scratch_own_ref VALUES (' R1', 'TKT-1')",
            "padded_linked_reference",
        )
        self.assertEqual((found, len(findings_for(own_ref, "padded_identifier"))), ([], 1))


class BlankLinkedReferenceTests(LinkCase):
    def test_blank_hazard_and_pass_references_warn(self) -> None:
        _blank_refs, found = self.judge(
            "CREATE TABLE scratch_blank_refs (hazard_reference TEXT, pass_reference TEXT)",
            "INSERT INTO scratch_blank_refs VALUES ('', 'PAS-1'), ('HAZ-2', '  ')",
            "blank_linked_reference",
        )
        self.assertEqual(
            sorted(str(f["column"]) for f in found), ["hazard_reference", "pass_reference"]
        )
        self.assertEqual(sorted(int(f["issues"]) for f in found), [1, 1])

    def test_null_linked_reference_stands_alone_honestly(self) -> None:
        alone, found = self.judge(
            "CREATE TABLE scratch_alone (ticket_reference TEXT)",
            "INSERT INTO scratch_alone VALUES (NULL), ('TKT-3')",
            "blank_linked_reference",
        )
        self.assertEqual((found, alone["worst_tables"]), ([], []))


class LevelOutOfRangeTests(LinkCase):
    def test_level_above_the_third_step_warns(self) -> None:
        _levels, found = self.judge(
            "CREATE TABLE scratch_levels (escalation_level INTEGER, protection_level INTEGER)",
            "INSERT INTO scratch_levels VALUES (7, 2), (1, -1), (3, 0)",
            "level_out_of_range",
        )
        self.assertEqual(
            sorted(str(f["column"]) for f in found),
            ["escalation_level", "protection_level"],
        )
        self.assertEqual([f["severity"] for f in found], ["warning", "warning"])

    def test_worded_level_is_never_judged_as_a_number(self) -> None:
        # One register spells level as a word; only the named
        # four-step columns are this family's business.
        _river, found = self.judge(
            "CREATE TABLE scratch_river (level TEXT, escalation_level INTEGER)",
            "INSERT INTO scratch_river VALUES ('alarm', 2)",
            "level_out_of_range",
        )
        self.assertEqual(len(found), 0, "worded level")


class PriorityOutOfRangeTests(LinkCase):
    def test_priority_below_one_and_above_the_widest_span_warn(self) -> None:
        _queue, found = self.judge(
            "CREATE TABLE scratch_queue (priority INTEGER)",
            "INSERT INTO scratch_queue VALUES (0), (1000), (5), (999)",
            "priority_out_of_range",
        )
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("priority", 2)])

    def test_narrower_register_span_is_not_a_shape_lie(self) -> None:
        # Path requests bound priority at nine, pricing rules at
        # 999; a stored 50 is the narrow register's own repair.
        _paths, found = self.judge(
            "CREATE TABLE scratch_paths (priority INTEGER)",
            "INSERT INTO scratch_paths VALUES (50), (1)",
            "priority_out_of_range",
        )
        self.assertEqual(found, [], "narrow priority")


class MalformedChecksumTests(LinkCase):
    def test_short_and_non_hex_checksums_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_frozen (checksum TEXT)")
        self.store.execute(
            "INSERT INTO scratch_frozen VALUES (?), ('abc123'), (?)",
            ("a" * 64, "g" * 64),
        )
        found = findings_for(data_quality.report(self.store), "malformed_checksum")
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("checksum", 2)])
        self.assertEqual(found[0]["severity"], "warning")

    def test_uppercase_digest_does_not_match_the_writer(self) -> None:
        # Writers store hexdigest() lowercase; an uppercased
        # copy fails every recomputation it is checked against.
        self.store.execute("CREATE TABLE scratch_upper (checksum TEXT)")
        self.store.execute("INSERT INTO scratch_upper VALUES (?)", ("A" * 64,))
        found = findings_for(data_quality.report(self.store), "malformed_checksum")
        self.assertEqual(found[0]["issues"], 1)

    def test_null_checksum_is_an_unfrozen_row_not_a_bad_digest(self) -> None:
        self.store.execute("CREATE TABLE scratch_unfrozen (checksum TEXT)")
        self.store.execute("INSERT INTO scratch_unfrozen VALUES (NULL), (?)", ("0" * 64,))
        self.assertEqual(findings_for(data_quality.report(self.store), "malformed_checksum"), [])


class LinkReportDepthTests(LinkCase):
    """The link families inside the whole report, not alone."""

    def test_clean_report_states_every_link_family_at_zero(self) -> None:
        report = data_quality.report(self.store)
        by_check = {entry["check"]: entry["issues"] for entry in report["by_check"]}  # type: ignore[union-attr]
        for name, _severity, _runner in LINK_FAMILIES:
            self.assertEqual(by_check[name], 0, name)
        self.assertEqual(report["checks_run"], len(by_check))

    def test_worst_tables_roll_link_errors_and_warnings_apart(self) -> None:
        self.store.execute("CREATE TABLE scratch_rollup (ticket_reference TEXT, owner TEXT)")
        self.store.execute("INSERT INTO scratch_rollup VALUES (' TKT-1', ' '), ('TKT-2', ' ')")
        report = data_quality.report(self.store)
        worst = report["worst_tables"][0]  # type: ignore[index]
        self.assertEqual(worst["table"], "scratch_rollup")
        self.assertEqual((worst["errors"], worst["warnings"], worst["issues"]), (1, 2, 3))

    def test_error_filter_hides_link_warnings_but_keeps_totals(self) -> None:
        self.store.execute("CREATE TABLE scratch_filter (priority INTEGER, checksum TEXT)")
        self.store.execute("INSERT INTO scratch_filter VALUES (0, 'short')")
        filtered = data_quality.report(self.store, min_severity="error")
        visible = {finding["check"] for finding in filtered["findings"]}  # type: ignore[union-attr]
        self.assertNotIn("priority_out_of_range", visible)
        self.assertNotIn("malformed_checksum", visible)
        self.assertGreaterEqual(int(filtered["warnings"]), 2)  # type: ignore[arg-type]


class LinkCatalogueDepthTests(RailoraTestCase):
    """Catalogue entries for the link families, stated in words."""

    def link_entries(self) -> dict[str, dict[str, object]]:
        catalogue_checks = data_quality.catalogue()["checks"]
        assert isinstance(catalogue_checks, list)
        return {str(item["check"]): item for item in catalogue_checks}

    def test_link_descriptions_name_the_shape_they_judge(self) -> None:
        catalogued = self.link_entries()
        self.assertIn("code references", str(catalogued["padded_code_reference"]["description"]))
        self.assertIn("linked references", str(catalogued["blank_linked_reference"]["description"]))
        self.assertIn("hex digest", str(catalogued["malformed_checksum"]["description"]))
        self.assertIn("0 to 3", str(catalogued["level_out_of_range"]["description"]))

    def test_only_padded_links_make_the_answer_partial(self) -> None:
        catalogued = self.link_entries()
        partial_makers = {
            name for name, _severity, _runner in LINK_FAMILIES if catalogued[name]["makes_partial"]
        }
        self.assertEqual(partial_makers, {"padded_code_reference", "padded_linked_reference"})


if __name__ == "__main__":
    unittest.main()

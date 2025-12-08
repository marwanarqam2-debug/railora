"""Link families: references and bounds no lookup can follow.

Scratch registers carry the corrupt shapes a hand-edited
database would, so each family is judged on the columns it
claims and the neighbours it must leave alone.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import findings_for


class PaddedCodeReferenceTests(RailoraTestCase):
    def test_padded_station_and_asset_codes_are_errors(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_links (station_code TEXT, asset_code TEXT, code TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_links VALUES (' ALP', 'AST-9', 'L1'), ('BRK', 'AST-2 ', 'L2')"
        )
        report = data_quality.report(self.store)
        found = findings_for(report, "padded_code_reference")
        self.assertEqual(
            {(f["column"], f["issues"]) for f in found},
            {("station_code", 1), ("asset_code", 1)},
        )
        self.assertEqual({f["severity"] for f in found}, {"error"})
        self.assertTrue(report["partial"])

    def test_own_code_stays_with_padded_identifier(self) -> None:
        # A register's own code is the identifier family's
        # judgement; the link family must not count it twice.
        self.store.execute("CREATE TABLE scratch_own (code TEXT, station_code TEXT)")
        self.store.execute("INSERT INTO scratch_own VALUES (' L1', 'ALP')")
        report = data_quality.report(self.store)
        self.assertEqual(findings_for(report, "padded_code_reference"), [])
        self.assertEqual(len(findings_for(report, "padded_identifier")), 1)

    def test_blank_and_null_references_are_not_padded(self) -> None:
        self.store.execute("CREATE TABLE scratch_unlinked (station_code TEXT)")
        self.store.execute("INSERT INTO scratch_unlinked VALUES ('  '), (NULL), ('ALP')")
        self.assertEqual(findings_for(data_quality.report(self.store), "padded_code_reference"), [])


class BlankCodeReferenceTests(RailoraTestCase):
    def test_blank_station_and_crew_codes_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_blank_links (station_code TEXT, crew_code TEXT)")
        self.store.execute("INSERT INTO scratch_blank_links VALUES (' ', 'CR1'), ('ALP', '')")
        report = data_quality.report(self.store)
        found = findings_for(report, "blank_code_reference")
        self.assertEqual({f["column"] for f in found}, {"station_code", "crew_code"})
        self.assertEqual({str(f["severity"]) for f in found}, {"warning"})
        # Orphan families judge the named codes beside this
        # one; the blank link itself is only a warning.
        self.assertGreaterEqual(int(report["warnings"]), 2)  # type: ignore[arg-type]

    def test_null_code_reference_is_unlinked_not_blank(self) -> None:
        self.store.execute("CREATE TABLE scratch_null_links (depot_code TEXT)")
        self.store.execute("INSERT INTO scratch_null_links VALUES (NULL), ('DEP1')")
        self.assertEqual(findings_for(data_quality.report(self.store), "blank_code_reference"), [])


class PaddedLinkedReferenceTests(RailoraTestCase):
    def test_padded_ticket_and_invoice_references_are_errors(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_refs (ticket_reference TEXT, invoice_reference TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_refs VALUES (' TKT-1', 'INV-9'), ('TKT-2', 'INV-8 ')"
        )
        report = data_quality.report(self.store)
        found = findings_for(report, "padded_linked_reference")
        self.assertEqual(
            {(f["column"], f["issues"]) for f in found},
            {("ticket_reference", 1), ("invoice_reference", 1)},
        )
        self.assertEqual((report["errors"], report["partial"]), (2, True))

    def test_own_reference_stays_with_padded_identifier(self) -> None:
        self.store.execute("CREATE TABLE scratch_own_ref (reference TEXT, ticket_reference TEXT)")
        self.store.execute("INSERT INTO scratch_own_ref VALUES (' R1', 'TKT-1')")
        report = data_quality.report(self.store)
        self.assertEqual(findings_for(report, "padded_linked_reference"), [])
        self.assertEqual(len(findings_for(report, "padded_identifier")), 1)


class BlankLinkedReferenceTests(RailoraTestCase):
    def test_blank_hazard_and_pass_references_warn(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_blank_refs (hazard_reference TEXT, pass_reference TEXT)"
        )
        self.store.execute("INSERT INTO scratch_blank_refs VALUES ('', 'PAS-1'), ('HAZ-2', '  ')")
        found = findings_for(data_quality.report(self.store), "blank_linked_reference")
        self.assertEqual(
            sorted(str(f["column"]) for f in found), ["hazard_reference", "pass_reference"]
        )
        self.assertEqual(sorted(int(f["issues"]) for f in found), [1, 1])

    def test_null_linked_reference_stands_alone_honestly(self) -> None:
        self.store.execute("CREATE TABLE scratch_alone (ticket_reference TEXT)")
        self.store.execute("INSERT INTO scratch_alone VALUES (NULL), ('TKT-3')")
        report = data_quality.report(self.store)
        self.assertEqual(findings_for(report, "blank_linked_reference"), [])
        self.assertEqual(report["worst_tables"], [])


class LevelOutOfRangeTests(RailoraTestCase):
    def test_level_above_the_third_step_warns(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_levels (escalation_level INTEGER, protection_level INTEGER)"
        )
        self.store.execute("INSERT INTO scratch_levels VALUES (7, 2), (1, -1), (3, 0)")
        found = findings_for(data_quality.report(self.store), "level_out_of_range")
        self.assertEqual(
            {(f["column"], f["issues"]) for f in found},
            {("escalation_level", 1), ("protection_level", 1)},
        )
        self.assertEqual({str(f["severity"]) for f in found}, {"warning"})

    def test_worded_level_is_never_judged_as_a_number(self) -> None:
        # One register spells level as a word; only the named
        # four-step columns are this family's business.
        self.store.execute("CREATE TABLE scratch_river (level TEXT, escalation_level INTEGER)")
        self.store.execute("INSERT INTO scratch_river VALUES ('alarm', 2)")
        self.assertEqual(findings_for(data_quality.report(self.store), "level_out_of_range"), [])


class PriorityOutOfRangeTests(RailoraTestCase):
    def test_priority_below_one_and_above_the_widest_span_warn(self) -> None:
        self.store.execute("CREATE TABLE scratch_queue (priority INTEGER)")
        self.store.execute("INSERT INTO scratch_queue VALUES (0), (1000), (5), (999)")
        found = findings_for(data_quality.report(self.store), "priority_out_of_range")
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("priority", 2)])

    def test_narrower_register_span_is_not_a_shape_lie(self) -> None:
        # Path requests bound priority at nine, pricing rules at
        # 999; a stored 50 is the narrow register's own repair.
        self.store.execute("CREATE TABLE scratch_paths (priority INTEGER)")
        self.store.execute("INSERT INTO scratch_paths VALUES (50), (1)")
        self.assertEqual(findings_for(data_quality.report(self.store), "priority_out_of_range"), [])


class MalformedChecksumTests(RailoraTestCase):
    def test_short_and_non_hex_checksums_warn(self) -> None:
        good = "a" * 64
        self.store.execute("CREATE TABLE scratch_frozen (checksum TEXT)")
        self.store.execute(
            "INSERT INTO scratch_frozen VALUES (?), ('abc123'), (?)",
            (good, "g" * 64),
        )
        found = findings_for(data_quality.report(self.store), "malformed_checksum")
        self.assertEqual([(f["column"], f["issues"]) for f in found], [("checksum", 2)])
        self.assertEqual({str(f["severity"]) for f in found}, {"warning"})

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


if __name__ == "__main__":
    unittest.main()

"""Diagnostics bundle: health, tables, export identity, contracts."""

from __future__ import annotations

import io
import json
import unittest

from railora_fixtures import DAY, ServiceTestCase

from railora import diagnostics, interchange, network
from railora.cli import main
from railora.interchange_contract import payload_fingerprint


class DiagnosticsTests(ServiceTestCase):
    def test_bundle_states_health_tables_and_export_identity(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        self.assertEqual(bundle["status"], "ok")
        self.assertFalse(bundle["partial"])
        self.assertEqual(bundle["integrity"], "ok")
        self.assertEqual(bundle["as_of"], DAY)
        tables = bundle["tables"]
        self.assertIsInstance(tables, dict)
        self.assertEqual(tables["stations"], 3)
        self.assertEqual(bundle["table_count"], len(tables))
        self.assertEqual(bundle["row_total"], sum(tables.values()))
        export = bundle["export"]
        self.assertIsInstance(export, dict)
        payload = interchange.export_network(self.store)
        self.assertEqual(export["payload_sha256"], payload_fingerprint(payload))
        self.assertEqual(export["counts"]["stations"], 3)
        self.assertEqual(export["rows"], sum(export["counts"].values()))

    def test_bundle_states_logging_and_exit_contracts(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        logging_contract = bundle["logging"]
        self.assertIsInstance(logging_contract, dict)
        self.assertEqual(logging_contract["format"], "json-lines")
        self.assertIn("command_id", logging_contract["fields"])
        self.assertIn("error_code", logging_contract["fields"])
        statuses = [entry["exit_status"] for entry in bundle["exit_contract"]]
        self.assertEqual(statuses, [0, 1, 2])

    def test_table_counts_cover_every_register_table(self) -> None:
        counts = diagnostics.table_counts(self.store)
        for table in ("stations", "sections", "services", "tickets", "audit_log"):
            self.assertIn(table, counts)
        self.assertNotIn("sqlite_sequence", counts)

    def test_cli_diagnostics_answers_json(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        status = main(
            ["--db", str(self.store.path), "--json", "diagnostics", "--on", DAY],
            out=out,
            err=err,
        )
        self.assertEqual(status, 0)
        bundle = json.loads(out.getvalue())
        self.assertEqual(bundle["service"], "railora")
        self.assertEqual(bundle["export"]["counts"]["stations"], 3)

    def test_audit_summary_counts_without_contents(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        audit = bundle["audit"]
        self.assertIsInstance(audit, dict)
        self.assertGreater(audit["rows"], 0)
        self.assertGreaterEqual(audit["actors"], 1)
        self.assertTrue(audit["last_at"])
        self.assertEqual(sum(audit["families"].values()), audit["rows"])
        self.assertNotIn("sam", str(audit))

    def test_checks_are_ordered_verdicts(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        names = [entry["check"] for entry in bundle["checks"]]
        self.assertEqual(
            names,
            [
                "integrity",
                "schema",
                "tables",
                "export_identity",
                "warnings",
                "data_quality",
                "storage",
                "foreign_key_wiring",
                "audit_trail",
            ],
        )
        self.assertTrue(all(entry["ok"] for entry in bundle["checks"]))

    def test_fingerprint_moves_when_data_moves(self) -> None:
        before = diagnostics.report(self.store, on_date=DAY)["export"]["payload_sha256"]
        network.add_station(self.store, "sam", "EST", "Eastfield", platforms=2)
        after = diagnostics.report(self.store, on_date=DAY)
        self.assertNotEqual(after["export"]["payload_sha256"], before)
        self.assertEqual(after["export"]["counts"]["stations"], 4)
        self.assertEqual(after["tables"]["stations"], 4)


if __name__ == "__main__":
    unittest.main()

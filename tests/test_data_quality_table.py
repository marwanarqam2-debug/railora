"""The --table filter: one register's findings, whole totals."""

from __future__ import annotations

import unittest

from railora_fixtures import ServiceTestCase

from railora import data_quality
from railora.errors import ValidationError


class TableFilterTests(ServiceTestCase):
    def corrupt_two_registers(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        self.store.execute("UPDATE stations SET code = '  ' WHERE code = 'CRD'")

    def test_findings_narrow_but_totals_do_not(self) -> None:
        self.corrupt_two_registers()
        narrowed = data_quality.report(self.store, table="services")
        findings = narrowed["findings"]
        assert isinstance(findings, list) and findings
        self.assertEqual({f["table"] for f in findings}, {"services"})
        whole = data_quality.report(self.store)
        self.assertEqual(narrowed["errors"], whole["errors"])
        self.assertEqual(narrowed["by_check"], whole["by_check"])
        self.assertEqual(narrowed["table"], "services")
        self.assertTrue(narrowed["partial"])

    def test_clean_register_answers_empty_not_partial(self) -> None:
        report = data_quality.report(self.store, table="stations")
        self.assertEqual(report["findings"], [])
        self.assertFalse(report["partial"])

    def test_unknown_register_is_a_validation_error(self) -> None:
        with self.assertRaises(ValidationError):
            data_quality.report(self.store, table="stationz")

    def test_table_flag_through_the_cli(self) -> None:
        self.corrupt_two_registers()
        status, payload = self.run_cli("data-quality", "--table", "stations")
        self.assertEqual(status, 1, payload)
        findings = payload["findings"]
        assert isinstance(findings, list)
        self.assertTrue(all(f["table"] == "stations" for f in findings))
        status, payload = self.run_cli("data-quality", "--table", "stationz")
        self.assertEqual(status, 2, payload)


if __name__ == "__main__":
    unittest.main()

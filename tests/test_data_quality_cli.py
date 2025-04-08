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
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute("PRAGMA ignore_check_constraints = ON")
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


if __name__ == "__main__":
    unittest.main()

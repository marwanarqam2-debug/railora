"""Structured JSON log lines: one per command, failures coded."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from railora.cli import main


class StructuredLoggingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "network.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *argv: str) -> tuple[int, list[dict[str, object]]]:
        out, err, log = io.StringIO(), io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(log):
            status = main(["--db", self.db, "--log-level", "info", *argv], out=out, err=err)
        lines = [json.loads(line) for line in log.getvalue().splitlines() if line]
        return status, lines

    def test_success_emits_one_json_line_with_outcome_fields(self) -> None:
        status, lines = self.run_cli("health")
        self.assertEqual(status, 0)
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(line["service"], "railora")
        self.assertEqual(line["command"], "health")
        self.assertEqual(line["exit_status"], 0)
        self.assertEqual(line["level"], "info")
        self.assertIn("duration_ms", line)
        self.assertIn("timestamp", line)
        self.assertIn("version", line)

    def test_failure_line_carries_stable_error_code(self) -> None:
        status, lines = self.run_cli("station", "show", "ZZZ")
        self.assertEqual(status, 1)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["exit_status"], 1)
        self.assertEqual(lines[0]["level"], "warning")
        self.assertTrue(lines[0]["error_code"])
        self.assertTrue(lines[0]["error_type"])


if __name__ == "__main__":
    unittest.main()

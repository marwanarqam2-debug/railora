"""Structured JSON log lines: one per command, failures coded."""

from __future__ import annotations

import contextlib
import io
import json
import unittest
from unittest import mock

from railora import cli, events, observability
from railora.cli import main
from railora_fixtures import RailoraTestCase


class StructuredLoggingTests(RailoraTestCase):
    @property
    def db(self) -> str:
        return str(self.store.path)

    def run_cli(self, *argv: str) -> tuple[int, list[dict[str, object]]]:
        out, err, log = io.StringIO(), io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(log):
            status = main(
                ["--db", self.db, "--log-level", "info", *argv], out=out, err=err
            )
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

    def test_command_line_carries_a_correlation_id(self) -> None:
        _status, lines = self.run_cli("health")
        self.assertTrue(lines[0]["command_id"])

    def test_internal_defect_is_tracked_not_a_traceback(self) -> None:
        out, err, log = io.StringIO(), io.StringIO(), io.StringIO()
        with (
            mock.patch.object(cli, "_dispatch", side_effect=RuntimeError("boom")),
            contextlib.redirect_stderr(log),
        ):
            status = main(
                ["--db", self.db, "--log-level", "info", "health"], out=out, err=err
            )
        self.assertEqual(status, 2)
        self.assertIn(
            "error[internal_error]: unexpected RuntimeError: boom", err.getvalue()
        )
        self.assertNotIn("Traceback", err.getvalue())
        lines = [json.loads(line) for line in log.getvalue().splitlines() if line]
        self.assertEqual(lines[0]["error_code"], "internal_error")
        self.assertEqual(lines[0]["error_type"], "RuntimeError")
        self.assertIn(str(lines[0]["command_id"]), err.getvalue())

    def test_domain_events_share_the_command_correlation_id(self) -> None:
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            logger = observability.configure_logging("info")
            with observability.log_command(logger, "health") as outcome:
                events.log_event("thing.changed", entity="thing", reference="T1")
            command_id = outcome["command_id"]
        lines = [json.loads(line) for line in log.getvalue().splitlines() if line]
        self.assertEqual(
            [line["command_id"] for line in lines], [command_id, command_id]
        )
        self.assertIsNone(events.current_command_id())


if __name__ == "__main__":
    unittest.main()

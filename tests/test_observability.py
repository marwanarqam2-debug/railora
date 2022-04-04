"""Health, metrics and structured logging outcomes."""

from __future__ import annotations

import io
import json
import logging
import unittest

from railora import observability
from railora.cli import main
from railora_fixtures import RailoraTestCase, build_network, build_service


class ObservabilityTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)

    def test_health_reports_integrity_and_counts(self) -> None:
        result = observability.health(self.store)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["integrity"], "ok")
        self.assertEqual(result["stations"], 3)
        self.assertEqual(result["services"], 1)

    def test_metrics_are_prometheus_text(self) -> None:
        text = observability.metrics_text(self.store)
        self.assertIn("railora_stations 3", text)
        self.assertIn('railora_services_by_status{status="published"} 1', text)
        self.assertTrue(text.endswith("\n"))

    def test_json_formatter_includes_outcome_fields(self) -> None:
        record = logging.LogRecord(
            "railora", logging.INFO, __file__, 1, "command finished", (), None
        )
        record.command = "health"
        record.exit_status = 0
        record.duration_ms = 1.5
        payload = json.loads(observability.JsonFormatter().format(record))
        self.assertEqual(payload["command"], "health")
        self.assertEqual(payload["exit_status"], 0)
        self.assertEqual(payload["level"], "info")

    def test_cli_health_command(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        code = main(
            ["--db", str(self.tmp.name) + "/network.db", "--json", "health"],
            out=out,
            err=err,
        )
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["status"], "ok")


if __name__ == "__main__":
    unittest.main()

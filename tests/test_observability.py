"""Health, metrics and structured logging outcomes."""

from __future__ import annotations

import io
import json
import logging
import unittest

from railora_fixtures import ServiceTestCase

from railora import incidents, maintenance, observability
from railora.cli import main


class ObservabilityTests(ServiceTestCase):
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

    def test_health_warnings_and_operational_metrics(self) -> None:
        incident = self.report("signal", "major", 10, "signal failure")
        incidents.add_action(
            self.store,
            "sam",
            incident.id,
            title="Inspect relay",
            owner="pat",
            due_date="2026-12-20",
        )
        self.add_dmu()
        maintenance.schedule_maintenance(
            self.store,
            "sam",
            "DMU1",
            kind="scheduled",
            description="bogie inspection",
            due_date="2026-12-21",
        )
        result = observability.health(self.store, on_date="2026-12-24")
        self.assertEqual(result["as_of"], "2026-12-24")
        self.assertEqual(result["warnings"]["open_incident_actions"], 1)
        self.assertEqual(result["warnings"]["overdue_incident_actions"], 1)
        self.assertEqual(result["warnings"]["overdue_maintenance"], 1)
        text = observability.metrics_text(self.store)
        self.assertIn('railora_incident_actions_by_status{status="open"} 1', text)
        self.assertIn('railora_maintenance_by_status{status="scheduled"} 1', text)
        self.assertIn('railora_units_by_status{status="available"} 1', text)


if __name__ == "__main__":
    unittest.main()

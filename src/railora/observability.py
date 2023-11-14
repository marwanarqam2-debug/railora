"""Structured logging, health and metrics.

Railora is a local CLI, so observability means: every command can emit one
structured JSON log line (command, outcome, duration) to stderr for
automation to collect; a health check that verifies database integrity and
schema; and metrics in Prometheus text format derived from the operational
tables. No telemetry leaves the machine.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager

from railora import reports, values
from railora.store import Store
from railora.values import date_or_today

LOGGER_NAME = "railora"


class JsonFormatter(logging.Formatter):
    """One JSON object per log record, with stable field names."""

    def format(self, record: logging.LogRecord) -> str:
        payload: values.Report = {
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ("command", "exit_status", "duration_ms", "error_code"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, sort_keys=True)


def configure_logging(level: str = "warning") -> logging.Logger:
    """Configure the railora logger once, writing JSON lines to stderr."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.WARNING))
    logger.propagate = False
    return logger


@contextmanager
def log_command(logger: logging.Logger, command: str) -> Iterator[dict[str, int | str]]:
    """Log one structured line when a command finishes, success or failure."""
    started = time.monotonic()
    outcome: dict[str, int | str] = {"exit_status": 0}
    try:
        yield outcome
    finally:
        duration_ms = round((time.monotonic() - started) * 1000, 1)
        raw_status = outcome.get("exit_status", 0)
        exit_status = raw_status if isinstance(raw_status, int) else 0
        logger.log(
            logging.INFO if exit_status == 0 else logging.WARNING,
            "command finished",
            extra={
                "command": command,
                "exit_status": exit_status,
                "duration_ms": duration_ms,
                "error_code": outcome.get("error_code"),
            },
        )


def health(store: Store, *, on_date: str | None = None) -> values.Report:
    """Database integrity, schema, headline counts and operational warnings.

    Warnings are counts an operator should act on -- open incident
    follow-ups, overdue maintenance and possessions currently closing a
    section -- evaluated as of ``on_date`` (today by default) so the
    answer is reproducible in tests and automation.
    """
    day = date_or_today(on_date, field="date")
    integrity = store.integrity_check()
    overview = reports.network_overview(store)
    # One query for every warning count, accessibility included: open
    # outages, expired active audits and compensation still due.
    row = store.fetchone(
        "SELECT "
        "(SELECT COUNT(*) FROM incident_actions WHERE status = 'open') "
        "AS open_incident_actions, "
        "(SELECT COUNT(*) FROM incident_actions "
        "WHERE status = 'open' AND due_date < ?) AS overdue_incident_actions, "
        "(SELECT COUNT(*) FROM maintenance_records "
        "WHERE status IN ('scheduled', 'in_progress') AND due_date < ?) "
        "AS overdue_maintenance, "
        "(SELECT COUNT(*) FROM possessions "
        "WHERE status = 'active' AND possession_date = ?) AS active_possessions, "
        "(SELECT COUNT(*) FROM freight_invoices i "
        "WHERE i.status IN ('issued', 'part_paid') AND i.due_on < ? "
        "AND EXISTS (SELECT 1 FROM freight_invoice_lines l "
        "WHERE l.invoice_id = i.id AND l.lease_id IS NOT NULL)) "
        "AS overdue_rent_invoices, "
        "(SELECT COUNT(*) FROM stock_units WHERE status = 'maintenance') "
        "AS units_in_maintenance, "
        "(SELECT COUNT(*) FROM accessibility_outages WHERE status = 'open') "
        "AS open_accessibility_outages, "
        "(SELECT COUNT(*) FROM accessibility_audits "
        "WHERE status = 'active' AND expires_on < ?) AS expired_accessibility_audits, "
        "(SELECT COUNT(*) FROM assistance_bookings "
        "WHERE compensation_status = 'due') AS assistance_compensation_due, "
        "(SELECT COUNT(*) FROM safety_actions "
        "WHERE status = 'open' AND due_on < ?) AS overdue_safety_actions, "
        "(SELECT COUNT(*) FROM safety_hazards "
        "WHERE status <> 'closed' AND review_due_on < ?) AS hazards_review_overdue, "
        "(SELECT COUNT(*) FROM safety_hazards WHERE status <> 'closed' "
        "AND residual_likelihood * residual_severity >= 10) "
        "AS high_residual_hazards, "
        "(SELECT COUNT(*) FROM complaints WHERE status IN ('received', 'triaged', "
        "'investigating', 'reopened')) AS open_complaints, "
        "(SELECT COUNT(*) FROM complaints WHERE resolution_due_on < ? AND status IN "
        "('received', 'triaged', 'investigating', 'reopened')) "
        "AS complaints_past_resolution_sla, "
        "(SELECT COUNT(*) FROM complaints WHERE status = 'received') AS untriaged_complaints, "
        "(SELECT COUNT(*) FROM infrastructure_assets a WHERE a.status = 'active' AND "
        "COALESCE((SELECT MAX(i.inspected_on) FROM asset_inspections i "
        "WHERE i.asset_code = a.code), a.installed_on) "
        "< date(?, '-' || a.inspection_interval_days || ' days')) "
        "AS overdue_asset_inspections, "
        "(SELECT COUNT(*) FROM asset_work_orders WHERE status IN ('open', 'planned') "
        "AND severity = 'critical') AS open_critical_asset_work_orders, "
        "(SELECT COUNT(*) FROM speed_restrictions WHERE status = 'active' "
        "AND imposed_on <= ? AND expires_on >= ?) AS active_speed_restrictions, "
        "(SELECT COUNT(*) FROM signal_failures WHERE status = 'open') "
        "AS open_signal_failures, "
        "(SELECT COUNT(*) FROM signal_failures WHERE status = 'open' "
        "AND severity = 'critical') AS open_critical_signal_failures, "
        "(SELECT COUNT(*) FROM signals s WHERE s.status = 'active' AND "
        "COALESCE((SELECT MAX(i.inspected_on) FROM asset_inspections i "
        "WHERE i.asset_code = s.asset_code), s.last_inspected_on, "
        "s.installed_on) < date(?, '-' || s.inspection_interval_days "
        "|| ' days')) AS overdue_signal_inspections, "
        "(SELECT COUNT(*) FROM degraded_authorisations "
        "WHERE status = 'active' AND auth_date = ?) "
        "AS active_degraded_authorisations, "
        "(SELECT COUNT(*) FROM spad_events WHERE occurred_on = ?) AS spads_on_day, "
        "(SELECT COUNT(*) FROM weather_restrictions WHERE status = 'active' "
        "AND imposed_on <= ? AND expires_on >= ?) AS active_weather_restrictions, "
        "(SELECT COUNT(*) FROM weather_restrictions WHERE status = 'active' "
        "AND kind = 'closure' AND imposed_on <= ? AND expires_on >= ?) "
        "AS active_weather_closures, "
        "(SELECT COUNT(*) FROM weather_readings WHERE status = 'active' "
        "AND severity = 'critical' AND valid_on = ?) AS critical_weather_readings_on_day, "
        "(SELECT COUNT(*) FROM treatment_runs "
        "WHERE status IN ('planned', 'authorised') AND run_on = ?) "
        "AS treatment_runs_on_day, "
        "(SELECT COUNT(*) FROM seasonal_checklist_items "
        "WHERE status = 'open' AND due_on < ?) AS overdue_seasonal_checklist, "
        "(SELECT COUNT(*) FROM seasonal_activations WHERE status = 'active') "
        "AS active_seasonal_activations, "
        "(SELECT COUNT(*) FROM sand_stores s WHERE COALESCE("
        "(SELECT SUM(quantity_kg) FROM sand_movements m "
        "WHERE m.station_code = s.station_code), 0) <= s.reorder_kg) "
        "AS sand_stores_below_reorder, "
        "(SELECT COUNT(*) FROM weather_notices WHERE status = 'published' "
        "AND valid_from <= ? AND valid_to >= ?) AS published_weather_notices, "
        "(SELECT COUNT(*) FROM weather_notices WHERE status = 'draft' "
        "AND valid_from <= ? AND valid_to >= ?) AS draft_weather_notices, "
        "(SELECT COUNT(*) FROM weather_drills WHERE status = 'scheduled' "
        "AND scheduled_on < ?) AS overdue_weather_drills, "
        "(SELECT COUNT(*) FROM weather_equipment_checks c WHERE c.result = 'fail' "
        "AND c.checked_on <= ? AND c.expires_on >= ? AND NOT EXISTS "
        "(SELECT 1 FROM weather_equipment_checks later WHERE later.unit_code = c.unit_code "
        "AND later.kind = c.kind AND later.checked_on > c.checked_on)) "
        "AS failed_weather_equipment, "
        "(SELECT COUNT(*) FROM crossing_events WHERE status = 'open') "
        "AS open_crossing_events, "
        "(SELECT COUNT(*) FROM crossing_events WHERE status = 'open' "
        "AND severity = 'critical') AS open_critical_crossing_events, "
        "(SELECT COUNT(*) FROM level_crossings WHERE status = 'degraded') "
        "AS degraded_crossings, "
        "(SELECT COUNT(*) FROM level_crossings c WHERE c.status != 'closed' AND "
        "COALESCE((SELECT MAX(i.inspected_on) FROM asset_inspections i "
        "WHERE i.asset_code = c.asset_code), c.last_inspected_on, "
        "c.installed_on) < date(?, '-' || c.inspection_interval_days "
        "|| ' days')) AS overdue_crossing_inspections, "
        "(SELECT COUNT(*) FROM lineside_inspections "
        "WHERE remedial_status = 'open' AND remedial_due_on < ?) "
        "AS overdue_lineside_remedial, "
        "(SELECT COUNT(*) FROM lineside_inspections "
        "WHERE sighting_obstructed = 1 AND remedial_status = 'open') "
        "AS obstructed_crossing_sighting, "
        "(SELECT COUNT(*) FROM trespass_reports WHERE status = 'open') "
        "AS open_trespass_reports, "
        "(SELECT COUNT(*) FROM level_crossings c WHERE c.status != 'closed' "
        "AND NOT EXISTS (SELECT 1 FROM crossing_assessments a "
        "WHERE a.crossing_code = c.code)) AS unassessed_crossings, "
        "(SELECT COUNT(*) FROM crossing_assessments a "
        "WHERE a.next_review_on < ? AND a.id = (SELECT MAX(later.id) "
        "FROM crossing_assessments later "
        "WHERE later.crossing_code = a.crossing_code)) "
        "AS crossing_reviews_overdue",
        (day.isoformat(),) * 31,
    )
    warnings = dict(row) if row is not None else {}
    return {
        "status": "ok" if integrity == "ok" else "degraded",
        "integrity": integrity,
        "schema_version": store.schema_version,
        "stations": overview["stations"],
        "services": overview["services"],
        "units_available": overview["units_available"],
        "as_of": day.isoformat(),
        "warnings": warnings,
    }


def metrics_text(store: Store) -> str:
    """Prometheus text exposition of headline operational gauges."""
    overview = reports.network_overview(store)
    lines: list[str] = []
    gauges = {
        "railora_stations": overview["stations"],
        "railora_sections": overview["sections"],
        "railora_route_length_km": overview["route_length_km"],
        "railora_units_available": overview["units_available"],
        "railora_units_total": overview["units_total"],
        "railora_crew_members": overview["crew"],
        "railora_services": overview["services"],
        "railora_schema_version": overview["schema_version"],
    }
    for name, value in gauges.items():
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name} {value}")
    # Every by-status gauge in one query; table names are literals
    # in this closed tuple and metric names travel as bound values.
    status_tables = (
        (
            "railora_services_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM services GROUP BY status",
        ),
        (
            "railora_incidents_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM incidents GROUP BY status",
        ),
        (
            "railora_incident_actions_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM incident_actions GROUP BY status",
        ),
        (
            "railora_maintenance_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM maintenance_records GROUP BY status",
        ),
        (
            "railora_consignments_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM consignments GROUP BY status",
        ),
        (
            "railora_freight_flows_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM freight_flows GROUP BY status",
        ),
        (
            "railora_tickets_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM tickets GROUP BY status",
        ),
        (
            "railora_possessions_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM possessions GROUP BY status",
        ),
        (
            "railora_retail_leases_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM retail_leases GROUP BY status",
        ),
        (
            "railora_retail_units_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM retail_units GROUP BY status",
        ),
        (
            "railora_units_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM stock_units GROUP BY status",
        ),
        (
            "railora_accessibility_outages_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM accessibility_outages GROUP BY status",
        ),
        (
            "railora_accessibility_audits_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM accessibility_audits GROUP BY status",
        ),
        (
            "railora_assistance_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM assistance_bookings GROUP BY status",
        ),
        (
            "railora_safety_hazards_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM safety_hazards GROUP BY status",
        ),
        (
            "railora_safety_actions_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM safety_actions GROUP BY status",
        ),
        (
            "railora_complaints_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM complaints GROUP BY status",
        ),
        (
            "railora_asset_work_orders_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM asset_work_orders GROUP BY status",
        ),
        (
            "railora_speed_restrictions_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM speed_restrictions GROUP BY status",
        ),
        (
            "railora_signals_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM signals GROUP BY status",
        ),
        (
            "railora_signal_failures_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM signal_failures GROUP BY status",
        ),
        (
            "railora_interlocking_routes_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM interlocking_routes GROUP BY status",
        ),
        (
            "railora_degraded_authorisations_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM degraded_authorisations "
            "GROUP BY status",
        ),
        (
            "railora_weather_readings_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM weather_readings GROUP BY status",
        ),
        (
            "railora_weather_restrictions_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM weather_restrictions GROUP BY status",
        ),
        (
            "railora_treatment_runs_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM treatment_runs GROUP BY status",
        ),
        (
            "railora_seasonal_plans_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM seasonal_plans GROUP BY status",
        ),
        (
            "railora_seasonal_activations_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM seasonal_activations GROUP BY status",
        ),
        (
            "railora_seasonal_checklist_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM seasonal_checklist_items "
            "GROUP BY status",
        ),
        (
            "railora_sand_movements_by_kind",
            "SELECT ? AS metric, kind AS status, COUNT(*) AS n FROM sand_movements GROUP BY kind",
        ),
        (
            "railora_weather_notices_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM weather_notices GROUP BY status",
        ),
        (
            "railora_weather_drills_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM weather_drills GROUP BY status",
        ),
        (
            "railora_weather_equipment_by_result",
            "SELECT ? AS metric, result AS status, COUNT(*) AS n "
            "FROM weather_equipment_checks GROUP BY result",
        ),
        (
            "railora_crossings_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM level_crossings GROUP BY status",
        ),
        (
            "railora_crossing_events_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM crossing_events GROUP BY status",
        ),
        (
            "railora_crossing_proposals_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM crossing_proposals GROUP BY status",
        ),
        (
            "railora_lineside_remedial_by_status",
            "SELECT ? AS metric, remedial_status AS status, COUNT(*) AS n "
            "FROM lineside_inspections GROUP BY remedial_status",
        ),
        (
            "railora_trespass_reports_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM trespass_reports GROUP BY status",
        ),
        (
            "railora_safety_assessments_by_status",
            "SELECT ? AS metric, status, COUNT(*) AS n FROM safety_assessments GROUP BY status",
        ),
    )
    status_rows = store.fetchall(
        " UNION ALL ".join(query for _metric, query in status_tables) + " ORDER BY metric, status",
        tuple(metric for metric, _query in status_tables),
    )
    current = ""
    for row in status_rows:
        if row["metric"] != current:
            current = str(row["metric"])
            lines.append(f"# TYPE {current} gauge")
        lines.append(f'{current}{{status="{row["status"]}"}} {row["n"]}')
    return "\n".join(lines) + "\n"

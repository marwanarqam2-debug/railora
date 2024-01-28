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


# Every health warning count as (alias, scalar subquery) data: one
# query still fetches them all, and a new register adds a row here
# instead of lengthening a hand-concatenated SELECT. Each fragment
# binds the as-of day once per '?' it contains, in table order.
_WARNING_COUNTS: tuple[tuple[str, str], ...] = (
    ("open_incident_actions", "(SELECT COUNT(*) FROM incident_actions WHERE status = 'open') "),
    (
        "overdue_incident_actions",
        "(SELECT COUNT(*) FROM incident_actions WHERE status = 'open' AND due_date < ?) ",
    ),
    (
        "overdue_maintenance",
        "(SELECT COUNT(*) FROM maintenance_records WHERE status IN "
        "('scheduled', 'in_progress') AND due_date < ?) ",
    ),
    (
        "active_possessions",
        "(SELECT COUNT(*) FROM possessions WHERE status = 'active' AND possession_date = ?) ",
    ),
    (
        "overdue_rent_invoices",
        "(SELECT COUNT(*) FROM freight_invoices i WHERE i.status IN "
        "('issued', 'part_paid') AND i.due_on < ? AND EXISTS (SELECT 1 FROM freight_invoice_lines "
        "l WHERE l.invoice_id = i.id AND l.lease_id IS NOT NULL)) ",
    ),
    ("units_in_maintenance", "(SELECT COUNT(*) FROM stock_units WHERE status = 'maintenance') "),
    (
        "open_accessibility_outages",
        "(SELECT COUNT(*) FROM accessibility_outages WHERE status = 'open') ",
    ),
    (
        "expired_accessibility_audits",
        "(SELECT COUNT(*) FROM accessibility_audits WHERE status = 'active' AND expires_on < ?) ",
    ),
    (
        "assistance_compensation_due",
        "(SELECT COUNT(*) FROM assistance_bookings WHERE compensation_status = 'due') ",
    ),
    (
        "overdue_safety_actions",
        "(SELECT COUNT(*) FROM safety_actions WHERE status = 'open' AND due_on < ?) ",
    ),
    (
        "hazards_review_overdue",
        "(SELECT COUNT(*) FROM safety_hazards WHERE status <> 'closed' AND review_due_on < ?) ",
    ),
    (
        "high_residual_hazards",
        "(SELECT COUNT(*) FROM safety_hazards WHERE status <> 'closed' "
        "AND residual_likelihood * residual_severity >= 10) ",
    ),
    (
        "open_complaints",
        "(SELECT COUNT(*) FROM complaints WHERE status IN ('received', "
        "'triaged', 'investigating', 'reopened')) ",
    ),
    (
        "complaints_past_resolution_sla",
        "(SELECT COUNT(*) FROM complaints WHERE "
        "resolution_due_on < ? AND status IN "
        "('received', 'triaged', 'investigating', 'reopened')) ",
    ),
    ("untriaged_complaints", "(SELECT COUNT(*) FROM complaints WHERE status = 'received') "),
    (
        "overdue_asset_inspections",
        "(SELECT COUNT(*) FROM infrastructure_assets a WHERE a.status "
        "= 'active' AND COALESCE((SELECT MAX(i.inspected_on) FROM asset_inspections i WHERE "
        "i.asset_code = a.code), a.installed_on) < date(?, '-' || a.inspection_interval_days || ' "
        "days')) ",
    ),
    (
        "open_critical_asset_work_orders",
        "(SELECT COUNT(*) FROM asset_work_orders WHERE status "
        "IN ('open', 'planned') AND severity = 'critical') ",
    ),
    (
        "active_speed_restrictions",
        "(SELECT COUNT(*) FROM speed_restrictions WHERE status = "
        "'active' AND imposed_on <= ? AND expires_on >= ?) ",
    ),
    ("open_signal_failures", "(SELECT COUNT(*) FROM signal_failures WHERE status = 'open') "),
    (
        "open_critical_signal_failures",
        "(SELECT COUNT(*) FROM signal_failures WHERE status = 'open' AND severity = 'critical') ",
    ),
    (
        "overdue_signal_inspections",
        "(SELECT COUNT(*) FROM signals s WHERE s.status = 'active' "
        "AND COALESCE((SELECT MAX(i.inspected_on) FROM asset_inspections i WHERE i.asset_code = "
        "s.asset_code), s.last_inspected_on, s.installed_on) < date(?, '-' || "
        "s.inspection_interval_days || ' days')) ",
    ),
    (
        "active_degraded_authorisations",
        "(SELECT COUNT(*) FROM degraded_authorisations WHERE status = 'active' AND auth_date = ?) ",
    ),
    ("spads_on_day", "(SELECT COUNT(*) FROM spad_events WHERE occurred_on = ?) "),
    (
        "active_weather_restrictions",
        "(SELECT COUNT(*) FROM weather_restrictions WHERE status = "
        "'active' AND imposed_on <= ? AND expires_on >= ?) ",
    ),
    (
        "active_weather_closures",
        "(SELECT COUNT(*) FROM weather_restrictions WHERE status = "
        "'active' AND kind = 'closure' AND imposed_on <= ? AND expires_on >= ?) ",
    ),
    (
        "critical_weather_readings_on_day",
        "(SELECT COUNT(*) FROM weather_readings WHERE status = "
        "'active' AND severity = 'critical' AND valid_on = ?) ",
    ),
    (
        "treatment_runs_on_day",
        "(SELECT COUNT(*) FROM treatment_runs WHERE status IN ('planned', "
        "'authorised') AND run_on = ?) ",
    ),
    (
        "overdue_seasonal_checklist",
        "(SELECT COUNT(*) FROM seasonal_checklist_items WHERE status = 'open' AND due_on < ?) ",
    ),
    (
        "active_seasonal_activations",
        "(SELECT COUNT(*) FROM seasonal_activations WHERE status = 'active') ",
    ),
    (
        "sand_stores_below_reorder",
        "(SELECT COUNT(*) FROM sand_stores s WHERE COALESCE((SELECT "
        "SUM(quantity_kg) FROM sand_movements m WHERE m.station_code = s.station_code), 0) <= "
        "s.reorder_kg) ",
    ),
    (
        "published_weather_notices",
        "(SELECT COUNT(*) FROM weather_notices WHERE status = "
        "'published' AND valid_from <= ? AND valid_to >= ?) ",
    ),
    (
        "draft_weather_notices",
        "(SELECT COUNT(*) FROM weather_notices WHERE status = 'draft' AND "
        "valid_from <= ? AND valid_to >= ?) ",
    ),
    (
        "overdue_weather_drills",
        "(SELECT COUNT(*) FROM weather_drills WHERE status = 'scheduled' AND scheduled_on < ?) ",
    ),
    (
        "failed_weather_equipment",
        "(SELECT COUNT(*) FROM weather_equipment_checks c WHERE "
        "c.result = 'fail' AND c.checked_on <= ? AND c.expires_on >= ? AND NOT EXISTS (SELECT 1 "
        "FROM weather_equipment_checks later WHERE later.unit_code = c.unit_code AND later.kind = "
        "c.kind AND later.checked_on > c.checked_on)) ",
    ),
    ("open_crossing_events", "(SELECT COUNT(*) FROM crossing_events WHERE status = 'open') "),
    (
        "open_critical_crossing_events",
        "(SELECT COUNT(*) FROM crossing_events WHERE status = 'open' AND severity = 'critical') ",
    ),
    ("degraded_crossings", "(SELECT COUNT(*) FROM level_crossings WHERE status = 'degraded') "),
    (
        "overdue_crossing_inspections",
        "(SELECT COUNT(*) FROM level_crossings c WHERE c.status != "
        "'closed' AND COALESCE((SELECT MAX(i.inspected_on) FROM asset_inspections i WHERE "
        "i.asset_code = c.asset_code), c.last_inspected_on, c.installed_on) < date(?, '-' || "
        "c.inspection_interval_days || ' days')) ",
    ),
    (
        "overdue_lineside_remedial",
        "(SELECT COUNT(*) FROM lineside_inspections WHERE "
        "remedial_status = 'open' AND remedial_due_on < ?) ",
    ),
    (
        "obstructed_crossing_sighting",
        "(SELECT COUNT(*) FROM lineside_inspections WHERE "
        "sighting_obstructed = 1 AND remedial_status = 'open') ",
    ),
    ("open_trespass_reports", "(SELECT COUNT(*) FROM trespass_reports WHERE status = 'open') "),
    (
        "unassessed_crossings",
        "(SELECT COUNT(*) FROM level_crossings c WHERE c.status != "
        "'closed' AND NOT EXISTS (SELECT 1 FROM crossing_assessments a WHERE a.crossing_code = "
        "c.code)) ",
    ),
    (
        "crossing_reviews_overdue",
        "(SELECT COUNT(*) FROM crossing_assessments a WHERE "
        "a.next_review_on < ? AND a.id = (SELECT MAX(later.id) FROM crossing_assessments later "
        "WHERE later.crossing_code = a.crossing_code)) ",
    ),
    (
        "open_vulnerable_cases",
        "(SELECT COUNT(*) FROM vulnerable_cases WHERE status IN "
        "('reported', 'searching', 'escalated')) ",
    ),
    (
        "escalated_vulnerable_cases",
        "(SELECT COUNT(*) FROM vulnerable_cases WHERE status = 'escalated') ",
    ),
    ("open_gateline_failures", "(SELECT COUNT(*) FROM gateline_failures WHERE status = 'open') "),
    (
        "crowd_risk_gate_failures",
        "(SELECT COUNT(*) FROM gateline_failures WHERE status = 'open' "
        "AND kind IN ('stuck_closed', 'power_loss') AND passengers_affected > 0 AND "
        "manual_gate_opened = 0) ",
    ),
    ("active_crowd_controls", "(SELECT COUNT(*) FROM crowd_controls WHERE status = 'active') "),
    (
        "critical_crowd_counts_on_day",
        "(SELECT COUNT(*) FROM crowd_counts WHERE counted_on = ? AND headcount > capacity) ",
    ),
    ("held_dispatches", "(SELECT COUNT(*) FROM platform_dispatches WHERE status = 'held') "),
    (
        "overdue_cleaning_remedial",
        "(SELECT COUNT(*) FROM cleaning_inspections WHERE "
        "remedial_status = 'open' AND remedial_due_on < ?) ",
    ),
    (
        "uncorrected_information",
        "(SELECT COUNT(*) FROM information_checks WHERE accurate = 0 AND corrected_min IS NULL) ",
    ),
    (
        "stations_drill_overdue",
        "(SELECT COUNT(*) FROM stations s WHERE NOT EXISTS (SELECT 1 "
        "FROM evacuation_drills d WHERE d.station_code = s.code AND d.kind = 'drill' AND d.status "
        "= 'completed' AND d.next_due_on >= ?)) ",
    ),
    (
        "absent_station_shifts_on_day",
        "(SELECT COUNT(*) FROM station_shifts WHERE shift_date = ? AND status = 'absent') ",
    ),
    ("closed_structures", "(SELECT COUNT(*) FROM structures WHERE status = 'closed') "),
    ("restricted_structures", "(SELECT COUNT(*) FROM structures WHERE status = 'restricted') "),
    (
        "poor_condition_structures",
        "(SELECT COUNT(*) FROM structures WHERE status <> 'retired' "
        "AND condition_grade IN ('poor', 'critical')) ",
    ),
    (
        "structures_never_examined",
        "(SELECT COUNT(*) FROM structures st WHERE st.status <> "
        "'retired' AND NOT EXISTS (SELECT 1 FROM structure_inspections i WHERE i.structure_code = "
        "st.code)) ",
    ),
    (
        "open_structure_defects",
        "(SELECT COUNT(*) FROM structure_defects WHERE status <> 'closed') ",
    ),
    (
        "grade_4_plus_structure_defects",
        "(SELECT COUNT(*) FROM structure_defects WHERE status <> 'closed' AND grade >= 4) ",
    ),
    (
        "overdue_structure_defects",
        "(SELECT COUNT(*) FROM structure_defects WHERE status <> "
        "'closed' AND remedial_due_on < ?) ",
    ),
    (
        "live_structure_restrictions",
        "(SELECT COUNT(*) FROM structure_restrictions WHERE status "
        "= 'active' AND imposed_on <= ? AND expires_on >= ?) ",
    ),
    (
        "structure_closures_in_force",
        "(SELECT COUNT(*) FROM structure_restrictions WHERE status "
        "= 'active' AND kind = 'closure' AND imposed_on <= ? AND expires_on >= ?) ",
    ),
    ("failed_tunnel_systems", "(SELECT COUNT(*) FROM tunnel_systems WHERE status = 'failed') "),
    (
        "overdue_tunnel_system_tests",
        "(SELECT COUNT(*) FROM tunnel_systems WHERE "
        "date(COALESCE(last_tested_on, installed_on), '+' || test_interval_days || ' days') < ?) ",
    ),
    ("open_bridge_strikes", "(SELECT COUNT(*) FROM bridge_strikes WHERE status <> 'closed') "),
    (
        "structure_watches_in_force",
        "(SELECT COUNT(*) FROM structure_watches WHERE status = "
        "'active' AND starts_on <= ? AND ends_on >= ?) ",
    ),
    (
        "structure_watch_alarms",
        "(SELECT COUNT(*) FROM structure_watches WHERE status = 'active' "
        "AND starts_on <= ? AND ends_on >= ? AND river_level_mm IS NOT NULL AND threshold_mm IS "
        "NOT NULL AND river_level_mm >= threshold_mm) ",
    ),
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
    # One query for every warning count in the table above.
    query = "SELECT " + ", ".join(f"{fragment} AS {alias}" for alias, fragment in _WARNING_COUNTS)
    placeholders = sum(fragment.count("?") for _alias, fragment in _WARNING_COUNTS)
    warning_row = store.fetchone(query, (day.isoformat(),) * placeholders)
    warnings = dict(warning_row) if warning_row is not None else {}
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
    # Every by-status gauge in one query.
    # (metric, table, status column); names are literals from this
    # closed tuple and metric names travel as bound values.
    status_tables = (
        ("railora_services_by_status", "services", "status"),
        ("railora_incidents_by_status", "incidents", "status"),
        ("railora_incident_actions_by_status", "incident_actions", "status"),
        ("railora_maintenance_by_status", "maintenance_records", "status"),
        ("railora_consignments_by_status", "consignments", "status"),
        ("railora_freight_flows_by_status", "freight_flows", "status"),
        ("railora_tickets_by_status", "tickets", "status"),
        ("railora_possessions_by_status", "possessions", "status"),
        ("railora_retail_leases_by_status", "retail_leases", "status"),
        ("railora_retail_units_by_status", "retail_units", "status"),
        ("railora_units_by_status", "stock_units", "status"),
        ("railora_accessibility_outages_by_status", "accessibility_outages", "status"),
        ("railora_accessibility_audits_by_status", "accessibility_audits", "status"),
        ("railora_assistance_by_status", "assistance_bookings", "status"),
        ("railora_safety_hazards_by_status", "safety_hazards", "status"),
        ("railora_safety_actions_by_status", "safety_actions", "status"),
        ("railora_complaints_by_status", "complaints", "status"),
        ("railora_asset_work_orders_by_status", "asset_work_orders", "status"),
        ("railora_speed_restrictions_by_status", "speed_restrictions", "status"),
        ("railora_signals_by_status", "signals", "status"),
        ("railora_signal_failures_by_status", "signal_failures", "status"),
        ("railora_interlocking_routes_by_status", "interlocking_routes", "status"),
        ("railora_degraded_authorisations_by_status", "degraded_authorisations", "status"),
        ("railora_weather_readings_by_status", "weather_readings", "status"),
        ("railora_weather_restrictions_by_status", "weather_restrictions", "status"),
        ("railora_treatment_runs_by_status", "treatment_runs", "status"),
        ("railora_seasonal_plans_by_status", "seasonal_plans", "status"),
        ("railora_seasonal_activations_by_status", "seasonal_activations", "status"),
        ("railora_seasonal_checklist_by_status", "seasonal_checklist_items", "status"),
        ("railora_sand_movements_by_kind", "sand_movements", "kind"),
        ("railora_weather_notices_by_status", "weather_notices", "status"),
        ("railora_weather_drills_by_status", "weather_drills", "status"),
        ("railora_weather_equipment_by_result", "weather_equipment_checks", "result"),
        ("railora_crossings_by_status", "level_crossings", "status"),
        ("railora_crossing_events_by_status", "crossing_events", "status"),
        ("railora_crossing_proposals_by_status", "crossing_proposals", "status"),
        ("railora_lineside_remedial_by_status", "lineside_inspections", "remedial_status"),
        ("railora_trespass_reports_by_status", "trespass_reports", "status"),
        ("railora_safety_assessments_by_status", "safety_assessments", "status"),
        ("railora_station_shifts_by_status", "station_shifts", "status"),
        ("railora_dispatches_by_status", "platform_dispatches", "status"),
        ("railora_crowd_controls_by_status", "crowd_controls", "status"),
        ("railora_evacuation_drills_by_status", "evacuation_drills", "status"),
        ("railora_vulnerable_cases_by_status", "vulnerable_cases", "status"),
        ("railora_cleaning_remedial_by_status", "cleaning_inspections", "remedial_status"),
        ("railora_gateline_failures_by_status", "gateline_failures", "status"),
        ("railora_information_checks_by_accuracy", "information_checks", "accurate"),
        ("railora_structures_by_status", "structures", "status"),
        ("railora_structures_by_kind", "structures", "kind"),
        ("railora_structure_defects_by_status", "structure_defects", "status"),
        ("railora_structure_works_by_status", "structure_works", "status"),
        ("railora_tunnel_systems_by_status", "tunnel_systems", "status"),
        ("railora_bridge_strikes_by_status", "bridge_strikes", "status"),
        ("railora_structure_watches_by_status", "structure_watches", "status"),
        ("railora_structure_restrictions_by_status", "structure_restrictions", "status"),
    )
    template = "SELECT ? AS metric, COLUMN AS status, COUNT(*) AS n FROM TABLE GROUP BY COLUMN"
    status_rows = store.fetchall(
        " UNION ALL ".join(
            template.replace("TABLE", table).replace("COLUMN", column)
            for _metric, table, column in status_tables
        )
        + " ORDER BY metric, status",
        tuple(metric for metric, _table, _column in status_tables),
    )
    current = ""
    for row in status_rows:
        if row["metric"] != current:
            current = str(row["metric"])
            lines.append(f"# TYPE {current} gauge")
        lines.append(f'{current}{{status="{row["status"]}"}} {row["n"]}')
    return "\n".join(lines) + "\n"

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
from datetime import datetime, timezone

from railora import __version__, reports, values
from railora.observability_metrics import metrics_text as metrics_text
from railora.store import Store
from railora.values import date_or_today

LOGGER_NAME = "railora"


class JsonFormatter(logging.Formatter):
    """One JSON object per log record, with stable field names."""

    def format(self, record: logging.LogRecord) -> str:
        payload: values.Report = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "service": "railora",
            "version": __version__,
            "message": record.getMessage(),
        }
        for field in ("command", "actor", "exit_status", "duration_ms", "error_code"):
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
def log_command(
    logger: logging.Logger, command: str, actor: str | None = None
) -> Iterator[dict[str, int | str]]:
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
                "actor": actor,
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
    ("feeders_offline", "(SELECT COUNT(*) FROM feeder_stations WHERE status = 'offline') "),
    ("feeders_degraded", "(SELECT COUNT(*) FROM feeder_stations WHERE status = 'degraded') "),
    (
        "isolated_electrical_sections",
        "(SELECT COUNT(*) FROM electrical_sections WHERE status = 'isolated') ",
    ),
    (
        "degraded_electrical_sections",
        "(SELECT COUNT(*) FROM electrical_sections WHERE status = 'degraded') ",
    ),
    (
        "poor_condition_electrical_sections",
        "(SELECT COUNT(*) FROM electrical_sections WHERE status <> 'retired' "
        "AND condition_grade IN ('poor', 'critical')) ",
    ),
    (
        "open_power_events",
        "(SELECT COUNT(*) FROM power_events WHERE status IN ('open', 'investigating')) ",
    ),
    (
        "critical_power_events",
        "(SELECT COUNT(*) FROM power_events WHERE status IN ('open', 'investigating') "
        "AND severity = 'critical') ",
    ),
    (
        "active_isolation_permits",
        "(SELECT COUNT(*) FROM isolation_permits WHERE status = 'active') ",
    ),
    (
        "electrified_sections_without_supply",
        "(SELECT COUNT(*) FROM sections s WHERE s.electrified = 1 AND NOT EXISTS "
        "(SELECT 1 FROM electrical_sections e WHERE e.section_id = s.id "
        "AND e.kind <> 'neutral' AND e.status IN ('energised', 'degraded'))) ",
    ),
    (
        "draft_diagrams_on_day",
        "(SELECT COUNT(*) FROM unit_diagrams WHERE status = 'draft' AND diagram_date = ?) ",
    ),
    (
        "contingency_diagrams_on_day",
        "(SELECT COUNT(*) FROM unit_diagrams WHERE kind = 'contingency' "
        "AND status IN ('draft', 'published') AND diagram_date = ?) ",
    ),
    (
        "open_short_formations",
        "(SELECT COUNT(*) FROM short_formations WHERE status = 'open') ",
    ),
    (
        "short_formations_without_notice",
        "(SELECT COUNT(*) FROM short_formations WHERE status <> 'closed' AND notice_issued = 0) ",
    ),
    (
        "planned_swaps_on_day",
        "(SELECT COUNT(*) FROM diagram_swaps w JOIN services s ON s.id = w.service_id "
        "WHERE w.status = 'planned' AND s.service_date = ?) ",
    ),
    (
        "maintenance_windows_covering_day",
        "(SELECT COUNT(*) FROM maintenance_windows WHERE status IN "
        "('planned', 'booked', 'in_progress') AND starts_on <= ? AND ends_on >= ?) ",
    ),
    (
        "pantograph_units_failed",
        "(SELECT COUNT(*) FROM stock_units u WHERE u.collector_kind IN "
        "('pantograph', 'dual') AND EXISTS (SELECT 1 FROM pantograph_inspections p "
        "WHERE p.unit_id = u.id AND p.result = 'fail' AND p.inspected_on = "
        "(SELECT MAX(p2.inspected_on) FROM pantograph_inspections p2 "
        "WHERE p2.unit_id = u.id))) ",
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


def healthcheck(store: Store, *, on_date: str | None = None) -> values.Report:
    """Probe verdict for automation: ok only when integrity holds.

    ``health`` reports; ``healthcheck`` decides. It answers the
    same counts plus a checks list and ``partial: true`` whenever
    the database is degraded, so container and scheduler probes
    (the Docker HEALTHCHECK among them) exit non-zero on a bad
    database instead of parsing prose. Warning counts alone do
    not fail the probe: open work is operations, not ill health.
    """
    probe = health(store, on_date=on_date)
    warnings = probe["warnings"]
    warning_total = (
        sum(value for value in warnings.values() if isinstance(value, int))
        if isinstance(warnings, dict)
        else 0
    )
    checks = [
        {"check": "integrity", "ok": probe["integrity"] == "ok", "detail": probe["integrity"]},
        {
            "check": "schema",
            "ok": True,
            "detail": f"schema version {probe['schema_version']}",
        },
        {
            "check": "warnings",
            "ok": True,
            "detail": f"{warning_total} operational warnings as of {probe['as_of']}",
        },
    ]
    return {
        **probe,
        "checks": checks,
        "warning_total": warning_total,
        "partial": probe["status"] != "ok",
    }

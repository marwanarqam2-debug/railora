"""Prometheus metrics exposition, split from health and logging.

Headline gauges plus one by-status gauge per register, all derived
from the operational tables in two queries. Split from
:mod:`railora.observability` at the seam between answering "is it
well" and answering "how much of each", so neither file grows into
a god file; the name is re-exported there for existing callers.
"""

from __future__ import annotations

from railora import data_quality, reports
from railora.store import Store


def _finding_issues(finding: dict[str, object]) -> int:
    issues = finding["issues"]
    return issues if isinstance(issues, int) else 0


def _data_quality_lines(store: Store) -> list[str]:
    """Coherence gauges: issue totals by severity and by check.

    A scrape that only counts registers cannot tell a coherent
    database from a corrupted one of the same size, so the
    cross-register checks publish beside the by-status gauges.
    Both severities and every declared check family are stated
    even at zero: an alert on ``> 0`` must not go silent because
    the series vanished, and a family that stops reporting is
    itself visible as a missing series rather than a zero.
    """
    quality = data_quality.report(store)
    lines = [
        "# HELP railora_data_quality_issues Cross-register coherence findings.",
        "# TYPE railora_data_quality_issues gauge",
        f'railora_data_quality_issues{{severity="error"}} {quality["errors"]}',
        f'railora_data_quality_issues{{severity="warning"}} {quality["warnings"]}',
        "# HELP railora_data_quality_by_check Findings per check family.",
        "# TYPE railora_data_quality_by_check gauge",
    ]
    by_check = {family: 0 for family, _severity, _runner in data_quality.FAMILIES}
    by_check["foreign_key"] = 0
    findings = quality["findings"]
    if isinstance(findings, list):
        for finding in findings:
            if isinstance(finding, dict):
                check = str(finding["check"])
                by_check[check] = by_check.get(check, 0) + _finding_issues(finding)
    for check in sorted(by_check):
        lines.append(
            f'railora_data_quality_by_check{{check="{check}"}} {by_check[check]}'
        )
    lines.append("# HELP railora_tables_scanned Registers covered by coherence checks.")
    lines.append("# TYPE railora_tables_scanned gauge")
    lines.append(f"railora_tables_scanned {quality['tables_scanned']}")
    return lines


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
        (
            "railora_degraded_authorisations_by_status",
            "degraded_authorisations",
            "status",
        ),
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
        (
            "railora_lineside_remedial_by_status",
            "lineside_inspections",
            "remedial_status",
        ),
        ("railora_trespass_reports_by_status", "trespass_reports", "status"),
        ("railora_safety_assessments_by_status", "safety_assessments", "status"),
        ("railora_station_shifts_by_status", "station_shifts", "status"),
        ("railora_dispatches_by_status", "platform_dispatches", "status"),
        ("railora_crowd_controls_by_status", "crowd_controls", "status"),
        ("railora_evacuation_drills_by_status", "evacuation_drills", "status"),
        ("railora_vulnerable_cases_by_status", "vulnerable_cases", "status"),
        (
            "railora_cleaning_remedial_by_status",
            "cleaning_inspections",
            "remedial_status",
        ),
        ("railora_gateline_failures_by_status", "gateline_failures", "status"),
        ("railora_information_checks_by_accuracy", "information_checks", "accurate"),
        ("railora_structures_by_status", "structures", "status"),
        ("railora_structures_by_kind", "structures", "kind"),
        ("railora_structure_defects_by_status", "structure_defects", "status"),
        ("railora_structure_works_by_status", "structure_works", "status"),
        ("railora_tunnel_systems_by_status", "tunnel_systems", "status"),
        ("railora_bridge_strikes_by_status", "bridge_strikes", "status"),
        ("railora_structure_watches_by_status", "structure_watches", "status"),
        (
            "railora_structure_restrictions_by_status",
            "structure_restrictions",
            "status",
        ),
        ("railora_feeders_by_status", "feeder_stations", "status"),
        ("railora_electrical_sections_by_status", "electrical_sections", "status"),
        ("railora_electrical_sections_by_kind", "electrical_sections", "kind"),
        ("railora_isolation_permits_by_status", "isolation_permits", "status"),
        ("railora_power_events_by_status", "power_events", "status"),
        ("railora_power_events_by_kind", "power_events", "kind"),
        (
            "railora_pantograph_inspections_by_result",
            "pantograph_inspections",
            "result",
        ),
        ("railora_diagrams_by_status", "unit_diagrams", "status"),
        ("railora_diagrams_by_kind", "unit_diagrams", "kind"),
        ("railora_diagram_legs_by_kind", "diagram_legs", "leg_kind"),
        ("railora_maintenance_windows_by_status", "maintenance_windows", "status"),
        ("railora_diagram_swaps_by_status", "diagram_swaps", "status"),
        ("railora_short_formations_by_status", "short_formations", "status"),
        ("railora_running_records_by_status", "running_records", "status"),
        ("railora_running_records_by_reason", "running_records", "reason"),
        ("railora_running_records_by_source", "running_records", "source"),
        ("railora_predictions_by_status", "predictions", "status"),
        ("railora_predictions_by_basis", "predictions", "basis"),
        ("railora_passenger_notices_by_status", "passenger_notices", "status"),
        ("railora_passenger_notices_by_channel", "passenger_notices", "channel"),
        ("railora_feed_publications_by_status", "feed_publications", "status"),
        ("railora_feed_publications_by_kind", "feed_publications", "feed_kind"),
        ("railora_regimes_by_status", "performance_regimes", "status"),
        ("railora_regimes_by_scope", "performance_regimes", "scope_kind"),
        ("railora_attributions_by_status", "delay_attributions", "status"),
        (
            "railora_attributions_by_responsibility",
            "delay_attributions",
            "responsibility",
        ),
        ("railora_attributions_by_cause", "delay_attributions", "cause"),
        ("railora_improvement_plans_by_status", "improvement_plans", "status"),
        ("railora_improvement_actions_by_status", "improvement_actions", "status"),
        ("railora_regulatory_packs_by_status", "regulatory_packs", "status"),
        ("railora_fatigue_reports_by_status", "fatigue_reports", "status"),
        ("railora_fatigue_reports_by_severity", "fatigue_reports", "severity"),
        ("railora_fatigue_mitigations_by_status", "fatigue_mitigations", "status"),
        ("railora_welfare_checks_by_status", "welfare_checks", "status"),
        ("railora_welfare_checks_by_kind", "welfare_checks", "kind"),
        ("railora_support_cases_by_status", "crew_support_cases", "status"),
        ("railora_support_cases_by_trigger", "crew_support_cases", "trigger_kind"),
        ("railora_competence_by_status", "competence_assessments", "status"),
        ("railora_competence_by_result", "competence_assessments", "result"),
        ("railora_competence_by_kind", "competence_assessments", "kind"),
        ("railora_wagons_by_type", "wagon_profiles", "wagon_type"),
        ("railora_wagons_by_brake", "wagon_profiles", "brake_system"),
        ("railora_wagon_inspections_by_result", "wagon_inspections", "result"),
        ("railora_wagon_defects_by_status", "wagon_defects", "status"),
        ("railora_wagon_defects_by_severity", "wagon_defects", "severity"),
        ("railora_wagon_detentions_by_status", "wagon_detentions", "status"),
        ("railora_wagon_assignments_by_status", "wagon_assignments", "status"),
        ("railora_wagon_assignments_by_load_state", "wagon_assignments", "load_state"),
        ("railora_terminal_slots_by_status", "terminal_handling_slots", "status"),
        ("railora_terminal_slots_by_kind", "terminal_handling_slots", "kind"),
        ("railora_slot_bookings_by_status", "terminal_slot_bookings", "status"),
        ("railora_shunt_jobs_by_status", "terminal_shunt_jobs", "status"),
        ("railora_demurrage_by_status", "demurrage_assessments", "status"),
        ("railora_dg_rules_by_status", "dg_segregation_rules", "status"),
        ("railora_service_levels_by_status", "freight_service_levels", "status"),
        ("railora_sla_assessments_by_status", "freight_sla_assessments", "status"),
        ("railora_capital_programmes_by_status", "capital_programmes", "status"),
        ("railora_programme_years_by_status", "programme_years", "status"),
        ("railora_funding_tranches_by_status", "funding_tranches", "status"),
        ("railora_funding_tranches_by_source", "funding_tranches", "source"),
        ("railora_renewal_candidates_by_status", "renewal_candidates", "status"),
        ("railora_renewal_candidates_by_reason", "renewal_candidates", "reason"),
        (
            "railora_candidate_assessments_by_verdict",
            "candidate_assessments",
            "verdict",
        ),
        ("railora_capital_allocations_by_status", "capital_allocations", "status"),
        ("railora_renewal_links_by_status", "renewal_possession_links", "status"),
        ("railora_capital_spend_by_status", "capital_spend", "status"),
        ("railora_capital_spend_by_kind", "capital_spend", "kind"),
        ("railora_fare_catalogue_by_status", "fare_catalogue", "status"),
        ("railora_fare_catalogue_by_channel", "fare_catalogue", "channel"),
        ("railora_refund_policies_by_status", "refund_policies", "status"),
        ("railora_pricing_rules_by_status", "pricing_rules", "status"),
        ("railora_pricing_rules_by_kind", "pricing_rules", "kind"),
        ("railora_advance_quotas_by_status", "advance_quotas", "status"),
        ("railora_corporate_accounts_by_status", "corporate_accounts", "status"),
        ("railora_corporate_charges_by_status", "corporate_charges", "status"),
        ("railora_revenue_operators_by_status", "revenue_operators", "status"),
        ("railora_allocation_agreements_by_status", "allocation_agreements", "status"),
        ("railora_allocation_runs_by_status", "allocation_runs", "status"),
        ("railora_revenue_forecasts_by_status", "revenue_forecasts", "status"),
        ("railora_revenue_forecasts_by_basis", "revenue_forecasts", "basis"),
        ("railora_evasion_surveys_by_status", "evasion_surveys", "status"),
        ("railora_capacity_profiles_by_status", "capacity_profiles", "status"),
        ("railora_capacity_profiles_by_period", "capacity_profiles", "period_kind"),
        ("railora_path_requests_by_status", "path_requests", "status"),
        ("railora_path_requests_by_kind", "path_requests", "kind"),
        ("railora_capacity_allocations_by_status", "capacity_allocations", "status"),
        ("railora_enhancement_proposals_by_status", "enhancement_proposals", "status"),
        ("railora_enhancement_proposals_by_kind", "enhancement_proposals", "kind"),
        ("railora_engineering_access_by_status", "engineering_access", "status"),
        (
            "railora_robustness_assessments_by_status",
            "robustness_assessments",
            "status",
        ),
        (
            "railora_robustness_assessments_by_rating",
            "robustness_assessments",
            "rating",
        ),
    )
    template = (
        "SELECT ? AS metric, COLUMN AS status, COUNT(*) AS n FROM TABLE GROUP BY COLUMN"
    )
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
    lines.extend(_data_quality_lines(store))
    return "\n".join(lines) + "\n"

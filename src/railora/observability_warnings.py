"""Health warning counts: every register's actionable backlog.

Split from :mod:`railora.observability` (which owns logging, the
health verdict and the probe) because the warning table is data,
not behaviour: each row is an alias and a scalar subquery, one
query fetches them all, and a new register adds a row here
instead of lengthening a hand-concatenated SELECT. Each fragment
binds the as-of day once per ``?`` it contains, in table order.
"""

from __future__ import annotations

WARNING_COUNTS: tuple[tuple[str, str], ...] = (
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
    (
        "late_running_records_on_day",
        "(SELECT COUNT(*) FROM running_records r JOIN services s "
        "ON s.id = r.service_id WHERE r.status = 'live' "
        "AND r.delay_min >= 5 AND s.service_date = ?) ",
    ),
    ("draft_passenger_notices", "(SELECT COUNT(*) FROM passenger_notices WHERE status = 'draft') "),
    (
        "published_passenger_notices_on_day",
        "(SELECT COUNT(*) FROM passenger_notices WHERE status = 'published' AND valid_on = ?) ",
    ),
    (
        "live_disruptions_without_passenger_notice",
        "(SELECT COUNT(*) FROM disruptions d "
        "WHERE d.status IN ('declared', 'active') AND d.declared_on <= ? "
        "AND NOT EXISTS (SELECT 1 FROM passenger_notices n "
        "WHERE n.disruption_id = d.id AND n.status = 'published')) ",
    ),
    (
        "cancelled_services_without_notice_on_day",
        "(SELECT COUNT(*) FROM services s WHERE s.status = 'cancelled' "
        "AND s.service_date = ? AND NOT EXISTS "
        "(SELECT 1 FROM passenger_notices n WHERE n.service_id = s.id "
        "AND n.status = 'published')) ",
    ),
    (
        "failed_feed_publications_on_day",
        "(SELECT COUNT(*) FROM feed_publications WHERE status = 'failed' AND feed_date = ?) ",
    ),
    (
        "feed_publications_on_day",
        "(SELECT COUNT(*) FROM feed_publications WHERE status = 'published' AND feed_date = ?) ",
    ),
    (
        "active_performance_regimes",
        "(SELECT COUNT(*) FROM performance_regimes WHERE status = 'active' "
        "AND period_from <= ? AND period_to >= ?) ",
    ),
    (
        "disputed_attributions",
        "(SELECT COUNT(*) FROM delay_attributions WHERE status = 'disputed') ",
    ),
    (
        "proposed_attributions",
        "(SELECT COUNT(*) FROM delay_attributions WHERE status = 'proposed') ",
    ),
    (
        "unattributed_late_records_on_day",
        "(SELECT COUNT(*) FROM running_records r JOIN services s "
        "ON s.id = r.service_id WHERE r.status = 'live' AND r.delay_min >= 5 "
        "AND s.service_date = ? AND NOT EXISTS (SELECT 1 FROM delay_attributions a "
        "WHERE a.running_record_id = r.id AND a.status <> 'withdrawn')) ",
    ),
    (
        "overdue_improvement_plans",
        "(SELECT COUNT(*) FROM improvement_plans WHERE status = 'active' AND due_on < ?) ",
    ),
    (
        "overdue_improvement_actions",
        "(SELECT COUNT(*) FROM improvement_actions WHERE status IN "
        "('open', 'in_progress') AND due_on < ?) ",
    ),
    (
        "draft_regulatory_packs",
        "(SELECT COUNT(*) FROM regulatory_packs WHERE status = 'draft') ",
    ),
    (
        "returned_regulatory_packs",
        "(SELECT COUNT(*) FROM regulatory_packs WHERE status = 'returned') ",
    ),
    (
        "untriaged_fatigue_reports",
        "(SELECT COUNT(*) FROM fatigue_reports WHERE status = 'reported') ",
    ),
    (
        "untriaged_severe_fatigue_reports",
        "(SELECT COUNT(*) FROM fatigue_reports WHERE status = 'reported' "
        "AND severity IN ('high', 'critical')) ",
    ),
    (
        "overdue_fatigue_mitigations",
        "(SELECT COUNT(*) FROM fatigue_mitigations WHERE status IN "
        "('open', 'in_progress') AND due_on < ?) ",
    ),
    (
        "overdue_welfare_checks",
        "(SELECT COUNT(*) FROM welfare_checks WHERE status = 'scheduled' AND due_on < ?) ",
    ),
    (
        "open_support_cases",
        "(SELECT COUNT(*) FROM crew_support_cases WHERE status <> 'closed') ",
    ),
    (
        "not_yet_competent_assessments",
        "(SELECT COUNT(*) FROM competence_assessments WHERE status = 'live' "
        "AND result = 'not_yet_competent') ",
    ),
    (
        "expired_competence_assessments",
        "(SELECT COUNT(*) FROM competence_assessments WHERE status = 'live' "
        "AND result <> 'not_yet_competent' AND valid_until < ?) ",
    ),
    (
        "medical_certificates_expiring_30",
        "(SELECT COUNT(*) FROM crew_certifications WHERE kind = 'medical' "
        "AND status = 'live' AND expires_on >= ? "
        "AND expires_on <= date(?, '+30 days')) ",
    ),
    (
        "detained_wagons",
        "(SELECT COUNT(*) FROM wagon_detentions WHERE status = 'detained') ",
    ),
    (
        "open_critical_wagon_defects",
        "(SELECT COUNT(*) FROM wagon_defects WHERE severity = 'critical' "
        "AND status IN ('open', 'repairing', 'deferred')) ",
    ),
    (
        "overdue_wagon_defects",
        "(SELECT COUNT(*) FROM wagon_defects "
        "WHERE status IN ('open', 'repairing', 'deferred') AND due_on < ?) ",
    ),
    (
        "wagons_inspection_overdue",
        "(SELECT COUNT(*) FROM wagon_profiles p WHERE NOT EXISTS "
        "(SELECT 1 FROM wagon_inspections i WHERE i.unit_id = p.unit_id "
        "AND i.result <> 'fail' AND i.next_due_on >= ?)) ",
    ),
    (
        "unprofiled_wagons",
        "(SELECT COUNT(*) FROM stock_units u WHERE u.kind = 'wagon' "
        "AND NOT EXISTS (SELECT 1 FROM wagon_profiles p "
        "WHERE p.unit_id = u.id)) ",
    ),
    (
        "live_wagon_assignments",
        "(SELECT COUNT(*) FROM wagon_assignments WHERE status IN "
        "('planned', 'loaded', 'in_transit', 'arrived', 'unloading')) ",
    ),
    (
        "unauthorised_shunt_jobs",
        "(SELECT COUNT(*) FROM terminal_shunt_jobs WHERE status = 'planned' AND planned_on <= ?) ",
    ),
    (
        "demurrage_outstanding",
        "(SELECT COUNT(*) FROM demurrage_assessments WHERE status IN ('assessed', 'disputed')) ",
    ),
    (
        "sla_assessments_outstanding",
        "(SELECT COUNT(*) FROM freight_sla_assessments "
        "WHERE status IN ('assessed', 'acknowledged', 'disputed')) ",
    ),
    (
        "unassessed_renewal_candidates",
        "(SELECT COUNT(*) FROM renewal_candidates c "
        "WHERE c.status IN ('proposed', 'deferred') AND NOT EXISTS "
        "(SELECT 1 FROM candidate_assessments s WHERE s.candidate_id = c.id)) ",
    ),
    (
        "deferred_renewals",
        "(SELECT COUNT(*) FROM renewal_candidates WHERE status = 'deferred') ",
    ),
    (
        "approved_renewals_unfunded",
        "(SELECT COUNT(*) FROM renewal_candidates c WHERE c.status = 'approved' "
        "AND NOT EXISTS (SELECT 1 FROM capital_allocations a "
        "WHERE a.candidate_id = c.id AND a.status IN ('allocated', 'spent'))) ",
    ),
    (
        "renewal_target_years_passed",
        "(SELECT COUNT(*) FROM renewal_candidates "
        "WHERE status IN ('proposed', 'approved', 'deferred') "
        "AND target_year < CAST(substr(?, 1, 4) AS INTEGER)) ",
    ),
    (
        "pledged_tranches_expiring_90d",
        "(SELECT COUNT(*) FROM funding_tranches WHERE status = 'pledged' "
        "AND expires_on IS NOT NULL AND expires_on >= ? "
        "AND expires_on <= date(?, '+90 days')) ",
    ),
    (
        "capital_spend_unapproved",
        "(SELECT COUNT(*) FROM capital_spend WHERE status = 'recorded') ",
    ),
    (
        "assets_past_life",
        "(SELECT COUNT(*) FROM infrastructure_assets "
        "WHERE status = 'active' AND date(COALESCE(last_renewed_on, installed_on), "
        "'+' || expected_life_years || ' years') < ?) ",
    ),
)

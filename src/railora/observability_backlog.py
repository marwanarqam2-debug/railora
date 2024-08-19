"""Health warning counts, second half: welfare to capital.

Split from :mod:`railora.observability_warnings` so the warning
table -- data, not behaviour -- stays readable as registers are
added. Order is preserved by concatenation in the parent module;
each fragment binds the as-of day once per ``?`` it contains.
"""

from __future__ import annotations

BACKLOG_COUNTS: tuple[tuple[str, str], ...] = (
    (
        "detained_wagons",
        "(SELECT COUNT(*) FROM wagon_detentions WHERE status = 'detained') ",
    ),
    (
        "open_critical_wagon_defects",
        (
            "(SELECT COUNT(*) FROM wagon_defects WHERE severity = 'critical' "
            "AND status IN ('open', 'repairing', 'deferred')) "
        ),
    ),
    (
        "overdue_wagon_defects",
        (
            "(SELECT COUNT(*) FROM wagon_defects "
            "WHERE status IN ('open', 'repairing', 'deferred') AND due_on < ?) "
        ),
    ),
    (
        "wagons_inspection_overdue",
        (
            "(SELECT COUNT(*) FROM wagon_profiles p WHERE NOT EXISTS "
            "(SELECT 1 FROM wagon_inspections i WHERE i.unit_id = p.unit_id "
            "AND i.result <> 'fail' AND i.next_due_on >= ?)) "
        ),
    ),
    (
        "unprofiled_wagons",
        (
            "(SELECT COUNT(*) FROM stock_units u WHERE u.kind = 'wagon' "
            "AND NOT EXISTS (SELECT 1 FROM wagon_profiles p "
            "WHERE p.unit_id = u.id)) "
        ),
    ),
    (
        "live_wagon_assignments",
        (
            "(SELECT COUNT(*) FROM wagon_assignments WHERE status IN "
            "('planned', 'loaded', 'in_transit', 'arrived', 'unloading')) "
        ),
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
        (
            "(SELECT COUNT(*) FROM freight_sla_assessments "
            "WHERE status IN ('assessed', 'acknowledged', 'disputed')) "
        ),
    ),
    (
        "unassessed_renewal_candidates",
        (
            "(SELECT COUNT(*) FROM renewal_candidates c "
            "WHERE c.status IN ('proposed', 'deferred') AND NOT EXISTS "
            "(SELECT 1 FROM candidate_assessments s WHERE s.candidate_id = c.id)) "
        ),
    ),
    (
        "deferred_renewals",
        "(SELECT COUNT(*) FROM renewal_candidates WHERE status = 'deferred') ",
    ),
    (
        "approved_renewals_unfunded",
        (
            "(SELECT COUNT(*) FROM renewal_candidates c WHERE c.status = 'approved' "
            "AND NOT EXISTS (SELECT 1 FROM capital_allocations a "
            "WHERE a.candidate_id = c.id AND a.status IN ('allocated', 'spent'))) "
        ),
    ),
    (
        "renewal_target_years_passed",
        (
            "(SELECT COUNT(*) FROM renewal_candidates "
            "WHERE status IN ('proposed', 'approved', 'deferred') "
            "AND target_year < CAST(substr(?, 1, 4) AS INTEGER)) "
        ),
    ),
    (
        "pledged_tranches_expiring_90d",
        (
            "(SELECT COUNT(*) FROM funding_tranches WHERE status = 'pledged' "
            "AND expires_on IS NOT NULL AND expires_on >= ? "
            "AND expires_on <= date(?, '+90 days')) "
        ),
    ),
    (
        "capital_spend_unapproved",
        "(SELECT COUNT(*) FROM capital_spend WHERE status = 'recorded') ",
    ),
    (
        "catalogue_entries_expiring_30d",
        (
            "(SELECT COUNT(*) FROM fare_catalogue WHERE status = 'active' "
            "AND valid_to >= ? AND valid_to <= date(?, '+30 days')) "
        ),
    ),
    (
        "draft_pricing_rules",
        "(SELECT COUNT(*) FROM pricing_rules WHERE status = 'draft') ",
    ),
    (
        "corporate_charges_pending",
        "(SELECT COUNT(*) FROM corporate_charges WHERE status = 'pending') ",
    ),
    (
        "corporate_accounts_suspended_exposed",
        (
            "(SELECT COUNT(*) FROM corporate_accounts a WHERE a.status = 'suspended' "
            "AND EXISTS (SELECT 1 FROM corporate_charges ch "
            "WHERE ch.account_code = a.code AND ch.status IN ('pending', 'invoiced'))) "
        ),
    ),
    (
        "allocation_runs_unapproved",
        "(SELECT COUNT(*) FROM allocation_runs WHERE status = 'draft') ",
    ),
    (
        "allocation_runs_unsettled",
        "(SELECT COUNT(*) FROM allocation_runs WHERE status = 'approved') ",
    ),
    (
        "evasion_surveys_unaccepted",
        "(SELECT COUNT(*) FROM evasion_surveys WHERE status = 'recorded') ",
    ),
    (
        "conflicted_path_requests",
        "(SELECT COUNT(*) FROM path_requests WHERE status = 'conflicted') ",
    ),
    (
        "open_path_requests",
        (
            "(SELECT COUNT(*) FROM path_requests "
            "WHERE status IN ('submitted', 'conflicted') AND travel_date >= ?) "
        ),
    ),
    (
        "draft_capacity_allocations",
        "(SELECT COUNT(*) FROM capacity_allocations WHERE status = 'draft') ",
    ),
    (
        "unappraised_enhancement_proposals",
        "(SELECT COUNT(*) FROM enhancement_proposals WHERE status = 'proposed') ",
    ),
    (
        "unapproved_engineering_access",
        "(SELECT COUNT(*) FROM engineering_access WHERE status = 'proposed' AND access_date >= ?) ",
    ),
    (
        "fragile_robustness_assessments",
        (
            "(SELECT COUNT(*) FROM robustness_assessments "
            "WHERE status = 'accepted' AND rating = 'fragile') "
        ),
    ),
    (
        "capacity_profiles_expiring_30d",
        (
            "(SELECT COUNT(*) FROM capacity_profiles WHERE status = 'active' "
            "AND valid_to >= ? AND valid_to <= date(?, '+30 days')) "
        ),
    ),
    (
        "assets_past_life",
        (
            "(SELECT COUNT(*) FROM infrastructure_assets "
            "WHERE status = 'active' AND date(COALESCE(last_renewed_on, installed_on), "
            "'+' || expected_life_years || ' years') < ?) "
        ),
    ),
)

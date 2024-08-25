"""Revenue handbook, audit shelf: tracing figures to their acts.

Every revenue mutation audits in its own transaction; this
shelf states how to trace a price, refund, charge, share or
settlement back to the act and actor that stated it, and how
the method table's worked examples keep arithmetic honest.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

AUDIT_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "tracing_a_catalogue_entry": (
            "Tracing a catalogue entry",
            (
                "Draft, activation by a second person and retirement "
                "are audited acts; the entry detail states policy, "
                "rules and quotas beside them. An offer nobody "
                "activated cannot sell, however it was drafted."
            ),
            "revenue audit-trail --limit 20",
        ),
        "tracing_a_pricing_rule": (
            "Tracing a pricing rule",
            (
                "Kind, threshold in the units it measures, adjustment "
                "and priority, with activation audited. A quote names "
                "rules fired by reference so the act can be found."
            ),
            "revenue rules --status active",
        ),
        "tracing_a_quota_cap": (
            "Tracing a quota cap",
            (
                "Quota creation, closure and reopening audit beside "
                "sold derived from live tickets. The cap's history "
                "and its current fullness answer together."
            ),
            "revenue quotas --status open",
        ),
        "tracing_a_corporate_charge": (
            "Tracing a corporate charge",
            (
                "Raised from a ticket or stated, invoiced through "
                "the linked customer, paid only when the invoice "
                "pays, voided with exposure released: each act "
                "audited with its actor."
            ),
            "revenue charges --status pending",
        ),
        "tracing_an_allocation_share": (
            "Tracing an allocation share",
            (
                "Agreement draft, activation, expiry or cancellation "
                "with overlap refused. One live share per operator "
                "and scope keeps the trace unambiguous."
            ),
            "revenue agreements --status active",
        ),
        "tracing_a_settlement": (
            "Tracing a settlement",
            (
                "Run built, approved by a second person, settled "
                "dated, lines frozen. Operator history reads the "
                "same frozen lines the payment used."
            ),
            "revenue runs --status settled",
        ),
        "tracing_a_forecast": (
            "Tracing a forecast claim",
            (
                "Basis, expectation and confidence stated at "
                "creation, publication audited, accuracy judged "
                "afterwards without restating the claim."
            ),
            "revenue forecasts --status published",
        ),
        "tracing_a_survey": (
            "Tracing an evasion survey",
            (
                "Recorded, accepted or voided with counts and "
                "average fare stated. Only accepted surveys price "
                "leakage in boards and plans."
            ),
            "revenue surveys --status accepted",
        ),
        "checking_method_examples": (
            "Checking method worked examples",
            (
                "Worked examples recompute live from domain "
                "functions beside the stated method. Drift between "
                "text and code appears as a mismatch, not a rumour."
            ),
            "revenue worked-examples",
        ),
        "reading_the_method_table": (
            "Reading the method table",
            (
                "Statement, example, used-by and guard for every "
                "revenue arithmetic method. An auditor checks the "
                "method once instead of every board applying it."
            ),
            "revenue method",
        ),
        "auditing_second_person_acts": (
            "Auditing second-person acts",
            (
                "Policy, entry and rule activation and run approval "
                "refuse their creator. The audit trail shows both "
                "actors, so segregation is evidence, not assertion."
            ),
            "revenue audit-trail --limit 50",
        ),
        "auditing_refusals": (
            "Auditing refusals",
            (
                "Typed errors carry stable codes naming the rule: "
                "quota exhausted, shares incomplete, account over "
                "limit. A refusal is an answer with its reason, "
                "never a silent clamp or skip."
            ),
            "revenue handbook --topic reading_eligibility",
        ),
        "auditing_snapshot_drift": (
            "Auditing snapshot drift",
            (
                "Contract, schema file and live snapshot are guarded "
                "against each other by test. A renamed field fails "
                "the gate before it fails a counterparty."
            ),
            "revenue contract-check",
        ),
        "auditing_health_warnings": (
            "Auditing health warnings",
            (
                "Expiring entries, draft rules, pending charges, "
                "suspended exposure, unapproved runs and unaccepted "
                "surveys surface in health beside headline counts."
            ),
            "health --on 2027-02-01",
        ),
        "auditing_metrics_gauges": (
            "Auditing Prometheus gauges",
            (
                "By-status, channel, kind and basis gauges derive "
                "from the same registers boards read, in two "
                "queries, so monitoring cannot disagree with audit."
            ),
            "report metrics",
        ),
        "auditing_migration_upgrade": (
            "Auditing the schema upgrade",
            (
                "Schema version sixty-three adds revenue registers "
                "append-only; a version sixty-two database upgrades "
                "in place and the migration test proves the tables."
            ),
            "revenue snapshot",
        ),
    }
)

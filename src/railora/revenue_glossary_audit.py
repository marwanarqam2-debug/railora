"""Revenue glossary, audit shelf: tracing words as the code uses them.

Audit action, actor, second person, frozen line, typed refusal
and contract drift -- vocabulary for tracing a figure back to
the act that stated it.
"""

from __future__ import annotations

from railora import reference_table, values

AUDIT_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "audit_action": (
            "audit action",
            (
                "A revenue-prefixed name for one mutation, written "
                "in the same transaction as the change itself."
            ),
        ),
        "actor": (
            "actor",
            (
                "The named person or desk performing a mutation; every revenue act carries one."
            ),
        ),
        "second_person": (
            "second person",
            (
                "An approver who is not the creator, required for activation and run approval acts."
            ),
        ),
        "segregation_of_duties": (
            "segregation of duties",
            (
                "Refusing self-approval with a stable error code, "
                "so control is evidence rather than assertion."
            ),
        ),
        "typed_refusal": (
            "typed refusal",
            (
                "An error naming the rule it enforces -- quota "
                "exhausted, shares incomplete, over limit."
            ),
        ),
        "stable_code": (
            "stable code",
            (
                "The machine-readable refusal name scripts branch "
                "on, unchanged when message wording improves."
            ),
        ),
        "frozen_register": (
            "frozen register",
            (
                "Rows that never restate after activation or settlement; corrections are new acts."
            ),
        ),
        "contract_drift": (
            "contract drift",
            (
                "Snapshot shape changing without the contract; "
                "guarded by test before counterparties see it."
            ),
        ),
        "worked_example": (
            "worked example",
            (
                "A method figure recomputed live from domain functions beside its stated arithmetic."
            ),
        ),
        "method_guard": (
            "method guard",
            (
                "The refusal protecting a method's inputs: ranges, "
                "share totals, stated elasticity, accepted surveys."
            ),
        ),
        "health_warning": (
            "health warning",
            (
                "A counted operational risk -- expiring entries, "
                "pending charges, unapproved runs -- in health."
            ),
        ),
        "prometheus_gauge": (
            "Prometheus gauge",
            (
                "A by-status or by-kind count derived from the "
                "registers boards read, for monitoring."
            ),
        ),
        "append_only_migration": (
            "append-only migration",
            (
                "Schema growth that adds registers without "
                "rewriting history; upgrades apply atomically."
            ),
        ),
        "audit_trail": (
            "audit trail",
            (
                "Revenue-prefixed audit actions newest first, "
                "tracing who stated, approved or settled what."
            ),
        ),
        "entity_key": (
            "entity key",
            (
                "The code or reference an audit action names, joining the act to its register row."
            ),
        ),
        "mutation_transaction": (
            "mutation transaction",
            (
                "One transaction per multi-row write, audit row "
                "included, so acts and evidence commit together."
            ),
        ),
    }
)

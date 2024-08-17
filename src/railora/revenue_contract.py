"""The revenue snapshot data contract, stated once and enforced.

Finance, the allocation counterparties and another Railora read
the revenue snapshot as data, so its shape is a contract: every
register names its fields and JSON types here, the snapshot is
validated before it leaves, the same contract renders as JSON
Schema for consumers validating on their side, and a contract-check
answer names violations by register, row and field. Unknown extra
fields are violations too -- a register quietly changing shape is
exactly what a contract exists to catch, and in revenue data a
renamed cents field is a billing error downstream.

Types are the JSON types a consumer sees. A field typed
``string|null`` must be present and hold one of the two; absence
is never a synonym for null in money data.
"""

from __future__ import annotations

from railora import contract_validation, values

# register -> field spec, in presentation order: ``name:s`` string,
# ``name:i`` integer, ``name:b`` boolean, ``name:a`` array, ``?``
# suffix nullable. The export table in revenue_analytics states
# columns; this states the contract those rows must satisfy, and
# the two are guarded against drift by test.
_CONTRACT_SPEC: dict[str, str] = {
    "refund_policies": "code:s name:s status:s approved_by:s? created_by:s "
    "tier_count:i catalogue_entries:i live:b",
    "refund_policy_tiers": "policy_code:s min_hours:i refund_bp:i created_by:s "
    "exchange_fee:s exchange_fee_cents:i refund_percent_tenths:i",
    "fare_catalogue": "code:s fare:s title:s channel:s class:s valid_from:s "
    "valid_to:s advance_min_days:i advance_max_days:i discount_bp:i "
    "refund_policy_code:s? status:s approved_by:s? created_by:s "
    "active_rules:i open_quotas:i advance_window_days:a",
    "pricing_rules": "reference:s catalogue_code:s name:s kind:s threshold_bp:i "
    "adjustment_bp:i priority:i status:s created_by:s threshold_reading:s",
    "advance_quotas": "reference:s catalogue_code:s service:s date:s class:s "
    "quota_seats:i status:s created_by:s sold:i remaining:i exhausted:b "
    "utilisation_bp:i?",
    "corporate_accounts": "code:s name:s discount_bp:i credit_limit_cents:i "
    "credit_limit:s terms_days:i status:s freight_customer_code:s? "
    "created_by:s exposure_cents:i exposure:s pending_cents:i pending:s "
    "headroom:s headroom_cents:i utilisation_bp:i? over_limit:b",
    "corporate_charges": "reference:s account_code:s ticket_reference:s? "
    "amount_cents:i amount:s charged_on:s status:s invoice_reference:s? "
    "note:s created_by:s",
    "revenue_operators": "code:s name:s status:s created_by:s "
    "active_agreements:i allocated_cents:i allocated:s",
    "allocation_agreements": "reference:s operator_code:s origin:s? "
    "destination:s? share_bp:i valid_from:s valid_to:s status:s "
    "created_by:s network_wide:b",
    "allocation_runs": "reference:s period_from:s period_to:s total_cents:i "
    "total:s status:s approved_by:s? settled_on:s? created_by:s "
    "line_count:i lines_total_cents:i lines_total:s balanced:b",
    "allocation_lines": "run_reference:s operator_code:s share_bp:i amount_cents:i amount:s",
    "revenue_forecasts": "reference:s period_from:s period_to:s basis:s "
    "expected_tickets:i expected_cents:i expected:s confidence_bp:i "
    "status:s note:s created_by:s",
    "evasion_surveys": "reference:s surveyed_on:s station_code:s? checked_count:i "
    "invalid_count:i status:s note:s created_by:s average_fare:s "
    "average_fare_cents:i invalid_rate_bp:i estimated_loss:s "
    "estimated_loss_cents:i",
}

SNAPSHOT_CONTRACT: dict[str, dict[str, str]] = contract_validation.snapshot_contract(
    _CONTRACT_SPEC
)


def validate_snapshot(snapshot: values.Report) -> values.Report:
    """Judge a revenue snapshot: every register, row and field named."""
    return contract_validation.validate_snapshot_contract(snapshot, SNAPSHOT_CONTRACT)


def contract_schema() -> values.Report:
    """Revenue contract as JSON Schema for finance-side validation."""
    return contract_validation.snapshot_json_schema(
        SNAPSHOT_CONTRACT, title="Railora revenue snapshot"
    )

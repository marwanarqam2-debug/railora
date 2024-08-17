"""The capital snapshot data contract, stated once and enforced.

Downstream consumers -- finance spreadsheets, the annual plan,
another Railora -- read the capital snapshot as data, so its shape
is a contract, not an accident of the export code. Every register
names its required fields and their JSON types here; the snapshot
is validated against the contract before it leaves, the same
contract renders as JSON Schema for consumers that validate on
their side, and a contract-check answer reports violations by
register, row and field instead of failing silently downstream.

Types are the JSON types a consumer sees: ``string``, ``integer``,
``number``, ``boolean`` and ``null``. A field typed
``string|null`` may be absent-minded about neither: it must be
present, and hold one of the two. Unknown extra fields are
reported too -- a contract that only checks what it expects
cannot catch a register quietly changing shape.
"""

from __future__ import annotations

from railora import contract_validation, values

# register -> field spec, in presentation order: ``name:s`` string,
# ``name:i`` integer, ``name:b`` boolean, ``?`` suffix nullable.
# The export table in capital_analytics states columns; this states
# the contract those columns must satisfy, and the two are guarded
# against drift by test. Stating fields as a spec keeps the table
# readable as data instead of two hundred near-identical lines.
_CONTRACT_SPEC: dict[str, str] = {
    "programmes": "code:s name:s starts_year:i ends_year:i discount_rate_bp:i status:s "
    "approved_by:s? closed_on:s? created_by:s years_budgeted:i "
    "budget_cents:i budget:s span_years:i",
    "programme_years": "programme_code:s year:i budget_cents:i budget:s contingency_bp:i "
    "status:s created_by:s allocated_cents:i allocated:s funded_cents:i "
    "funded:s contingency_cents:i contingency:s allocatable_cents:i "
    "headroom_cents:i headroom:s over_allocated:b",
    "funding_tranches": "reference:s programme_code:s year:i source:s amount_cents:i amount:s "
    "status:s expires_on:s? confirmed_by:s? note:s created_by:s "
    "allocated_cents:i allocated:s unallocated_cents:i unallocated:s",
    "renewal_candidates": "reference:s asset_code:s programme_code:s? title:s reason:s "
    "estimated_cost_cents:i estimated_cost:s annual_benefit_cents:i "
    "annual_benefit:s safety_points:i reliability_points:i "
    "capacity_points:i target_year:i status:s completed_on:s? "
    "created_by:s asset_kind:s condition_grade:s allocated_cents:i "
    "allocated:s spent_cents:i spent:s latest_total_points:i? "
    "latest_verdict:s? judged_points:i benefit_cost_tenths:i "
    "payback_years_tenths:i? funding_gap_cents:i",
    "candidate_assessments": "reference:s candidate_reference:s assessed_on:s condition_points:i "
    "age_points:i defect_points:i benefit_cost_tenths:i total_points:i "
    "verdict:s note:s assessed_by:s",
    "capital_allocations": "reference:s candidate_reference:s tranche_reference:s "
    "programme_code:s year:i amount_cents:i amount:s status:s "
    "created_by:s",
    "renewal_possession_links": "reference:s candidate_reference:s possession_id:i "
    "possession_date:s section:s possession_status:s status:s note:s created_by:s",
    "renewal_deferrals": "reference:s candidate_reference:s deferred_on:s from_year:i "
    "to_year:i reason:s risk_points:i approved_by:s created_by:s",
    "lifecycle_profiles": "asset_code:s maintenance_cents_per_year:i maintenance_per_year:s "
    "maintenance_per_year_cents:i inspection_cents_per_year:i "
    "inspection_per_year:s inspection_per_year_cents:i "
    "failure_cents_per_year:i failure_per_year:s failure_per_year_cents:i "
    "residual_value_cents:i residual_value:s disposal_cost_cents:i "
    "disposal_cost:s updated_by:s annual_cost_cents:i annual_cost:s",
    "capital_spend": "reference:s candidate_reference:s spent_on:s kind:s amount_cents:i "
    "amount:s invoice_ref:s status:s approved_by:s? created_by:s",
}

SNAPSHOT_CONTRACT: dict[str, dict[str, str]] = contract_validation.snapshot_contract(
    _CONTRACT_SPEC
)


def validate_snapshot(snapshot: values.Report) -> values.Report:
    """Judge a snapshot against the contract, violation by violation."""
    return contract_validation.validate_snapshot_contract(snapshot, SNAPSHOT_CONTRACT)


def contract_schema() -> values.Report:
    """The contract as JSON Schema, for consumers validating alone."""
    return contract_validation.snapshot_json_schema(
        SNAPSHOT_CONTRACT, title="Railora capital snapshot"
    )

"""The capacity snapshot data contract, stated once and enforced.

Planners, operators who asked for paths and another Railora read
the capacity snapshot as data, so its shape is a contract: every
register names its fields and JSON types here, the snapshot is
validated before it leaves, the same contract renders as JSON
Schema for consumers validating on their side, and a
contract-check answer names violations by register, row and
field. Unknown extra fields are violations too -- a register
quietly changing shape is exactly what a contract exists to
catch, and in capacity data a renamed paths field is a path
promised twice downstream.

Types are the JSON types a consumer sees. A field typed
``string|null`` must be present and hold one of the two; absence
is never a synonym for null in planning data.
"""

from __future__ import annotations

from railora import contract_validation, values

# register -> field spec, in presentation order: ``name:s`` string,
# ``name:i`` integer, ``name:b`` boolean, ``?`` suffix nullable.
_CONTRACT_SPEC: dict[str, str] = {
    "capacity_profiles": "code:s section_id:i period_kind:s valid_from:s valid_to:s "
    "headway_min:i buffer_min:i max_utilisation_bp:i status:s approved_by:s? "
    "created_by:s section:s window_start:s window_end:s window_minutes:i "
    "paths_per_hour:i",
    "path_requests": "reference:s kind:s origin:s destination:s travel_date:s "
    "priority:i status:s decided_by:s? decision_note:s created_by:s leg_count:i "
    "earliest:s latest:s desired:s open:b",
    "path_request_legs": "request_reference:s seq:i section_id:i from_code:s "
    "to_code:s section:s entry:s exit:s minutes:i",
    "capacity_allocations": "reference:s section_id:i alloc_date:s "
    "passenger_paths:i freight_paths:i empty_paths:i engineering_paths:i "
    "reserve_paths:i status:s approved_by:s? created_by:s section:s "
    "window_start:s window_end:s total_paths:i",
    "enhancement_proposals": "code:s title:s kind:s added_paths_per_hour:i "
    "status:s approved_by:s? note:s created_by:s section:s? cost:s "
    "annual_benefit:s cost_cents:i annual_benefit_cents:i benefit_cost_bp:i? "
    "payback_years_tenths:i? "
    "cost_per_path:s cost_per_path_cents:i",
    "engineering_access": "reference:s section_id:i possession_id:i? "
    "access_date:s paths_displaced:i reason:s status:s approved_by:s? "
    "created_by:s section:s start:s end:s access_minutes:i "
    "minutes_per_displaced_path:i? free_access:b",
    "robustness_assessments": "reference:s service:s date:s assessed_on:s "
    "total_buffer_min:i min_buffer_min:i recovery_bp:i rating:s status:s "
    "note:s created_by:s",
}

SNAPSHOT_CONTRACT: dict[str, dict[str, str]] = contract_validation.snapshot_contract(
    _CONTRACT_SPEC
)


def validate_snapshot(snapshot: values.Report) -> values.Report:
    """Judge a capacity snapshot: every register, row and field named."""
    return contract_validation.validate_snapshot_contract(snapshot, SNAPSHOT_CONTRACT)


def contract_schema() -> values.Report:
    """Capacity contract as JSON Schema for planner-side validation."""
    return contract_validation.snapshot_json_schema(
        SNAPSHOT_CONTRACT, title="Railora capacity snapshot"
    )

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

# register -> field -> JSON type(s), in presentation order. The
# export table in capital_reports states columns; this states the
# contract those columns must satisfy, and the two are guarded
# against drift by test.
SNAPSHOT_CONTRACT: dict[str, dict[str, str]] = {
    "programmes": {
        "code": "string",
        "name": "string",
        "starts_year": "integer",
        "ends_year": "integer",
        "discount_rate_bp": "integer",
        "status": "string",
        "approved_by": "string|null",
        "closed_on": "string|null",
        "created_by": "string",
        "years_budgeted": "integer",
        "budget_cents": "integer",
        "budget": "string",
        "span_years": "integer",
    },
    "programme_years": {
        "programme_code": "string",
        "year": "integer",
        "budget_cents": "integer",
        "budget": "string",
        "contingency_bp": "integer",
        "status": "string",
        "created_by": "string",
        "allocated_cents": "integer",
        "allocated": "string",
        "funded_cents": "integer",
        "funded": "string",
        "contingency_cents": "integer",
        "contingency": "string",
        "allocatable_cents": "integer",
        "headroom_cents": "integer",
        "headroom": "string",
        "over_allocated": "boolean",
    },
    "funding_tranches": {
        "reference": "string",
        "programme_code": "string",
        "year": "integer",
        "source": "string",
        "amount_cents": "integer",
        "amount": "string",
        "status": "string",
        "expires_on": "string|null",
        "confirmed_by": "string|null",
        "note": "string",
        "created_by": "string",
        "allocated_cents": "integer",
        "allocated": "string",
        "unallocated_cents": "integer",
        "unallocated": "string",
    },
    "renewal_candidates": {
        "reference": "string",
        "asset_code": "string",
        "programme_code": "string|null",
        "title": "string",
        "reason": "string",
        "estimated_cost_cents": "integer",
        "estimated_cost": "string",
        "annual_benefit_cents": "integer",
        "annual_benefit": "string",
        "safety_points": "integer",
        "reliability_points": "integer",
        "capacity_points": "integer",
        "target_year": "integer",
        "status": "string",
        "completed_on": "string|null",
        "created_by": "string",
        "asset_kind": "string",
        "condition_grade": "string",
        "allocated_cents": "integer",
        "allocated": "string",
        "spent_cents": "integer",
        "spent": "string",
        "latest_total_points": "integer|null",
        "latest_verdict": "string|null",
        "judged_points": "integer",
        "benefit_cost_tenths": "integer",
        "payback_years_tenths": "integer|null",
        "funding_gap_cents": "integer",
    },
    "candidate_assessments": {
        "reference": "string",
        "candidate_reference": "string",
        "assessed_on": "string",
        "condition_points": "integer",
        "age_points": "integer",
        "defect_points": "integer",
        "benefit_cost_tenths": "integer",
        "total_points": "integer",
        "verdict": "string",
        "note": "string",
        "assessed_by": "string",
    },
    "capital_allocations": {
        "reference": "string",
        "candidate_reference": "string",
        "tranche_reference": "string",
        "programme_code": "string",
        "year": "integer",
        "amount_cents": "integer",
        "amount": "string",
        "status": "string",
        "created_by": "string",
    },
    "renewal_possession_links": {
        "reference": "string",
        "candidate_reference": "string",
        "possession_id": "integer",
        "possession_date": "string",
        "section": "string",
        "possession_status": "string",
        "status": "string",
        "note": "string",
        "created_by": "string",
    },
    "renewal_deferrals": {
        "reference": "string",
        "candidate_reference": "string",
        "deferred_on": "string",
        "from_year": "integer",
        "to_year": "integer",
        "reason": "string",
        "risk_points": "integer",
        "approved_by": "string",
        "created_by": "string",
    },
    "lifecycle_profiles": {
        "asset_code": "string",
        "maintenance_cents_per_year": "integer",
        "maintenance_per_year": "string",
        "maintenance_per_year_cents": "integer",
        "inspection_cents_per_year": "integer",
        "inspection_per_year": "string",
        "inspection_per_year_cents": "integer",
        "failure_cents_per_year": "integer",
        "failure_per_year": "string",
        "failure_per_year_cents": "integer",
        "residual_value_cents": "integer",
        "residual_value": "string",
        "disposal_cost_cents": "integer",
        "disposal_cost": "string",
        "updated_by": "string",
        "annual_cost_cents": "integer",
        "annual_cost": "string",
    },
    "capital_spend": {
        "reference": "string",
        "candidate_reference": "string",
        "spent_on": "string",
        "kind": "string",
        "amount_cents": "integer",
        "amount": "string",
        "invoice_ref": "string",
        "status": "string",
        "approved_by": "string|null",
        "created_by": "string",
    },
}


def _field_types() -> dict[str, dict[str, str]]:
    """The contract in the shared field-table spelling.

    ``integer``/``string``/``boolean`` become ``int!``/``text!``/
    ``bool!`` (required, never null); a ``|null`` field drops the
    ``!`` so the shared judgement allows null while the presence
    check below still requires the field itself.
    """
    kinds = {"integer": "int", "string": "text", "boolean": "bool"}
    return {
        register: {
            field: kinds[declared.split("|")[0]] + ("" if declared.endswith("|null") else "!")
            for field, declared in fields.items()
        }
        for register, fields in SNAPSHOT_CONTRACT.items()
    }


def validate_snapshot(snapshot: values.Report) -> values.Report:
    """Judge a snapshot against the contract, violation by violation.

    Field judgement is the shared contract machinery
    (:mod:`railora.contract_validation`) every data contract in
    the product reads, so this contract cannot quietly accept
    what the import contract refuses. On top of it, a register
    missing whole and a nullable field missing from a row are
    named here, because the snapshot always presents both. The
    answer is partial when any violation stands, so a consumer
    can refuse the file for a stated reason.
    """
    specs = contract_validation.specs_from_field_types(_field_types())
    violations: list[values.Report] = []
    for register, fields in SNAPSHOT_CONTRACT.items():
        rows = snapshot.get(register)
        if rows is None:
            violations.append(
                {
                    "register": register,
                    "row": None,
                    "field": register,
                    "problem": "register missing from snapshot",
                }
            )
            continue
        if not isinstance(rows, list):
            violations.append(
                {
                    "register": register,
                    "row": None,
                    "field": register,
                    "problem": "register must be an array",
                }
            )
            continue
        for index, row in enumerate(rows):
            for problem in contract_validation.row_problems(specs, register, index, row):
                violations.append(
                    {
                        "register": register,
                        "row": index,
                        "field": problem["field"],
                        "problem": problem["problem"],
                    }
                )
            if isinstance(row, dict):
                for field, declared in fields.items():
                    if declared.endswith("|null") and field not in row:
                        violations.append(
                            {
                                "register": register,
                                "row": index,
                                "field": field,
                                "problem": "required field missing",
                            }
                        )
    return {
        "format": snapshot.get("format"),
        "registers_checked": list(SNAPSHOT_CONTRACT),
        "violation_count": len(violations),
        "violations": violations,
        "valid": not violations,
        "partial": bool(violations),
    }


def contract_schema() -> values.Report:
    """The contract as JSON Schema, for consumers validating alone."""
    registers: dict[str, object] = {}
    for register, fields in SNAPSHOT_CONTRACT.items():
        properties: dict[str, object] = {}
        for field, declared in fields.items():
            kinds = declared.split("|")
            properties[field] = {"type": kinds[0]} if len(kinds) == 1 else {"type": kinds}
        registers[register] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": properties,
                "required": list(fields),
                "additionalProperties": False,
            },
        }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Railora capital snapshot",
        "type": "object",
        "properties": {
            "format": {"type": "string"},
            "version": {"type": "integer"},
            "schema_version": {"type": "integer"},
            "counts": {"type": "object"},
            **registers,
        },
        "required": ["format", "version", *SNAPSHOT_CONTRACT],
    }

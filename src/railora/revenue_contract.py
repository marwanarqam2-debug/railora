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

_KIND_NAMES = {"s": "string", "i": "integer", "b": "boolean", "a": "array"}


def _parse_spec(spec: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for part in spec.split():
        name, _, kind = part.partition(":")
        nullable = kind.endswith("?")
        fields[name] = _KIND_NAMES[kind.rstrip("?")] + ("|null" if nullable else "")
    return fields


SNAPSHOT_CONTRACT: dict[str, dict[str, str]] = {
    register: _parse_spec(spec) for register, spec in _CONTRACT_SPEC.items()
}


def _field_types() -> dict[str, dict[str, str]]:
    """The contract in the shared field-table spelling.

    ``integer``/``string``/``boolean`` become ``int!``/``text!``/
    ``bool!``; ``array`` fields are required and allowed, judged
    by presence here and by type in the JSON Schema rendering.
    A ``|null`` field drops the ``!`` so null is accepted while
    the presence check below still requires the field itself.
    """
    kinds = {"integer": "int", "string": "text", "boolean": "bool", "array": "array"}
    return {
        register: {
            field: kinds[declared.split("|")[0]] + ("" if declared.endswith("|null") else "!")
            for field, declared in fields.items()
        }
        for register, fields in SNAPSHOT_CONTRACT.items()
    }


def validate_snapshot(snapshot: values.Report) -> values.Report:
    """Judge a snapshot against the contract, violation by violation."""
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
                    if declared == "array" and field in row and not isinstance(row[field], list):
                        violations.append(
                            {
                                "register": register,
                                "row": index,
                                "field": field,
                                "problem": "must be a JSON array",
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
        "title": "Railora revenue snapshot",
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

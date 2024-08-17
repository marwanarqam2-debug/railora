"""Revenue method: the arithmetic every revenue figure follows.

Boards, scenarios and links all reduce to a handful of stated
methods: basis-point adjustment with half-up rounding, retained
revenue from ticket states, allocation splits exact to the
cent, elasticity verdicts, quota derivation from live tickets,
and forecast accuracy against retained actuals. This module
states each method once, with a worked example computed from
the same functions the domain uses, so an auditor can check
the arithmetic without reading every board that applies it.

Money is integer USD cents throughout. Shares, discounts, load
and confidence are integer basis points: 10000 is the whole.
Rounding is half-up at the cent, stated wherever a share of
money is taken, because a rounding rule nobody stated is a
dispute waiting for its first invoice.
"""

from __future__ import annotations

from railora import records, revenue, values
from railora import revenue_allocation as allocation
from railora import revenue_scenarios as scenarios
from railora.revenue_method_table import METHODS as METHODS
from railora.store import Store


def method_table() -> values.Report:
    """Every stated method with its worked example and guard."""
    return {
        "methods": [
            {"method": name, **statement} for name, statement in METHODS.items()
        ],
        "method_count": len(METHODS),
        "partial": False,
    }


def method_entry(name: str) -> values.Report:
    """One method whole, or the names that exist."""
    key = name.strip().lower()
    if key not in METHODS:
        return {
            "method": key,
            "known_methods": sorted(METHODS),
            "partial": True,
        }
    return {"method": key, **METHODS[key], "partial": False}


def worked_examples(store: Store) -> values.Report:
    """The worked examples recomputed live from domain functions.

    Each figure is produced by the same arithmetic the boards
    use, beside the stated example, so drift between method
    text and code shows up as a mismatch rather than a rumour.
    """
    split = allocation.split_cents(101, [("HOME", 7000), ("NEIGH", 3000)])
    elasticity = scenarios.elasticity_scenario(
        price_cents=1000, tickets=100, price_change_bp=1000, elasticity_bp=5000
    )
    breakeven = scenarios.breakeven_elasticity(price_change_bp=1000)
    return {
        "adjusted_cents_example": revenue.adjusted_cents(880, 1000),
        "share_cents_example": revenue.share_cents(1100, 7000),
        "split_example": [
            {"operator_code": code, "share_bp": share, "amount_cents": amount}
            for code, share, amount in split
        ],
        "elasticity_tickets_after": elasticity["tickets_after"],
        "elasticity_verdict": elasticity["verdict"],
        "breakeven_elasticity_bp": breakeven["breakeven_elasticity_bp"],
        "price_floor_example": revenue.share_cents(1100, 500),
        "price_ceiling_example": revenue.share_cents(1100, 30000),
        "silver_tier_example": revenue.adjusted_cents(880, -500),
        "schema_version": store.schema_version,
        "partial": False,
    }


def audit_trail(store: Store, *, limit: int = 20) -> values.Report:
    """Recent revenue audit actions, newest first.

    Every revenue mutation writes its audit row in the same
    transaction; this reads the revenue-prefixed actions back
    so the desk can trace who stated, activated, approved or
    settled what, without opening the whole audit register.
    """
    wanted = values.int_range(limit, "limit", 1, 200)
    rows = records.dict_rows(
        store,
        "SELECT actor, action, entity, entity_id, detail, at "
        "FROM audit_log WHERE action LIKE 'revenue.%' "
        "ORDER BY id DESC LIMIT ?",
        (wanted,),
    )
    return {
        "actions": rows,
        "action_count": len(rows),
        "partial": not rows,
    }

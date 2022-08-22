"""Possession costing: approved estimates against recorded actuals.

Engineering work is estimated by category before it is approved, and
the estimate itself needs a second person -- the planner who priced the
work does not approve their own budget. Actual spend is recorded
against categories with an approved estimate only, and cumulative
actuals may not exceed 120% of that estimate: crossing the cap means
re-estimating and re-approving first, never silently overspending a
budget nobody signed. A newer approved estimate supersedes the old one
for its category, so the summary always compares actuals with the
budget currently in force, while superseded estimates stay on record.

Variance is derived, never entered: actual minus approved estimate, in
cents and as a percentage of the estimate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from railora import possessions, records, values
from railora.errors import ConflictError, StateError
from railora.records import get_one
from railora.store import Store, utc_now_iso

COST_CATEGORIES = ("labour", "materials", "plant", "compensation", "other")
ESTIMATE_STATUSES = ("draft", "approved", "superseded")
OVERRUN_CAP_PERCENT = 120
_ESTIMABLE = ("proposed", "approved", "active")
_RECORDABLE = ("approved", "active", "completed")


@dataclass(frozen=True)
class CostEstimate(records.AmountRecord):
    id: int
    possession_id: int
    category: str
    amount_cents: int
    status: str
    created_by: str
    approved_by: str | None


@dataclass(frozen=True)
class CostEntry(records.AmountRecord):
    id: int
    possession_id: int
    category: str
    amount_cents: int
    description: str
    entry_date: str
    recorded_by: str


_estimate_from_row = records.row_factory(CostEstimate)
_entry_from_row = records.row_factory(CostEntry)


def _category(category: str) -> str:
    return values.require_choice(category, COST_CATEGORIES, field="category")


def _amount(amount_cents: int) -> int:
    return values.require_int_range(
        amount_cents, field="amount_cents", minimum=1, maximum=100000000
    )


def _require_estimable(possession: possessions.Possession) -> None:
    if possession.status not in _ESTIMABLE:
        raise StateError(
            f"cannot estimate costs for a {possession.status} possession",
            code="possession_not_estimable",
        )


def _draft_estimate(store: Store, possession_id: int, category: str) -> CostEstimate | None:
    row = store.fetchone(
        "SELECT * FROM possession_estimates WHERE possession_id = ? "
        "AND category = ? AND status = 'draft'",
        (possession_id, category),
    )
    return _estimate_from_row(row) if row is not None else None


def _audit_cost(
    store: Store, who: str, action: str, possession_id: int, category: str, amount: int
) -> None:
    store.audit(
        who,
        f"possession.cost_{action}",
        "possession",
        str(possession_id),
        f"{category} {values.format_money(amount)}",
    )


def get_estimate(store: Store, estimate_id: int) -> CostEstimate:
    return get_one(
        store,
        "SELECT * FROM possession_estimates WHERE id = ?",
        estimate_id,
        _estimate_from_row,
        "cost estimate",
        "estimate_not_found",
    )


def _approved_estimate(store: Store, possession_id: int, category: str) -> CostEstimate | None:
    row = store.fetchone(
        "SELECT * FROM possession_estimates WHERE possession_id = ? "
        "AND category = ? AND status = 'approved'",
        (possession_id, category),
    )
    return _estimate_from_row(row) if row is not None else None


def add_estimate(
    store: Store, actor: str | None, possession_id: int, *, category: str, amount_cents: int
) -> CostEstimate:
    """Draft a category estimate; one live draft per category at a time."""
    chosen = _category(category)
    amount = _amount(amount_cents)
    with store.mutation(actor) as who:
        possession = possessions.get_possession(store, possession_id)
        _require_estimable(possession)
        draft = _draft_estimate(store, possession.id, chosen)
        if draft is not None:
            raise ConflictError(
                f"possession {possession.id} already has a draft {chosen} "
                f"estimate ({draft.id}); approve it before drafting another",
                code="estimate_draft_exists",
            )
        estimate_id = store.insert_id(
            "INSERT INTO possession_estimates(possession_id, category, amount_cents, "
            "status, created_by, created_at) VALUES (?, ?, ?, 'draft', ?, ?)",
            (possession.id, chosen, amount, who, utc_now_iso()),
        )
        _audit_cost(store, who, "estimate", possession.id, chosen, amount)
    return get_estimate(store, estimate_id)


def approve_estimate(store: Store, actor: str | None, estimate_id: int) -> CostEstimate:
    """Approve a draft estimate, superseding the category's old budget.

    The approver must differ from the estimate's creator, the same
    second-person rule as possession approval itself.
    """
    with store.mutation(actor) as who:
        estimate = get_estimate(store, estimate_id)
        if estimate.status != "draft":
            raise StateError(
                f"cost estimate {estimate.id} is {estimate.status}, not draft",
                code="estimate_not_draft",
            )
        if who == estimate.created_by:
            raise ConflictError(
                "a cost estimate must be approved by someone other than its creator",
                code="segregation_of_duties",
            )
        _require_estimable(possessions.get_possession(store, estimate.possession_id))
        store.execute(
            "UPDATE possession_estimates SET status = 'superseded' "
            "WHERE possession_id = ? AND category = ? AND status = 'approved'",
            (estimate.possession_id, estimate.category),
        )
        store.execute(
            "UPDATE possession_estimates SET status = 'approved', approved_by = ?, "
            "approved_at = ? WHERE id = ?",
            (who, utc_now_iso(), estimate.id),
        )
        _audit_cost(
            store, who, "approve", estimate.possession_id, estimate.category, estimate.amount_cents
        )
    return get_estimate(store, estimate_id)


def _actual_total(store: Store, possession_id: int, category: str) -> int:
    return store.scalar_int(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM possession_cost_entries "
        "WHERE possession_id = ? AND category = ?",
        (possession_id, category),
        "total",
    )


def record_cost(
    store: Store,
    actor: str | None,
    possession_id: int,
    *,
    category: str,
    amount_cents: int,
    description: str,
    on_date: str | None = None,
) -> CostEntry:
    """Record actual spend against an approved category estimate.

    Cumulative actuals for the category may reach 120% of the approved
    estimate; beyond that the budget must be re-estimated and
    re-approved before more spend is recorded.
    """
    chosen = _category(category)
    amount = _amount(amount_cents)
    what = values.require_text(description, field="description")
    with store.mutation(actor) as who:
        possession = possessions.get_possession(store, possession_id)
        if possession.status not in _RECORDABLE:
            raise StateError(
                f"cannot record costs on a {possession.status} possession",
                code="possession_not_recordable",
            )
        estimate = _approved_estimate(store, possession.id, chosen)
        if estimate is None:
            raise ConflictError(
                f"possession {possession.id} has no approved {chosen} estimate",
                code="estimate_not_approved",
            )
        already = _actual_total(store, possession.id, chosen)
        cap = values.percent_of(estimate.amount_cents, OVERRUN_CAP_PERCENT)
        if already + amount > cap:
            raise ConflictError(
                f"{chosen} actuals would reach {values.format_money(already + amount)}, "
                f"over the {OVERRUN_CAP_PERCENT}% cap "
                f"({values.format_money(cap)}) on the approved estimate "
                f"{values.format_money(estimate.amount_cents)}; re-estimate first",
                code="cost_overrun",
            )
        day = (
            values.parse_date(on_date, field="entry date").isoformat()
            if on_date
            else possession.possession_date
        )
        entry_id = store.insert_id(
            "INSERT INTO possession_cost_entries(possession_id, category, amount_cents, "
            "description, entry_date, recorded_by, recorded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (possession.id, chosen, amount, what, day, who, utc_now_iso()),
        )
        _audit_cost(store, who, "record", possession.id, chosen, amount)
    return get_one(
        store,
        "SELECT * FROM possession_cost_entries WHERE id = ?",
        entry_id,
        _entry_from_row,
        "cost entry",
        "cost_entry_not_found",
    )


def _list_for_possession(
    store: Store, possession_id: int, table: str, factory: object
) -> list[object]:
    possessions.get_possession(store, possession_id)
    queries = {
        "possession_estimates": "SELECT * FROM possession_estimates "
        "WHERE possession_id = ? ORDER BY id",
        "possession_cost_entries": "SELECT * FROM possession_cost_entries "
        "WHERE possession_id = ? ORDER BY id",
    }
    return store.query(queries[table], (possession_id,), factory)  # type: ignore[arg-type]


def list_estimates(store: Store, possession_id: int) -> list[CostEstimate]:
    rows = _list_for_possession(store, possession_id, "possession_estimates", _estimate_from_row)
    return cast("list[CostEstimate]", rows)


def list_entries(store: Store, possession_id: int) -> list[CostEntry]:
    rows = _list_for_possession(store, possession_id, "possession_cost_entries", _entry_from_row)
    return cast("list[CostEntry]", rows)


def _totals(estimate_cents: int, actual_cents: int) -> dict[str, object]:
    """Money presentation plus variance: the summary/report envelope."""
    return {
        **records.money_presentation(estimate=estimate_cents, actual=actual_cents),
        **records.variance_fields(estimate_cents, actual_cents),
    }


def cost_summary(store: Store, possession_id: int) -> dict[str, object]:
    """Estimate vs actual by category, with derived variance."""
    possession = possessions.get_possession(store, possession_id)
    categories: list[dict[str, object]] = []
    total_estimate = 0
    total_actual = 0
    overrun: list[str] = []
    for category in COST_CATEGORIES:
        estimate = _approved_estimate(store, possession.id, category)
        draft = _draft_estimate(store, possession.id, category)
        actual = _actual_total(store, possession.id, category)
        if estimate is None and draft is None and actual == 0:
            continue
        estimated = estimate.amount_cents if estimate is not None else 0
        total_estimate += estimated
        total_actual += actual
        if actual > estimated:
            overrun.append(category)
        categories.append(
            {
                "category": category,
                **_totals(estimated, actual),
                "draft_cents": draft.amount_cents if draft else None,
            }
        )
    return {
        "possession": possession.to_dict(),
        "categories": categories,
        **_totals(total_estimate, total_actual),
        "overrun_categories": overrun,
        "partial": bool(overrun),
    }


def cost_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Approved estimates and actuals by category over a possession range."""
    start, end, estimate_rows = records.range_groups(
        store,
        "SELECT e.category AS category, COALESCE(SUM(e.amount_cents), 0) AS cents, "
        "COUNT(DISTINCT e.possession_id) AS possessions "
        "FROM possession_estimates e JOIN possessions p ON p.id = e.possession_id "
        "WHERE e.status = 'approved' AND p.possession_date BETWEEN ? AND ? "
        "GROUP BY e.category",
        from_date,
        to_date,
        "category",
        "cents",
        "possessions",
        int_fields=("cents", "possessions"),
    )
    _, _, actual_rows = records.range_groups(
        store,
        "SELECT c.category AS category, COALESCE(SUM(c.amount_cents), 0) AS cents "
        "FROM possession_cost_entries c JOIN possessions p ON p.id = c.possession_id "
        "WHERE p.possession_date BETWEEN ? AND ? GROUP BY c.category",
        from_date,
        to_date,
        "category",
        "cents",
        int_fields=("cents",),
    )
    estimates = {str(row["category"]): records.as_int(row["cents"]) for row in estimate_rows}
    actuals = {str(row["category"]): records.as_int(row["cents"]) for row in actual_rows}
    groups = [
        {
            "category": category,
            **_totals(estimates.get(category, 0), actuals.get(category, 0)),
        }
        for category in COST_CATEGORIES
        if category in estimates or category in actuals
    ]
    total_estimate = sum(estimates.values())
    total_actual = sum(actuals.values())
    return {
        **values.range_fields(start, end),
        "groups": groups,
        **_totals(total_estimate, total_actual),
        "possessions_costed": sum(records.as_int(row["possessions"]) for row in estimate_rows),
    }

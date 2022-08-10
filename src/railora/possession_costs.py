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
class CostEstimate(records.Record):
    id: int
    possession_id: int
    category: str
    amount_cents: int
    status: str
    created_by: str
    approved_by: str | None

    presentation_drop = ("amount_cents",)

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(amount=self.amount_cents)


@dataclass(frozen=True)
class CostEntry(records.Record):
    id: int
    possession_id: int
    category: str
    amount_cents: int
    description: str
    entry_date: str
    recorded_by: str

    presentation_drop = ("amount_cents",)

    def presentation_extra(self) -> dict[str, object]:
        return records.money_presentation(amount=self.amount_cents)


_estimate_from_row = records.row_factory(CostEstimate)
_entry_from_row = records.row_factory(CostEntry)


def _category(category: str) -> str:
    return values.require_choice(category, COST_CATEGORIES, field="category")


def _amount(amount_cents: int) -> int:
    return values.require_int_range(
        amount_cents, field="amount_cents", minimum=1, maximum=100000000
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
        if possession.status not in _ESTIMABLE:
            raise StateError(
                f"cannot estimate costs for a {possession.status} possession",
                code="possession_not_estimable",
            )
        draft = store.fetchone(
            "SELECT id FROM possession_estimates WHERE possession_id = ? "
            "AND category = ? AND status = 'draft'",
            (possession.id, chosen),
        )
        if draft is not None:
            raise ConflictError(
                f"possession {possession.id} already has a draft {chosen} "
                f"estimate ({draft['id']}); approve it before drafting another",
                code="estimate_draft_exists",
            )
        estimate_id = store.insert_id(
            "INSERT INTO possession_estimates(possession_id, category, amount_cents, "
            "status, created_by, created_at) VALUES (?, ?, ?, 'draft', ?, ?)",
            (possession.id, chosen, amount, who, utc_now_iso()),
        )
        store.audit(
            who,
            "possession.cost_estimate",
            "possession",
            str(possession.id),
            f"{chosen} {values.format_money(amount)}",
        )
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
        possession = possessions.get_possession(store, estimate.possession_id)
        if possession.status not in _ESTIMABLE:
            raise StateError(
                f"cannot approve costs for a {possession.status} possession",
                code="possession_not_estimable",
            )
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
        store.audit(
            who,
            "possession.cost_approve",
            "possession",
            str(estimate.possession_id),
            f"{estimate.category} {values.format_money(estimate.amount_cents)}",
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
        store.audit(
            who,
            "possession.cost_record",
            "possession",
            str(possession.id),
            f"{chosen} {values.format_money(amount)}",
        )
    return get_one(
        store,
        "SELECT * FROM possession_cost_entries WHERE id = ?",
        entry_id,
        _entry_from_row,
        "cost entry",
        "cost_entry_not_found",
    )


def list_estimates(store: Store, possession_id: int) -> list[CostEstimate]:
    possessions.get_possession(store, possession_id)
    return store.query(
        "SELECT * FROM possession_estimates WHERE possession_id = ? ORDER BY id",
        (possession_id,),
        _estimate_from_row,
    )


def list_entries(store: Store, possession_id: int) -> list[CostEntry]:
    possessions.get_possession(store, possession_id)
    return store.query(
        "SELECT * FROM possession_cost_entries WHERE possession_id = ? ORDER BY id",
        (possession_id,),
        _entry_from_row,
    )


def cost_summary(store: Store, possession_id: int) -> dict[str, object]:
    """Estimate vs actual by category, with derived variance."""
    possession = possessions.get_possession(store, possession_id)
    categories: list[dict[str, object]] = []
    total_estimate = 0
    total_actual = 0
    overrun: list[str] = []
    for category in COST_CATEGORIES:
        estimate = _approved_estimate(store, possession.id, category)
        draft_row = store.fetchone(
            "SELECT amount_cents FROM possession_estimates WHERE possession_id = ? "
            "AND category = ? AND status = 'draft'",
            (possession.id, category),
        )
        actual = _actual_total(store, possession.id, category)
        if estimate is None and draft_row is None and actual == 0:
            continue
        estimated = estimate.amount_cents if estimate is not None else 0
        total_estimate += estimated
        total_actual += actual
        if actual > estimated:
            overrun.append(category)
        categories.append(
            {
                "category": category,
                **records.money_presentation(estimate=estimated, actual=actual),
                "draft_cents": int(draft_row["amount_cents"]) if draft_row else None,
                "variance_cents": actual - estimated,
                "variance_percent": (
                    round((actual - estimated) / estimated * 100, 1) if estimated else None
                ),
            }
        )
    return {
        "possession": possession.to_dict(),
        "categories": categories,
        **records.money_presentation(estimate=total_estimate, actual=total_actual),
        "variance_cents": total_actual - total_estimate,
        "variance_percent": (
            round((total_actual - total_estimate) / total_estimate * 100, 1)
            if total_estimate
            else None
        ),
        "overrun_categories": overrun,
        "partial": bool(overrun),
    }


def cost_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Approved estimates and actuals by category over a possession range."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    estimate_rows = store.fetchall(
        "SELECT e.category AS category, COALESCE(SUM(e.amount_cents), 0) AS cents, "
        "COUNT(DISTINCT e.possession_id) AS possessions "
        "FROM possession_estimates e JOIN possessions p ON p.id = e.possession_id "
        "WHERE e.status = 'approved' AND p.possession_date BETWEEN ? AND ? "
        "GROUP BY e.category",
        (start.isoformat(), end.isoformat()),
    )
    actual_rows = store.fetchall(
        "SELECT c.category AS category, COALESCE(SUM(c.amount_cents), 0) AS cents "
        "FROM possession_cost_entries c JOIN possessions p ON p.id = c.possession_id "
        "WHERE p.possession_date BETWEEN ? AND ? GROUP BY c.category",
        (start.isoformat(), end.isoformat()),
    )
    estimates = {row["category"]: int(row["cents"]) for row in estimate_rows}
    actuals = {row["category"]: int(row["cents"]) for row in actual_rows}
    groups = [
        {
            "category": category,
            **records.money_presentation(
                estimate=estimates.get(category, 0), actual=actuals.get(category, 0)
            ),
            "variance_cents": actuals.get(category, 0) - estimates.get(category, 0),
        }
        for category in COST_CATEGORIES
        if category in estimates or category in actuals
    ]
    total_estimate = sum(estimates.values())
    total_actual = sum(actuals.values())
    return {
        **values.range_fields(start, end),
        "groups": groups,
        **records.money_presentation(estimate=total_estimate, actual=total_actual),
        "variance_cents": total_actual - total_estimate,
        "possessions_costed": sum(int(row["possessions"]) for row in estimate_rows),
    }

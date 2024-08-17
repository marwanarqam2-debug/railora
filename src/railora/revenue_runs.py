"""Allocation runs: one period's frozen revenue split.

Split from :mod:`railora.revenue_allocation` (operators,
agreements, retained revenue) so each module states one register:
agreements say how revenue would be shared, a run freezes how one
period's retained revenue was shared, line by line to the cent.
Approval is a second person and settlement is dated, because
other operators were paid from these lines. The allocation module
re-exports these names, so callers keep one import.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import records, revenue, values
from railora import revenue_allocation as allocation
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.records import insert_register, money_fields
from railora.store import Store

RUN_STATUSES = ("draft", "approved", "settled", "void")

_RUN_TRANSITIONS: Transitions = {
    "draft": ("approved", "void"),
    "approved": ("settled", "void"),
    "settled": (),
    "void": (),
}


@dataclass(frozen=True)
class AllocationRun(records.ReferencedRecord):
    id: int
    reference: str
    period_from: str
    period_to: str
    total_cents: int
    status: str
    approved_by: str | None
    settled_on: str | None
    created_by: str
    line_count: int = 0
    lines_total_cents: int = 0

    presentation_money = (
        ("total", "total_cents"),
        ("lines_total", "lines_total_cents"),
    )

    @property
    def balanced(self) -> bool:
        return self.lines_total_cents == self.total_cents

    def presentation_extra(self) -> values.Report:
        return {**super().presentation_extra(), "balanced": self.balanced}


_RUN_SELECT = (
    "SELECT r.*, (SELECT COUNT(*) FROM allocation_lines l WHERE l.run_id = r.id) "
    "AS line_count, (SELECT COALESCE(SUM(l.amount_cents), 0) "
    "FROM allocation_lines l WHERE l.run_id = r.id) AS lines_total_cents "
    "FROM allocation_runs r "
)
_run_from_row = records.row_factory(AllocationRun)

get_run = records.reference_getter(
    _RUN_SELECT + "WHERE r.reference = ?", _run_from_row, "allocation run"
)

list_runs = records.list_factory(
    _RUN_SELECT,
    _run_from_row,
    "r.period_from, r.reference",
    (records.choice_filter("status", "r.status", RUN_STATUSES, field="status"),),
)


def split_cents(
    total_cents: int, shares: list[tuple[str, int]]
) -> list[tuple[str, int, int]]:
    """Split a total by basis-point shares, exact to the cent.

    Each line takes its share half-up; the rounding remainder --
    never more than a cent per line -- goes to the largest share,
    so lines always sum to the total other operators are paid from.
    """
    lines = [
        (code, share, revenue.share_cents(total_cents, share)) for code, share in shares
    ]
    remainder = total_cents - sum(amount for _code, _share, amount in lines)
    if lines and remainder:
        largest = max(range(len(lines)), key=lambda index: lines[index][1])
        code, share, amount = lines[largest]
        lines[largest] = (code, share, amount + remainder)
    return lines


def build_run(
    store: Store, actor: str | None, period_from: str, period_to: str
) -> AllocationRun:
    """Freeze one period's revenue split under its live agreements.

    Network-wide active agreements covering the whole period must
    sum to the whole 10000bp: a run built on shares summing to
    ninety percent would quietly keep a tenth of everyone's money.
    Leg agreements price individual legs in the reports; the run
    is the network settlement.
    """
    first, last = values.year_range_text(period_from, period_to)
    with store.mutation(actor) as who:
        agreements = [
            agreement
            for agreement in allocation.list_agreements(store, status="active")
            if agreement.network_wide and agreement.covers_period(first, last)
        ]
        if not agreements:
            raise StateError(
                f"no active network-wide agreements cover {first}..{last}",
                code="allocation_no_agreements",
            )
        share_total = sum(agreement.share_bp for agreement in agreements)
        if share_total != 10000:
            raise ConflictError(
                f"active shares covering {first}..{last} sum to {share_total}bp, "
                "not the whole 10000bp",
                code="allocation_shares_incomplete",
            )
        total = allocation.retained_revenue_cents(store, first, last)
        reference = records.new_reference(store, "allocation_runs", "ALR")
        run_id = insert_register(
            store,
            who,
            "allocation_runs",
            (
                "revenue.allocation_run",
                "allocation_run",
                reference,
                f"{first}..{last} {values.format_money(total)} across {len(agreements)} operators",
            ),
            reference,
            period_from=first,
            period_to=last,
            total_cents=total,
            status="draft",
            approved_by=None,
            settled_on=None,
        )
        shares = [(a.operator_code, a.share_bp) for a in agreements]
        for operator_code, share, amount in split_cents(total, shares):
            store.execute(
                "INSERT INTO allocation_lines(run_id, operator_code, share_bp, "
                "amount_cents) VALUES (?, ?, ?, ?)",
                (run_id, operator_code, share, amount),
            )
    return get_run(store, reference)


def set_run_status(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    on_date: str | None = None,
) -> AllocationRun:
    """Approve a run (second person), settle it dated, or void it."""
    wanted = values.require_choice(target, RUN_STATUSES, field="status")
    settled = values.date_or_today(on_date, field="on")
    with store.mutation(actor) as who:
        run = get_run(store, reference)
        require_transition(
            f"allocation run {run.reference}", run.status, wanted, _RUN_TRANSITIONS
        )
        extra: dict[str, object] = {}
        if wanted == "approved":
            if who == run.created_by:
                raise ConflictError(
                    f"allocation run {run.reference} was built by {who}; "
                    "approval takes a second person",
                    code="segregation_of_duties",
                )
            if not run.balanced:
                raise StateError(
                    f"allocation run {run.reference} lines sum to "
                    f"{values.format_money(run.lines_total_cents)} against a total "
                    f"of {values.format_money(run.total_cents)}",
                    code="allocation_unbalanced",
                )
            extra = {"approved_by": who}
        if wanted == "settled":
            extra = {"settled_on": settled.isoformat()}
        records.update_status(
            store,
            who,
            "allocation_runs",
            run.id,
            wanted,
            (
                f"revenue.allocation_{wanted}",
                "allocation_run",
                run.reference,
                f"{run.period_from}..{run.period_to} {values.format_money(run.total_cents)}",
            ),
            extra=extra,
        )
    return get_run(store, reference)


def run_detail(store: Store, reference: str) -> values.Report:
    """One run whole: its frozen lines in share order."""
    run = get_run(store, reference)
    lines = records.dict_rows(
        store,
        "SELECT operator_code, share_bp, amount_cents FROM allocation_lines "
        "WHERE run_id = ? ORDER BY share_bp DESC, operator_code",
        (run.id,),
    )
    for line in lines:
        line.update(money_fields(amount=int(str(line["amount_cents"]))))
    return {**run.to_dict(), "lines": lines, "partial": not run.balanced}

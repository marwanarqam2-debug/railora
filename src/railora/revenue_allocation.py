"""Revenue allocation between operators, forecasts and evasion.

A through ticket rides more than one operator's metals, so its
money is shared under dated agreements: each operator's share of
ticket revenue, network-wide or on one named leg, for a stated
validity. An allocation run freezes one period's split -- total
retained ticket revenue judged from live tickets, lines per
operator summing to the cent, the rounding remainder given to the
largest share so settlement never invents money. Approval is a
second person and settlement is dated, because other operators
were paid from these lines.

Forecasts state what a period should earn on a named basis with a
claimed confidence; actuals are derived from the same retained
revenue judgement, so accuracy is measured, never asserted.
Evasion surveys price the leakage beside them: tickets checked,
tickets invalid, the average fare evaded -- accepted surveys are
the figure management quotes, and the inspection register's own
counts stand next to them in the reports so the estimate can be
challenged against observed checks.

Retained revenue, stated once: a sold or used ticket retains its
price plus class-change and exchange fees; a refunded ticket
retains what the refund ladder kept plus its exchange fee. Gross
sales would flatter every split and forecast that read them.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, revenue, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.revenue_allocation_base import FORECAST_BASES as FORECAST_BASES
from railora.revenue_allocation_base import FORECAST_STATUSES as FORECAST_STATUSES
from railora.revenue_allocation_base import SURVEY_STATUSES as SURVEY_STATUSES
from railora.revenue_forecasts import EvasionSurvey as EvasionSurvey
from railora.revenue_forecasts import ForecastDraft as ForecastDraft
from railora.revenue_forecasts import RevenueForecast as RevenueForecast
from railora.revenue_forecasts import SurveyDraft as SurveyDraft
from railora.revenue_forecasts import create_forecast as create_forecast
from railora.revenue_forecasts import forecast_view as forecast_view
from railora.revenue_forecasts import get_forecast as get_forecast
from railora.revenue_forecasts import get_survey as get_survey
from railora.revenue_forecasts import list_forecasts as list_forecasts
from railora.revenue_forecasts import list_surveys as list_surveys
from railora.revenue_forecasts import record_survey as record_survey
from railora.revenue_forecasts import set_forecast_status as set_forecast_status
from railora.revenue_forecasts import set_survey_status as set_survey_status
from railora.store import Store

OPERATOR_STATUSES = ("active", "inactive")
AGREEMENT_STATUSES = ("draft", "active", "expired", "cancelled")
RUN_STATUSES = ("draft", "approved", "settled", "void")

_AGREEMENT_TRANSITIONS: Transitions = {
    "draft": ("active", "cancelled"),
    "active": ("expired", "cancelled"),
    "expired": (),
    "cancelled": (),
}
_RUN_TRANSITIONS: Transitions = {
    "draft": ("approved", "void"),
    "approved": ("settled", "void"),
    "settled": (),
    "void": (),
}

_RETAINED_SQL = (
    "CASE WHEN t.status = 'refunded' "
    "THEN t.price_cents - COALESCE(t.refund_cents, 0) + t.exchange_fee_cents "
    "ELSE t.price_cents + t.class_change_cents + t.exchange_fee_cents END"
)


def retained_revenue_cents(store: Store, period_from: str, period_to: str) -> int:
    """Retained ticket revenue for services travelling in the period."""
    first, last = values.year_range_text(period_from, period_to)
    return store.scalar_int(
        "SELECT COALESCE(SUM(" + _RETAINED_SQL + "), 0) AS total FROM tickets t "  # noqa: S608
        "JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date BETWEEN ? AND ?",
        (first, last),
        "total",
    )


def ticket_count(store: Store, period_from: str, period_to: str) -> int:
    """Live (sold or used) tickets travelling in the period."""
    first, last = values.year_range_text(period_from, period_to)
    return store.scalar_int(
        "SELECT COUNT(*) AS n FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date BETWEEN ? AND ? AND t.status IN ('sold', 'used')",
        (first, last),
        "n",
    )


@dataclass(frozen=True)
class RevenueOperator(records.Record):
    code: str
    name: str
    status: str
    created_by: str
    active_agreements: int = 0
    allocated_cents: int = 0

    presentation_money = (("allocated", "allocated_cents"),)


_OPERATOR_SELECT = (
    "SELECT o.*, (SELECT COUNT(*) FROM allocation_agreements g "
    "WHERE g.operator_code = o.code AND g.status = 'active') AS active_agreements, "
    "(SELECT COALESCE(SUM(l.amount_cents), 0) FROM allocation_lines l "
    "JOIN allocation_runs r ON r.id = l.run_id "
    "WHERE l.operator_code = o.code AND r.status IN ('approved', 'settled')) "
    "AS allocated_cents FROM revenue_operators o "
)
_operator_from_row = records.row_factory(RevenueOperator)

get_operator = records.key_getter(
    _OPERATOR_SELECT + "WHERE o.code = ?",
    _operator_from_row,
    "revenue operator",
    prepare=lambda code: values.require_code(str(code), field="operator code"),
)

list_operators = records.list_factory(
    _OPERATOR_SELECT,
    _operator_from_row,
    "o.code",
    (records.choice_filter("status", "o.status", OPERATOR_STATUSES, field="status"),),
)


def operator_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional operator filter, validated when given."""
    return get_operator(store, code).code if code else None


def create_operator(store: Store, actor: str | None, code: str, *, name: str) -> RevenueOperator:
    """Register an operator sharing through-ticket revenue."""
    operator_code = values.require_code(code, field="operator code")
    heading = values.require_text(name, field="operator name", max_length=200)
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM revenue_operators WHERE code = ?", (operator_code,)):
            raise ConflictError(
                f"revenue operator {operator_code} already exists",
                code="operator_exists",
            )
        store.insert_audited(
            who,
            "INSERT INTO revenue_operators(code, name, status, created_by, created_at) "
            "VALUES (?, ?, 'active', ?, ?)",
            (operator_code, heading),
            ("revenue.operator_create", "revenue_operator", operator_code, heading),
        )
    return get_operator(store, operator_code)


def set_operator_status(store: Store, actor: str | None, code: str, target: str) -> RevenueOperator:
    """Deactivate an operator with no live agreements, or reactivate."""
    wanted = values.require_choice(target, OPERATOR_STATUSES, field="status")
    with store.mutation(actor) as who:
        operator = get_operator(store, code)
        if operator.status == wanted:
            raise StateError(
                f"operator {operator.code} is already {wanted}",
                code="operator_status_unchanged",
            )
        if wanted == "inactive" and operator.active_agreements:
            raise StateError(
                f"operator {operator.code} holds {operator.active_agreements} "
                "active agreement(s); expire them first",
                code="operator_agreements_live",
            )
        store.execute(
            "UPDATE revenue_operators SET status = ? WHERE code = ?",
            (wanted, operator.code),
        )
        store.audit(
            who, f"revenue.operator_{wanted}", "revenue_operator", operator.code, operator.name
        )
    return get_operator(store, code)


@dataclass(frozen=True)
class AllocationAgreement(records.ReferencedRecord):
    id: int
    reference: str
    operator_code: str
    origin_code: str | None
    destination_code: str | None
    share_bp: int
    valid_from: str
    valid_to: str
    status: str
    created_by: str

    @property
    def network_wide(self) -> bool:
        return self.origin_code is None and self.destination_code is None

    def covers_period(self, period_from: str, period_to: str) -> bool:
        return self.valid_from <= period_from and self.valid_to >= period_to

    def presentation_extra(self) -> values.Report:
        return {**super().presentation_extra(), "network_wide": self.network_wide}


_agreement_from_row = records.row_factory(AllocationAgreement)

get_agreement = records.reference_getter(
    "SELECT * FROM allocation_agreements WHERE reference = ?",
    _agreement_from_row,
    "allocation agreement",
)

list_agreements = records.list_factory(
    "SELECT * FROM allocation_agreements ",
    _agreement_from_row,
    "valid_from, operator_code, reference",
    (
        records.store_filter("operator_code", "operator_code", operator_code_or_none),
        records.choice_filter("status", "status", AGREEMENT_STATUSES, field="status"),
    ),
)


@dataclass(frozen=True)
class AgreementDraft:
    """An allocation agreement as the revenue desk states it."""

    operator_code: str
    share_bp: int
    valid_from: str
    valid_to: str
    origin_code: str | None = None
    destination_code: str | None = None


def create_agreement(store: Store, actor: str | None, draft: AgreementDraft) -> AllocationAgreement:
    """Draft one operator's dated share of ticket revenue."""
    share = values.int_range(draft.share_bp, "share_bp", 1, 10000)
    first = values.parse_date(draft.valid_from, field="valid_from")
    last = values.parse_date(draft.valid_to, field="valid_to")
    if last < first:
        raise ConflictError(
            f"agreement ends {last} before it starts {first}",
            code="agreement_validity",
        )
    if bool(draft.origin_code) != bool(draft.destination_code):
        raise ConflictError(
            "a leg agreement names both stations or neither",
            code="agreement_leg",
        )
    with store.mutation(actor) as who:
        operator = get_operator(store, draft.operator_code)
        if operator.status != "active":
            raise StateError(
                f"operator {operator.code} is inactive; no new agreements",
                code="operator_inactive",
            )
        origin = network.get_station(store, draft.origin_code).code if draft.origin_code else None
        destination = (
            network.get_station(store, draft.destination_code).code
            if draft.destination_code
            else None
        )
        if origin and destination:
            values.require_distinct_stations(origin, destination)
        reference = records.new_reference(store, "allocation_agreements", "AGR")
        records.insert_register(
            store,
            who,
            "allocation_agreements",
            {
                "reference": reference,
                "operator_code": operator.code,
                "origin_code": origin,
                "destination_code": destination,
                "share_bp": share,
                "valid_from": first.isoformat(),
                "valid_to": last.isoformat(),
                "status": "draft",
            },
            (
                "revenue.agreement_create",
                "allocation_agreement",
                reference,
                f"{operator.code} {share}bp {first}..{last}",
            ),
        )
    return get_agreement(store, reference)


def set_agreement_status(
    store: Store, actor: str | None, reference: str, target: str
) -> AllocationAgreement:
    """Activate an agreement (second person, no live overlap) or end it.

    One operator holds one live share per scope at a time: an
    overlapping active agreement for the same operator and leg
    would double-count its slice of every run.
    """
    wanted = values.require_choice(target, AGREEMENT_STATUSES, field="status")
    spec = records.TransitionSpec(
        statuses=AGREEMENT_STATUSES,
        transitions=_AGREEMENT_TRANSITIONS,
        table="allocation_agreements",
        label="allocation agreement",
        action_prefix="revenue.agreement",
        entity="allocation_agreement",
    )

    def guard(who: str, agreement: AllocationAgreement, wanted_status: str) -> None:
        if wanted_status != "active":
            return
        if who == agreement.created_by:
            raise ConflictError(
                f"agreement {agreement.reference} was drafted by {who}; "
                "activation takes a second person",
                code="segregation_of_duties",
            )
        for other in list_agreements(store, operator_code=agreement.operator_code, status="active"):
            same_scope = (other.origin_code, other.destination_code) == (
                agreement.origin_code,
                agreement.destination_code,
            )
            overlaps = (
                other.valid_from <= agreement.valid_to and agreement.valid_from <= other.valid_to
            )
            if same_scope and overlaps:
                raise ConflictError(
                    f"operator {agreement.operator_code} already holds active "
                    f"agreement {other.reference} over that scope and period",
                    code="agreement_overlap",
                )

    return spec.move(
        store,
        actor,
        wanted,
        lambda: get_agreement(store, reference),
        lambda agreement, _wanted: (
            f"{agreement.operator_code} {agreement.share_bp}bp "
            f"{agreement.valid_from}..{agreement.valid_to}"
        ),
        guard=guard,
    )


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


def split_cents(total_cents: int, shares: list[tuple[str, int]]) -> list[tuple[str, int, int]]:
    """Split a total by basis-point shares, exact to the cent.

    Each line takes its share half-up; the rounding remainder --
    never more than a cent per line -- goes to the largest share,
    so lines always sum to the total other operators are paid from.
    """
    lines = [(code, share, revenue.share_cents(total_cents, share)) for code, share in shares]
    remainder = total_cents - sum(amount for _code, _share, amount in lines)
    if lines and remainder:
        largest = max(range(len(lines)), key=lambda index: lines[index][1])
        code, share, amount = lines[largest]
        lines[largest] = (code, share, amount + remainder)
    return lines


def build_run(store: Store, actor: str | None, period_from: str, period_to: str) -> AllocationRun:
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
            for agreement in list_agreements(store, status="active")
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
        total = retained_revenue_cents(store, first, last)
        reference = records.new_reference(store, "allocation_runs", "ALR")
        run_id = records.insert_register(
            store,
            who,
            "allocation_runs",
            {
                "reference": reference,
                "period_from": first,
                "period_to": last,
                "total_cents": total,
                "status": "draft",
                "approved_by": None,
                "settled_on": None,
            },
            (
                "revenue.allocation_run",
                "allocation_run",
                reference,
                f"{first}..{last} {values.format_money(total)} across {len(agreements)} operators",
            ),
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
    store: Store, actor: str | None, reference: str, target: str, on_date: str | None = None
) -> AllocationRun:
    """Approve a run (second person), settle it dated, or void it."""
    wanted = values.require_choice(target, RUN_STATUSES, field="status")
    settled = values.date_or_today(on_date, field="on")
    with store.mutation(actor) as who:
        run = get_run(store, reference)
        require_transition(f"allocation run {run.reference}", run.status, wanted, _RUN_TRANSITIONS)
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
        columns = {"status": wanted, **extra}
        assignments = ", ".join(f"{column} = ?" for column in columns)
        store.execute(
            f"UPDATE allocation_runs SET {assignments} WHERE id = ?",  # noqa: S608
            (*columns.values(), run.id),
        )
        store.audit(
            who,
            f"revenue.allocation_{wanted}",
            "allocation_run",
            run.reference,
            f"{run.period_from}..{run.period_to} {values.format_money(run.total_cents)}",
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
        line.update(records.money_presentation(amount=int(str(line["amount_cents"]))))
    return {**run.to_dict(), "lines": lines, "partial": not run.balanced}

"""Capital programmes, programme years and funding tranches.

A programme is a named span of years appraised at one discount
rate: draft while it is being assembled, active once a second
person approves it, closed when its years are done. Each year of
the span carries one budget with a contingency held back in basis
points; money is allocated against the budget net of contingency,
so a year cannot quietly spend its own safety margin. Funding
arrives as tranches pledged against a year from a named source --
grant, loan, operating surplus or reserve -- and only a tranche
confirmed by a second person may fund an allocation. A tranche
that reaches its expiry unconfirmed or undrawn is dead money and
says so.

Appraisal arithmetic lives here because every candidate, deferral
and whole-life judgement discounts the same way: integer cents,
integer basis points, present value by repeated exact division,
never a float. Tranches live in :mod:`railora.capital_funding`, candidates
in :mod:`railora.capital_candidates`, reporting in
:mod:`railora.capital_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import observability, records, values
from railora.capital_years import YEAR_STATUSES as YEAR_STATUSES
from railora.capital_years import ProgrammeYear as ProgrammeYear
from railora.capital_years import get_year as get_year
from railora.capital_years import list_years as list_years
from railora.capital_years import set_year_budget as set_year_budget
from railora.capital_years import set_year_status as set_year_status
from railora.errors import (
    ConflictError,
    StateError,
    Transitions,
)
from railora.records import money_fields
from railora.store import Store, utc_now_iso

PROGRAMME_STATUSES = ("draft", "active", "closed")
TRANCHE_SOURCES = ("grant", "loan", "operating", "reserve")
TRANCHE_STATUSES = ("pledged", "confirmed", "drawn", "expired", "cancelled")
DEFAULT_DISCOUNT_RATE_BP = 350
DEFAULT_CONTINGENCY_BP = 1000
MAX_PROGRAMME_YEARS = 31

_PROGRAMME_TRANSITIONS: Transitions = {
    "draft": ("active",),
    "active": ("closed",),
    "closed": (),
}


def reprofile_budget(
    store: Store,
    actor: str | None,
    programme_code: str,
    *,
    from_year: int,
    to_year: int,
    amount_cents: int,
    reason: str = "",
) -> values.Report:
    """Move budget between two planned years of one programme.

    Reprofiling is how a programme answers a slipped renewal
    without restating the whole envelope: the total is unchanged,
    only its shape moves. Both years must still be planned -- a
    frozen year is a promise other people planned against -- and
    the giving year may not give away money already allocated
    against it net of contingency. The reason rides the audit
    row, so the shape's history stays readable.
    """
    amount = values.int_range(amount_cents, "amount_cents", 1, 10**11)
    why = values.note_text(reason)
    if from_year == to_year:
        raise ConflictError(
            "reprofiling moves budget between two different years",
            code="reprofile_same_year",
        )
    with store.mutation(actor) as who:
        programme = get_programme(store, programme_code)
        if programme.status == "closed":
            raise StateError(
                f"programme {programme.code} is closed", code="programme_closed"
            )
        giving = get_year(store, programme.code, from_year)
        receiving = get_year(store, programme.code, to_year)
        for year in (giving, receiving):
            if year.status != "planned":
                raise StateError(
                    f"{programme.code} {year.year} is {year.status} and cannot be reprofiled",
                    code="programme_year_frozen",
                )
        shrunk = giving.budget_cents - amount
        allocatable = shrunk - (shrunk * giving.contingency_bp + 5000) // 10000
        if allocatable < giving.allocated_cents:
            raise ConflictError(
                f"{programme.code} {from_year} holds "
                f"{values.format_money(giving.allocated_cents)} allocated against "
                f"{values.format_money(giving.allocatable_cents)} allocatable; "
                f"moving {values.format_money(amount)} would strand commitments",
                code="reprofile_below_allocated",
            )
        store.execute(
            "UPDATE programme_years SET budget_cents = budget_cents - ? "
            "WHERE programme_code = ? AND year = ?",
            (amount, programme.code, from_year),
        )
        store.execute(
            "UPDATE programme_years SET budget_cents = budget_cents + ? "
            "WHERE programme_code = ? AND year = ?",
            (amount, programme.code, to_year),
        )
        store.audit(
            who,
            "capital.reprofile",
            "capital_programme",
            programme.code,
            f"{values.format_money(amount)} {from_year}->{to_year}"
            + (f": {why}" if why else ""),
        )
    return {
        "programme_code": programme_code,
        "from_year": get_year(store, programme_code, from_year).to_dict(),
        "to_year": get_year(store, programme_code, to_year).to_dict(),
        **money_fields(moved=amount),
        "reason": why or None,
    }


def present_value_cents(amount_cents: int, years: int, rate_bp: int) -> int:
    """``amount_cents`` discounted ``years`` at ``rate_bp``, exact cents.

    Each year divides by ``(10000 + rate_bp) / 10000`` with the
    remainder carried as a fraction of a cent until the end, so a
    thirty-year appraisal loses nothing to repeated rounding and a
    planner can reproduce the figure by hand.
    """
    if years <= 0 or rate_bp == 0:
        return amount_cents
    numerator: int = amount_cents * 10000**years
    denominator: int = (10000 + rate_bp) ** years
    return (numerator * 2 + denominator) // (2 * denominator)


def annuity_present_value_cents(annual_cents: int, years: int, rate_bp: int) -> int:
    """Present value of ``annual_cents`` received at each year end."""
    return sum(
        present_value_cents(annual_cents, year, rate_bp) for year in range(1, years + 1)
    )


def benefit_cost_tenths(benefit_cents: int, cost_cents: int) -> int:
    """Benefit over cost in exact tenths; zero cost judges as zero."""
    if cost_cents <= 0:
        return 0
    return (benefit_cents * 10 * 2 + cost_cents) // (2 * cost_cents)


def payback_years_tenths(cost_cents: int, annual_benefit_cents: int) -> int | None:
    """Simple payback in tenths of a year; None when benefit is zero."""
    if annual_benefit_cents <= 0:
        return None
    return (cost_cents * 10 * 2 + annual_benefit_cents) // (2 * annual_benefit_cents)


@dataclass(frozen=True)
class Programme(records.Record):
    code: str
    name: str
    starts_year: int
    ends_year: int
    discount_rate_bp: int
    status: str
    approved_by: str | None
    closed_on: str | None
    created_by: str
    years_budgeted: int = 0
    budget_cents: int = 0

    presentation_money = (("budget", "budget_cents"),)

    @property
    def span_years(self) -> int:
        return self.ends_year - self.starts_year + 1

    def presentation_extra(self) -> values.Report:
        return {**super().presentation_extra(), "span_years": self.span_years}

    def covers(self, year: int) -> bool:
        return self.starts_year <= year <= self.ends_year


_PROGRAMME_SELECT = (
    "SELECT p.*, (SELECT COUNT(*) FROM programme_years y "
    "WHERE y.programme_code = p.code) AS years_budgeted, "
    "(SELECT COALESCE(SUM(y.budget_cents), 0) FROM programme_years y "
    "WHERE y.programme_code = p.code) AS budget_cents "
    "FROM capital_programmes p "
)
_programme_from_row = records.row_factory(Programme)

get_programme = records.key_getter(
    _PROGRAMME_SELECT + "WHERE p.code = ?",
    _programme_from_row,
    "capital programme",
    prepare=lambda code: values.require_code(str(code), field="programme code"),
)

list_programmes = records.list_factory(
    _PROGRAMME_SELECT,
    _programme_from_row,
    "p.starts_year, p.code",
    (records.choice_filter("status", "p.status", PROGRAMME_STATUSES, field="status"),),
)


def programme_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional programme filter, validated when given."""
    return get_programme(store, code).code if code else None


def create_programme(
    store: Store,
    actor: str | None,
    code: str,
    *,
    name: str,
    starts_year: int,
    ends_year: int,
    discount_rate_bp: int = DEFAULT_DISCOUNT_RATE_BP,
) -> Programme:
    """Open a draft capital programme over a span of years."""
    programme_code = values.require_code(code, field="programme code")
    heading = values.require_text(name, field="programme name", max_length=200)
    first = values.int_range(starts_year, "starts_year", 2000, 2100)
    last = values.int_range(ends_year, "ends_year", 2000, 2100)
    if last < first:
        raise ConflictError(
            f"programme ends {last} before it starts {first}", code="programme_span"
        )
    if last - first + 1 > MAX_PROGRAMME_YEARS:
        raise ConflictError(
            f"a programme spans at most {MAX_PROGRAMME_YEARS} years, got {last - first + 1}",
            code="programme_span",
        )
    rate = values.int_range(discount_rate_bp, "discount_rate_bp", 0, 2000)
    with store.mutation(actor) as who:
        if store.fetchone(
            "SELECT code FROM capital_programmes WHERE code = ?", (programme_code,)
        ):
            raise ConflictError(
                f"capital programme {programme_code} already exists",
                code="programme_exists",
            )
        store.execute(
            "INSERT INTO capital_programmes(code, name, starts_year, ends_year, "
            "discount_rate_bp, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'draft', ?, ?)",
            (programme_code, heading, first, last, rate, who, utc_now_iso()),
        )
        store.audit(
            who,
            "capital.programme_create",
            "capital_programme",
            programme_code,
            f"{first}-{last} at {rate}bp",
        )
    observability.log_mutation(
        "capital.programme_created", "capital_programme", programme_code, actor
    )
    return get_programme(store, programme_code)


def set_programme_status(
    store: Store,
    actor: str | None,
    code: str,
    target: str,
    *,
    on_date: str | None = None,
) -> Programme:
    """Approve a draft programme or close an active one, second person."""

    def guard(who: str, programme: Programme, wanted: str) -> None:
        if who == programme.created_by:
            raise ConflictError(
                f"programme {programme.code} was created by {who}; "
                "approval and closure take a second person",
                code="segregation_of_duties",
            )
        if wanted == "active" and programme.years_budgeted < programme.span_years:
            raise StateError(
                f"programme {programme.code} budgets {programme.years_budgeted} of "
                f"{programme.span_years} years; budget every year before approval",
                code="programme_years_missing",
            )
        if wanted == "closed":
            open_candidates = store.scalar_int(
                "SELECT COUNT(*) AS total FROM renewal_candidates "
                "WHERE programme_code = ? AND status IN ('proposed', 'approved', 'deferred')",
                (programme.code,),
                "total",
            )
            if open_candidates:
                raise StateError(
                    f"programme {programme.code} still holds {open_candidates} open "
                    "candidate(s); settle them before closure",
                    code="programme_open_candidates",
                )

    def extra(who: str, _programme: Programme, wanted: str) -> dict[str, object]:
        if wanted == "active":
            return {"approved_by": who}
        return {"closed_on": values.date_or_today(on_date, field="on").isoformat()}

    capital_programme_spec = records.TransitionSpec.code(
        PROGRAMME_STATUSES,
        _PROGRAMME_TRANSITIONS,
        "capital_programmes",
        "capital programme",
        "capital.programme",
    )
    return capital_programme_spec.move_code(
        store,
        actor,
        target,
        lambda: get_programme(store, code),
        lambda programme, _w: programme.name,
        guard,
        extra,
    )

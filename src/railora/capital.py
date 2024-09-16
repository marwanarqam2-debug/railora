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

from railora import records, values
from railora.errors import (
    ConflictError,
    NotFoundError,
    StateError,
    Transitions,
    require_transition,
)
from railora.store import Store, utc_now_iso

PROGRAMME_STATUSES = ("draft", "active", "closed")
YEAR_STATUSES = ("planned", "frozen", "closed")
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
_YEAR_TRANSITIONS: Transitions = {
    "planned": ("frozen", "closed"),
    "frozen": ("planned", "closed"),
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
            raise StateError(f"programme {programme.code} is closed", code="programme_closed")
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
            f"{values.format_money(amount)} {from_year}->{to_year}" + (f": {why}" if why else ""),
        )
    return {
        "programme_code": programme_code,
        "from_year": get_year(store, programme_code, from_year).to_dict(),
        "to_year": get_year(store, programme_code, to_year).to_dict(),
        **records.money_presentation(moved=amount),
        "reason": why or None,
    }


_YEAR_SPEC = records.TransitionSpec(
    statuses=YEAR_STATUSES,
    transitions=_YEAR_TRANSITIONS,
    table="programme_years",
    label="programme year",
    action_prefix="capital.year",
    entity="programme_year",
)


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
    return sum(present_value_cents(annual_cents, year, rate_bp) for year in range(1, years + 1))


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
        if store.fetchone("SELECT code FROM capital_programmes WHERE code = ?", (programme_code,)):
            raise ConflictError(
                f"capital programme {programme_code} already exists", code="programme_exists"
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
    return get_programme(store, programme_code)


def set_programme_status(
    store: Store, actor: str | None, code: str, target: str, *, on_date: str | None = None
) -> Programme:
    """Approve a draft programme or close an active one, second person."""
    wanted = values.require_choice(target, PROGRAMME_STATUSES, field="status")
    with store.mutation(actor) as who:
        programme = get_programme(store, code)
        require_transition(
            f"capital programme {programme.code}",
            programme.status,
            wanted,
            _PROGRAMME_TRANSITIONS,
        )
        if who == programme.created_by:
            raise ConflictError(
                f"programme {programme.code} was created by {who}; "
                "approval and closure take a second person",
                code="segregation_of_duties",
            )
        extra: dict[str, object] = {}
        if wanted == "active":
            if programme.years_budgeted < programme.span_years:
                raise StateError(
                    f"programme {programme.code} budgets {programme.years_budgeted} of "
                    f"{programme.span_years} years; budget every year before approval",
                    code="programme_years_missing",
                )
            extra = {"approved_by": who}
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
            extra = {"closed_on": values.date_or_today(on_date, field="on").isoformat()}
        columns = {"status": wanted, **extra}
        assignments = ", ".join(f"{column} = ?" for column in columns)
        store.execute(
            f"UPDATE capital_programmes SET {assignments} WHERE code = ?",  # noqa: S608
            (*columns.values(), programme.code),
        )
        store.audit(
            who,
            f"capital.programme_{wanted}",
            "capital_programme",
            programme.code,
            programme.name,
        )
    return get_programme(store, code)


@dataclass(frozen=True)
class ProgrammeYear(records.Record):
    id: int
    programme_code: str
    year: int
    budget_cents: int
    contingency_bp: int
    status: str
    created_by: str
    allocated_cents: int = 0
    funded_cents: int = 0

    presentation_drop = ("id",)
    presentation_money = (
        ("budget", "budget_cents"),
        ("allocated", "allocated_cents"),
        ("funded", "funded_cents"),
    )

    @property
    def contingency_cents(self) -> int:
        """The held-back slice of the budget, exact cents."""
        return (self.budget_cents * self.contingency_bp + 5000) // 10000

    @property
    def allocatable_cents(self) -> int:
        return self.budget_cents - self.contingency_cents

    @property
    def headroom_cents(self) -> int:
        return self.allocatable_cents - self.allocated_cents

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "allocatable_cents": self.allocatable_cents,
            **records.money_presentation(
                contingency=self.contingency_cents, headroom=self.headroom_cents
            ),
            "over_allocated": self.headroom_cents < 0,
        }


_YEAR_SELECT = (
    "SELECT y.*, (SELECT COALESCE(SUM(a.amount_cents), 0) FROM capital_allocations a "
    "WHERE a.programme_code = y.programme_code AND a.year = y.year "
    "AND a.status IN ('allocated', 'spent')) AS allocated_cents, "
    "(SELECT COALESCE(SUM(t.amount_cents), 0) FROM funding_tranches t "
    "WHERE t.programme_code = y.programme_code AND t.year = y.year "
    "AND t.status IN ('confirmed', 'drawn')) AS funded_cents "
    "FROM programme_years y "
)
_year_from_row = records.row_factory(ProgrammeYear)


def get_year(store: Store, programme_code: str, year: int) -> ProgrammeYear:
    programme = get_programme(store, programme_code)
    row = store.fetchone(
        _YEAR_SELECT + "WHERE y.programme_code = ? AND y.year = ?",
        (programme.code, year),
    )
    if row is None:
        raise NotFoundError(
            f"programme {programme.code} has no budget for {year}",
            code="programme_year_not_found",
        )
    return _year_from_row(row)


list_years = records.list_factory(
    _YEAR_SELECT,
    _year_from_row,
    "y.programme_code, y.year",
    (
        records.store_filter("programme_code", "y.programme_code", programme_code_or_none),
        records.choice_filter("status", "y.status", YEAR_STATUSES, field="status"),
        records.value_filter("year", "y.year"),
    ),
)


def set_year_budget(
    store: Store,
    actor: str | None,
    programme_code: str,
    year: int,
    *,
    budget_cents: int,
    contingency_bp: int = DEFAULT_CONTINGENCY_BP,
) -> ProgrammeYear:
    """State or restate one programme year's budget and contingency.

    A frozen or closed year refuses restatement, and a budget may
    not shrink below what the year has already allocated net of
    contingency -- committed money is not uncommitted by editing
    the envelope around it.
    """
    budget = values.int_range(budget_cents, "budget_cents", 0, 10**11)
    contingency = values.int_range(contingency_bp, "contingency_bp", 0, 5000)
    wanted_year = values.int_range(year, "year", 2000, 2100)
    with store.mutation(actor) as who:
        programme = get_programme(store, programme_code)
        if programme.status == "closed":
            raise StateError(f"programme {programme.code} is closed", code="programme_closed")
        if not programme.covers(wanted_year):
            raise ConflictError(
                f"{wanted_year} sits outside programme {programme.code} "
                f"({programme.starts_year}-{programme.ends_year})",
                code="programme_year_outside",
            )
        existing = store.fetchone(
            _YEAR_SELECT + "WHERE y.programme_code = ? AND y.year = ?",
            (programme.code, wanted_year),
        )
        if existing is not None:
            current = _year_from_row(existing)
            if current.status != "planned":
                raise StateError(
                    f"{programme.code} {wanted_year} is {current.status} and cannot be restated",
                    code="programme_year_frozen",
                )
            allocatable = budget - (budget * contingency + 5000) // 10000
            if allocatable < current.allocated_cents:
                raise ConflictError(
                    f"budget {values.format_money(budget)} net of contingency leaves "
                    f"{values.format_money(allocatable)} against "
                    f"{values.format_money(current.allocated_cents)} already allocated",
                    code="programme_year_below_allocated",
                )
            store.execute(
                "UPDATE programme_years SET budget_cents = ?, contingency_bp = ? "
                "WHERE programme_code = ? AND year = ?",
                (budget, contingency, programme.code, wanted_year),
            )
        else:
            records.insert_register(
                store,
                who,
                "programme_years",
                {
                    "programme_code": programme.code,
                    "year": wanted_year,
                    "budget_cents": budget,
                    "contingency_bp": contingency,
                    "status": "planned",
                },
                (
                    "capital.year_budget",
                    "programme_year",
                    f"{programme.code}/{wanted_year}",
                    values.format_money(budget),
                ),
            )
            return get_year(store, programme.code, wanted_year)
        store.audit(
            who,
            "capital.year_budget",
            "programme_year",
            f"{programme.code}/{wanted_year}",
            values.format_money(budget),
        )
    return get_year(store, programme_code, wanted_year)


def set_year_status(
    store: Store, actor: str | None, programme_code: str, year: int, target: str
) -> ProgrammeYear:
    """Freeze, reopen or close one programme year."""
    return _YEAR_SPEC.move(
        store,
        actor,
        target,
        lambda: get_year(store, programme_code, year),
        lambda row, _wanted: values.format_money(row.budget_cents),
        entity_id=lambda row: f"{row.programme_code}/{row.year}",
    )

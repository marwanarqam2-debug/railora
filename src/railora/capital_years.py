"""Programme years: one budget per year of a capital programme.

Split from :mod:`railora.capital` (programmes and appraisal
arithmetic) so each module states one register: a programme is
the named span, a year is its budget with a contingency held back
in basis points, allocated against net of that contingency so a
year cannot quietly spend its own safety margin. The capital
module re-exports these names, so callers keep one import; the
programme lookup itself stays there and is read at call time.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import capital, records, values
from railora.errors import ConflictError, NotFoundError, StateError, Transitions
from railora.records import insert_register, money_fields, store_filter
from railora.store import Store

YEAR_STATUSES = ("planned", "frozen", "closed")

_YEAR_TRANSITIONS: Transitions = {
    "planned": ("frozen", "closed"),
    "frozen": ("planned", "closed"),
    "closed": (),
}

_YEAR_SPEC = records.TransitionSpec(
    statuses=YEAR_STATUSES,
    transitions=_YEAR_TRANSITIONS,
    table="programme_years",
    label="programme year",
    action_prefix="capital.year",
    entity="programme_year",
)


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
            **money_fields(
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
    programme = capital.get_programme(store, programme_code)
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
        store_filter(
            "programme_code",
            "y.programme_code",
            lambda store, code: capital.programme_code_or_none(store, code),
        ),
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
    contingency_bp: int | None = None,
) -> ProgrammeYear:
    """State or restate one programme year's budget and contingency.

    A frozen or closed year refuses restatement, and a budget may
    not shrink below what the year has already allocated net of
    contingency -- committed money is not uncommitted by editing
    the envelope around it.
    """
    budget = values.int_range(budget_cents, "budget_cents", 0, 10**11)
    contingency = values.int_range(
        capital.DEFAULT_CONTINGENCY_BP if contingency_bp is None else contingency_bp,
        "contingency_bp",
        0,
        5000,
    )
    wanted_year = values.int_range(year, "year", 2000, 2100)
    with store.mutation(actor) as who:
        programme = capital.get_programme(store, programme_code)
        if programme.status == "closed":
            raise StateError(
                f"programme {programme.code} is closed", code="programme_closed"
            )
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
            insert_register(
                store,
                who,
                "programme_years",
                (
                    "capital.year_budget",
                    "programme_year",
                    f"{programme.code}/{wanted_year}",
                    values.format_money(budget),
                ),
                programme_code=programme.code,
                year=wanted_year,
                budget_cents=budget,
                contingency_bp=contingency,
                status="planned",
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

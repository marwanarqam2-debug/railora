"""Funding tranches and the programme board.

Money arrives as tranches pledged against a programme year from a
named source -- grant, loan, operating surplus or reserve -- and
only a tranche confirmed by a second person may fund an
allocation. A tranche holding live allocations can neither expire
nor cancel until they are released. The programme board gathers
years, tranches and candidates into the one answer a funding
round reads. Programmes and years live in :mod:`railora.capital`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import capital, records, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store

TRANCHE_SOURCES = capital.TRANCHE_SOURCES
TRANCHE_STATUSES = capital.TRANCHE_STATUSES

_TRANCHE_TRANSITIONS: Transitions = {
    "pledged": ("confirmed", "expired", "cancelled"),
    "confirmed": ("drawn", "expired", "cancelled"),
    "drawn": (),
    "expired": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class FundingTranche(records.ReferencedRecord):
    id: int
    reference: str
    programme_code: str
    year: int
    source: str
    amount_cents: int
    status: str
    expires_on: str | None
    confirmed_by: str | None
    note: str
    created_by: str
    allocated_cents: int = 0

    presentation_money = (("amount", "amount_cents"), ("allocated", "allocated_cents"))

    @property
    def unallocated_cents(self) -> int:
        return self.amount_cents - self.allocated_cents

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "unallocated_cents": self.unallocated_cents,
            "unallocated": values.format_money(self.unallocated_cents),
        }


_TRANCHE_SELECT = (
    "SELECT t.*, (SELECT COALESCE(SUM(a.amount_cents), 0) FROM capital_allocations a "
    "WHERE a.tranche_id = t.id AND a.status IN ('allocated', 'spent')) "
    "AS allocated_cents FROM funding_tranches t "
)
_tranche_from_row = records.row_factory(FundingTranche)

get_tranche = records.reference_getter(
    _TRANCHE_SELECT + "WHERE t.reference = ?", _tranche_from_row, "funding tranche"
)

list_tranches = records.list_factory(
    _TRANCHE_SELECT,
    _tranche_from_row,
    "t.programme_code, t.year, t.reference",
    (
        records.store_filter("programme_code", "t.programme_code", capital.programme_code_or_none),
        *records.choice_filters(
            ("status", "t.status", TRANCHE_STATUSES),
            ("source", "t.source", TRANCHE_SOURCES),
        ),
        records.value_filter("year", "t.year"),
    ),
)


@dataclass(frozen=True)
class TrancheDraft:
    """A funding tranche as the programme states it."""

    programme_code: str
    year: int
    source: str
    amount_cents: int
    expires_on: str | None = None
    note: str = ""


def pledge_tranche(store: Store, actor: str | None, draft: TrancheDraft) -> FundingTranche:
    """Pledge one tranche of funding against a programme year."""
    source = values.require_choice(draft.source, TRANCHE_SOURCES, field="source")
    amount = values.int_range(draft.amount_cents, "amount_cents", 1, 10**11)
    expires = values.date_or_none(draft.expires_on, field="expires_on")
    note = values.note_text(draft.note)
    with store.mutation(actor) as who:
        programme = capital.get_programme(store, draft.programme_code)
        if programme.status == "closed":
            raise StateError(f"programme {programme.code} is closed", code="programme_closed")
        year = capital.get_year(store, programme.code, draft.year)
        if year.status == "closed":
            raise StateError(
                f"{programme.code} {year.year} is closed", code="programme_year_closed"
            )
        reference = records.new_reference(store, "funding_tranches", "FTR")
        records.insert_register(
            store,
            who,
            "funding_tranches",
            {
                "reference": reference,
                "programme_code": programme.code,
                "year": year.year,
                "source": source,
                "amount_cents": amount,
                "status": "pledged",
                "expires_on": expires,
                "note": note,
            },
            (
                "capital.tranche_pledge",
                "funding_tranche",
                reference,
                f"{source} {values.format_money(amount)} for {programme.code}/{year.year}",
            ),
        )
    return get_tranche(store, reference)


def set_tranche_status(
    store: Store, actor: str | None, reference: str, target: str
) -> FundingTranche:
    """Confirm, draw, expire or cancel a tranche.

    Confirmation is a second person: whoever pledged the money does
    not also vouch for it. A tranche holding live allocations can
    neither expire nor cancel until they are released.
    """
    wanted = values.require_choice(target, TRANCHE_STATUSES, field="status")
    with store.mutation(actor) as who:
        tranche = get_tranche(store, reference)
        require_transition(
            f"funding tranche {tranche.reference}",
            tranche.status,
            wanted,
            _TRANCHE_TRANSITIONS,
        )
        if wanted == "confirmed" and who == tranche.created_by:
            raise ConflictError(
                f"tranche {tranche.reference} was pledged by {who}; "
                "confirmation takes a second person",
                code="segregation_of_duties",
            )
        if wanted in ("expired", "cancelled") and tranche.allocated_cents:
            raise StateError(
                f"tranche {tranche.reference} still funds "
                f"{values.format_money(tranche.allocated_cents)} of allocations; "
                "release them first",
                code="tranche_allocated",
            )
        extra: dict[str, object] = {"confirmed_by": who} if wanted == "confirmed" else {}
        records.update_status(
            store,
            who,
            "funding_tranches",
            tranche.id,
            wanted,
            (
                f"capital.tranche_{wanted}",
                "funding_tranche",
                tranche.reference,
                f"{tranche.source} {values.format_money(tranche.amount_cents)}",
            ),
            extra,
        )
    return get_tranche(store, reference)


def programme_board(store: Store, code: str) -> values.Report:
    """One programme whole: years, tranches, candidates, headroom."""
    programme = capital.get_programme(store, code)
    years = capital.list_years(store, programme_code=programme.code)
    tranches = list_tranches(store, programme_code=programme.code)
    candidates = records.dict_rows(
        store,
        "SELECT status, COUNT(*) AS candidates, "
        "COALESCE(SUM(estimated_cost_cents), 0) AS estimated_cost_cents "
        "FROM renewal_candidates WHERE programme_code = ? GROUP BY status "
        "ORDER BY status",
        (programme.code,),
    )
    budget = sum(year.budget_cents for year in years)
    allocated = sum(year.allocated_cents for year in years)
    funded = sum(year.funded_cents for year in years)
    return {
        **programme.to_dict(),
        "years": [year.to_dict() for year in years],
        "tranches": [tranche.to_dict() for tranche in tranches],
        "candidates_by_status": candidates,
        "budget_cents": budget,
        "budget": values.format_money(budget),
        "allocated_cents": allocated,
        "allocated": values.format_money(allocated),
        "funded_cents": funded,
        "funded": values.format_money(funded),
        "funding_gap_cents": budget - funded,
        "funding_gap": values.format_money(budget - funded),
        "partial": any(year.headroom_cents < 0 for year in years) or funded < allocated,
    }

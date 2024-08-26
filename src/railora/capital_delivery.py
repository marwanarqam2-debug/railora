"""Capital delivery: allocations, possession access, spend, whole life.

An allocation ties an approved candidate to one confirmed
tranche's money, and three envelopes judge it at once: the
tranche cannot fund past its amount, the programme year cannot
allocate past its budget net of contingency, and the candidate
cannot gather allocations past its estimate. Releasing an
allocation returns the money to all three envelopes; marking it
spent keeps it committed. Possession links give an approved
renewal its access to the line, judged against the asset's own
section. Spend entries charge actual money against a candidate
as work proceeds, approved by a second person and reversible
without erasing the row. Whole-life profiles state what keeping
an asset costs each year, so renewal is judged against standing
still as well as against its rivals.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import assets, capital, possessions, records, values
from railora import capital_candidates as candidates
from railora import capital_funding as funding
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store

ALLOCATION_STATUSES = ("allocated", "released", "spent")
LINK_STATUSES = ("planned", "confirmed", "completed", "cancelled")
SPEND_KINDS = ("design", "materials", "labour", "possession", "other")
SPEND_STATUSES = ("recorded", "approved", "reversed")

_ALLOCATION_TRANSITIONS: Transitions = {
    "allocated": ("released", "spent"),
    "released": (),
    "spent": (),
}
_LINK_TRANSITIONS: Transitions = {
    "planned": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
_SPEND_TRANSITIONS: Transitions = {
    "recorded": ("approved", "reversed"),
    "approved": ("reversed",),
    "reversed": (),
}


@dataclass(frozen=True)
class Allocation(records.ReferencedRecord):
    id: int
    reference: str
    candidate_reference: str
    tranche_reference: str
    programme_code: str
    year: int
    amount_cents: int
    status: str
    created_by: str

    presentation_money = (("amount", "amount_cents"),)


_ALLOCATION_SELECT = (
    "SELECT a.id, a.reference, c.reference AS candidate_reference, "
    "t.reference AS tranche_reference, a.programme_code, a.year, "
    "a.amount_cents, a.status, a.created_by FROM capital_allocations a "
    "JOIN renewal_candidates c ON c.id = a.candidate_id "
    "JOIN funding_tranches t ON t.id = a.tranche_id "
)
_allocation_from_row = records.row_factory(Allocation)

get_allocation = records.reference_getter(
    _ALLOCATION_SELECT + "WHERE a.reference = ?", _allocation_from_row, "capital allocation"
)


def _candidate_id(store: Store, reference: str | None) -> int | None:
    return candidates.get_candidate(store, reference).id if reference else None


def _tranche_id(store: Store, reference: str | None) -> int | None:
    return funding.get_tranche(store, reference).id if reference else None


list_allocations = records.list_factory(
    _ALLOCATION_SELECT,
    _allocation_from_row,
    "a.programme_code, a.year, a.reference",
    (
        records.store_filter("candidate_reference", "a.candidate_id", _candidate_id),
        records.store_filter("tranche_reference", "a.tranche_id", _tranche_id),
        records.store_filter("programme_code", "a.programme_code", capital.programme_code_or_none),
        records.choice_filter("status", "a.status", ALLOCATION_STATUSES, field="status"),
        records.value_filter("year", "a.year"),
    ),
)


def allocate(
    store: Store,
    actor: str | None,
    candidate_reference: str,
    tranche_reference: str,
    *,
    amount_cents: int,
) -> Allocation:
    """Allocate confirmed tranche money to an approved candidate.

    The tranche, the programme year net of contingency and the
    candidate estimate each refuse past their envelope, naming the
    figure that binds, so a funding round sees which wall it hit.
    """
    amount = values.int_range(amount_cents, "amount_cents", 1, 10**11)
    with store.mutation(actor) as who:
        candidate = candidates.get_candidate(store, candidate_reference)
        tranche = funding.get_tranche(store, tranche_reference)
        if candidate.status != "approved":
            raise StateError(
                f"candidate {candidate.reference} is {candidate.status}; "
                "only an approved candidate takes allocations",
                code="candidate_not_approved",
            )
        if tranche.status not in ("confirmed", "drawn"):
            raise StateError(
                f"tranche {tranche.reference} is {tranche.status}; "
                "only confirmed funding allocates",
                code="tranche_not_confirmed",
            )
        if candidate.programme_code != tranche.programme_code:
            raise ConflictError(
                f"candidate {candidate.reference} sits in programme "
                f"{candidate.programme_code or 'none'}, tranche {tranche.reference} "
                f"in {tranche.programme_code}",
                code="allocation_programme_mismatch",
            )
        if amount > tranche.unallocated_cents:
            raise ConflictError(
                f"tranche {tranche.reference} has "
                f"{values.format_money(tranche.unallocated_cents)} unallocated, "
                f"not {values.format_money(amount)}",
                code="allocation_beyond_tranche",
            )
        year = capital.get_year(store, tranche.programme_code, tranche.year)
        if year.status == "closed":
            raise StateError(
                f"{year.programme_code} {year.year} is closed",
                code="programme_year_closed",
            )
        if amount > year.headroom_cents:
            raise ConflictError(
                f"{year.programme_code} {year.year} has "
                f"{values.format_money(year.headroom_cents)} of headroom net of "
                f"contingency, not {values.format_money(amount)}",
                code="allocation_beyond_year",
            )
        estimate_gap = candidate.estimated_cost_cents - candidate.allocated_cents
        if amount > estimate_gap:
            raise ConflictError(
                f"candidate {candidate.reference} needs "
                f"{values.format_money(estimate_gap)} more against its estimate, "
                f"not {values.format_money(amount)}",
                code="allocation_beyond_estimate",
            )
        reference = records.new_reference(store, "capital_allocations", "CAL")
        records.insert_register(
            store,
            who,
            "capital_allocations",
            {
                "reference": reference,
                "candidate_id": candidate.id,
                "tranche_id": tranche.id,
                "programme_code": tranche.programme_code,
                "year": tranche.year,
                "amount_cents": amount,
                "status": "allocated",
            },
            (
                "capital.allocate",
                "capital_allocation",
                reference,
                f"{values.format_money(amount)} from {tranche.reference} to {candidate.reference}",
            ),
        )
    return get_allocation(store, reference)


def set_allocation_status(
    store: Store, actor: str | None, reference: str, target: str
) -> Allocation:
    """Release an allocation back to its envelopes, or mark it spent."""
    wanted = values.require_choice(target, ALLOCATION_STATUSES, field="status")
    with store.mutation(actor) as who:
        allocation = get_allocation(store, reference)
        require_transition(
            f"capital allocation {allocation.reference}",
            allocation.status,
            wanted,
            _ALLOCATION_TRANSITIONS,
        )
        records.update_status(
            store,
            who,
            "capital_allocations",
            allocation.id,
            wanted,
            (
                f"capital.allocation_{wanted}",
                "capital_allocation",
                allocation.reference,
                values.format_money(allocation.amount_cents),
            ),
        )
    return get_allocation(store, reference)


@dataclass(frozen=True)
class PossessionLink(records.ReferencedRecord):
    id: int
    reference: str
    candidate_reference: str
    possession_id: int
    possession_date: str
    section: str
    possession_status: str
    status: str
    note: str
    created_by: str


_LINK_SELECT = (
    "SELECT l.id, l.reference, c.reference AS candidate_reference, "
    "l.possession_id, p.possession_date, s.from_code || '-' || s.to_code AS section, "
    "p.status AS possession_status, l.status, l.note, l.created_by "
    "FROM renewal_possession_links l "
    "JOIN renewal_candidates c ON c.id = l.candidate_id "
    "JOIN possessions p ON p.id = l.possession_id "
    "JOIN sections s ON s.id = p.section_id "
)
_link_from_row = records.row_factory(PossessionLink)

get_link = records.reference_getter(
    _LINK_SELECT + "WHERE l.reference = ?", _link_from_row, "renewal possession link"
)

list_links = records.list_factory(
    _LINK_SELECT,
    _link_from_row,
    "p.possession_date, l.reference",
    (
        records.store_filter("candidate_reference", "l.candidate_id", _candidate_id),
        records.choice_filter("status", "l.status", LINK_STATUSES, field="status"),
        records.value_filter("possession_id", "l.possession_id"),
    ),
)


def link_possession(
    store: Store,
    actor: str | None,
    candidate_reference: str,
    possession_id: int,
    *,
    note: str = "",
) -> PossessionLink:
    """Give an approved renewal its possession access to the line.

    Where the asset sits on a section, the possession must close
    that section; a station asset may link any possession, since
    its access argument is the planner's to state in the note. A
    cancelled possession gives no access and refuses.
    """
    stated_note = values.note_text(note)
    with store.mutation(actor) as who:
        candidate = candidates.get_candidate(store, candidate_reference)
        if candidate.status != "approved":
            raise StateError(
                f"candidate {candidate.reference} is {candidate.status}; "
                "possession access follows approval",
                code="candidate_not_approved",
            )
        possession = possessions.get_possession(store, possession_id)
        if possession.status == "cancelled":
            raise StateError(
                f"possession {possession.id} is cancelled and gives no access",
                code="possession_cancelled",
            )
        asset = assets.get_asset(store, candidate.asset_code)
        if asset.section_id is not None and asset.section_id != possession.section_id:
            raise ConflictError(
                f"asset {asset.code} sits on {asset.section}, possession "
                f"{possession.id} closes {possession.from_code}-{possession.to_code}",
                code="link_section_mismatch",
            )
        existing = store.fetchone(
            "SELECT reference FROM renewal_possession_links "
            "WHERE candidate_id = ? AND possession_id = ?",
            (candidate.id, possession.id),
        )
        if existing is not None:
            raise ConflictError(
                f"candidate {candidate.reference} already links possession "
                f"{possession.id} as {existing['reference']}",
                code="link_exists",
            )
        reference = records.new_reference(store, "renewal_possession_links", "RPL")
        records.insert_register(
            store,
            who,
            "renewal_possession_links",
            {
                "reference": reference,
                "candidate_id": candidate.id,
                "possession_id": possession.id,
                "status": "planned",
                "note": stated_note,
            },
            (
                "capital.link_possession",
                "renewal_possession_link",
                reference,
                f"{candidate.reference} in possession {possession.id} "
                f"on {possession.possession_date}",
            ),
        )
    return get_link(store, reference)


def set_link_status(store: Store, actor: str | None, reference: str, target: str) -> PossessionLink:
    """Confirm, complete or cancel a renewal possession link."""
    wanted = values.require_choice(target, LINK_STATUSES, field="status")
    with store.mutation(actor) as who:
        link = get_link(store, reference)
        require_transition(
            f"renewal possession link {link.reference}",
            link.status,
            wanted,
            _LINK_TRANSITIONS,
        )
        records.update_status(
            store,
            who,
            "renewal_possession_links",
            link.id,
            wanted,
            (
                f"capital.link_{wanted}",
                "renewal_possession_link",
                link.reference,
                f"possession {link.possession_id} on {link.possession_date}",
            ),
        )
    return get_link(store, reference)


@dataclass(frozen=True)
class Spend(records.ReferencedRecord):
    id: int
    reference: str
    candidate_reference: str
    spent_on: str
    kind: str
    amount_cents: int
    invoice_ref: str
    status: str
    approved_by: str | None
    created_by: str

    presentation_money = (("amount", "amount_cents"),)


_SPEND_SELECT = (
    "SELECT sp.id, sp.reference, c.reference AS candidate_reference, sp.spent_on, "
    "sp.kind, sp.amount_cents, sp.invoice_ref, sp.status, sp.approved_by, "
    "sp.created_by FROM capital_spend sp "
    "JOIN renewal_candidates c ON c.id = sp.candidate_id "
)
_spend_from_row = records.row_factory(Spend)

get_spend = records.reference_getter(
    _SPEND_SELECT + "WHERE sp.reference = ?", _spend_from_row, "capital spend"
)

list_spend = records.list_factory(
    _SPEND_SELECT,
    _spend_from_row,
    "sp.spent_on, sp.reference",
    (
        records.store_filter("candidate_reference", "sp.candidate_id", _candidate_id),
        *records.choice_filters(
            ("status", "sp.status", SPEND_STATUSES),
            ("kind", "sp.kind", SPEND_KINDS),
        ),
    ),
)


@dataclass(frozen=True)
class SpendDraft:
    """One spend entry as delivery states it."""

    spent_on: str
    kind: str
    amount_cents: int
    invoice_ref: str = ""


def record_spend(
    store: Store, actor: str | None, candidate_reference: str, draft: SpendDraft
) -> Spend:
    """Charge actual spend against an approved candidate.

    Spend may pass the estimate -- overruns are facts the report
    must show, not entries the register refuses -- but a candidate
    that was never approved has no budget to spend against.
    """
    day = values.parse_date(draft.spent_on, field="spent_on")
    kind = values.require_choice(draft.kind, SPEND_KINDS, field="kind")
    amount = values.int_range(draft.amount_cents, "amount_cents", 1, 10**11)
    invoice = values.optional_text(draft.invoice_ref, field="invoice_ref", max_length=100)
    with store.mutation(actor) as who:
        candidate = candidates.get_candidate(store, candidate_reference)
        if candidate.status not in ("approved", "completed"):
            raise StateError(
                f"candidate {candidate.reference} is {candidate.status}; spend follows approval",
                code="candidate_not_approved",
            )
        reference = records.new_reference(store, "capital_spend", "CSP")
        records.insert_register(
            store,
            who,
            "capital_spend",
            {
                "reference": reference,
                "candidate_id": candidate.id,
                "spent_on": day.isoformat(),
                "kind": kind,
                "amount_cents": amount,
                "invoice_ref": invoice,
                "status": "recorded",
            },
            (
                "capital.spend_record",
                "capital_spend",
                reference,
                f"{kind} {values.format_money(amount)} on {candidate.reference}",
            ),
        )
    return get_spend(store, reference)


def set_spend_status(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> Spend:
    """Approve spend (second person) or reverse it, row kept."""
    wanted = values.require_choice(target, SPEND_STATUSES, field="status")
    stated_note = values.note_text(note)
    with store.mutation(actor) as who:
        spend = get_spend(store, reference)
        require_transition(
            f"capital spend {spend.reference}", spend.status, wanted, _SPEND_TRANSITIONS
        )
        if wanted == "approved" and who == spend.created_by:
            raise ConflictError(
                f"spend {spend.reference} was recorded by {who}; approval takes a second person",
                code="segregation_of_duties",
            )
        extra: dict[str, object] = {"approved_by": who} if wanted == "approved" else {}
        records.update_status(
            store,
            who,
            "capital_spend",
            spend.id,
            wanted,
            (
                f"capital.spend_{wanted}",
                "capital_spend",
                spend.reference,
                stated_note or values.format_money(spend.amount_cents),
            ),
            extra,
        )
    return get_spend(store, reference)

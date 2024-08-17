"""Crossing closure and upgrade proposals, priced in cents.

A proposal states what removing or improving a crossing costs and
what it returns a year -- avoided maintenance, delay and risk
exposure -- so payback and the ten-year benefit-cost ratio are
derived from those two stated numbers, never asserted separately.
The proposer cannot decide their own proposal: approval and rejection
need a second person, as possessions and large refunds do. Completing
a closure proposal closes the crossing in the same transaction;
completing an upgrade fits the stated kit and turns a passive
crossing active, so the register and the proposal can never disagree
about what was done.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import crossings, records, values
from railora.errors import ConflictError, StateError, second_person
from railora.records import money_fields
from railora.store import Store, utc_now_iso

PROPOSAL_KINDS = ("closure", "upgrade", "bridge", "underpass", "diversion")
PROPOSAL_STATUSES = ("proposed", "approved", "rejected", "completed")


@dataclass(frozen=True)
class CrossingProposal(records.Record):
    id: int
    reference: str
    crossing_code: str
    kind: str
    title: str
    cost_cents: int
    annual_benefit_cents: int
    status: str
    proposed_by: str
    proposed_on: str
    decided_by: str | None
    decided_on: str | None
    decision_note: str
    created_by: str

    @property
    def payback_years(self) -> float | None:
        """Years of stated benefit to repay the stated cost."""
        if self.annual_benefit_cents <= 0:
            return None
        return round(self.cost_cents / self.annual_benefit_cents, 2)

    @property
    def benefit_cost_ratio_10y(self) -> float | None:
        """Ten years of benefit against the one-off cost."""
        if self.cost_cents <= 0:
            return None
        return round(10 * self.annual_benefit_cents / self.cost_cents, 2)

    def presentation_extra(self) -> values.Report:
        return {
            **money_fields(
                cost=self.cost_cents,
                annual_benefit=self.annual_benefit_cents,
            ),
            "payback_years": self.payback_years,
            "benefit_cost_ratio_10y": self.benefit_cost_ratio_10y,
            "pays_back_within_10y": (
                self.payback_years is not None and self.payback_years <= 10
            ),
        }


_PROPOSAL_SELECT = "SELECT * FROM crossing_proposals "
_proposal_from_row = records.row_factory(CrossingProposal)

get_proposal = records.reference_getter(
    _PROPOSAL_SELECT + "WHERE reference = ?", _proposal_from_row, "crossing proposal"
)


def propose_crossing_change(
    store: Store,
    actor: str | None,
    crossing_code: str,
    *,
    kind: str,
    title: str,
    cost_cents: int,
    annual_benefit_cents: int,
    proposed_on: str,
) -> CrossingProposal:
    """Propose closing, upgrading or grade-separating one crossing."""
    proposal_kind = values.require_choice(kind, PROPOSAL_KINDS, field="proposal kind")
    heading = values.require_text(title, field="title", max_length=200)
    cost = values.int_range(cost_cents, "cost_cents", 0, 10**12)
    benefit = values.int_range(annual_benefit_cents, "annual_benefit_cents", 0, 10**12)
    proposed_day = values.parse_date(proposed_on, field="proposed_on")
    with store.mutation(actor) as who:
        crossing = crossings.live_crossing(store, crossing_code, "given proposals")
        live = store.fetchone(
            "SELECT reference FROM crossing_proposals WHERE crossing_code = ? "
            "AND kind = ? AND status IN ('proposed', 'approved')",
            (crossing.code, proposal_kind),
        )
        if live is not None:
            raise ConflictError(
                f"crossing {crossing.code} already has a live {proposal_kind} "
                f"proposal {live['reference']}",
                code="crossing_proposal_live",
            )
        reference = records.new_reference(store, "crossing_proposals", "CP")
        proposed_at = utc_now_iso()
        store.execute(
            "INSERT INTO crossing_proposals(reference, crossing_code, kind, title, "
            "cost_cents, annual_benefit_cents, status, proposed_by, proposed_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?, ?)",
            (
                reference,
                crossing.code,
                proposal_kind,
                heading,
                cost,
                benefit,
                who,
                proposed_day.isoformat(),
                who,
                proposed_at,
            ),
        )
        store.audit(
            who,
            "crossing.propose",
            "level_crossing",
            crossing.code,
            f"{proposal_kind} {reference}",
        )
    return get_proposal(store, reference)


def decide_proposal(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    decision: str,
    decided_on: str,
    note: str = "",
) -> CrossingProposal:
    """Approve or reject a proposal; never the proposer's own call."""
    chosen = values.require_choice(decision, ("approved", "rejected"), field="decision")
    decided_day = values.parse_date(decided_on, field="decided_on")
    decision_note = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        proposal = get_proposal(store, reference)
        if proposal.status != "proposed":
            raise StateError(
                f"proposal {proposal.reference} is {proposal.status}, not awaiting a decision",
                code="crossing_proposal_decided",
            )
        second_person(
            who,
            proposal.proposed_by,
            f"proposal {proposal.reference} was proposed by {proposal.proposed_by}; "
            "a second person must decide it",
        )
        if decided_day.isoformat() < proposal.proposed_on:
            raise StateError(
                "a proposal cannot be decided before it was proposed",
                code="crossing_proposal_decision_date",
            )
        store.execute(
            "UPDATE crossing_proposals SET status = ?, decided_by = ?, "
            "decided_on = ?, decision_note = ? WHERE reference = ?",
            (chosen, who, decided_day.isoformat(), decision_note, proposal.reference),
        )
        store.audit(
            who,
            "crossing.proposal_decide",
            "level_crossing",
            proposal.crossing_code,
            f"{proposal.reference} {chosen}",
        )
    return get_proposal(store, reference)


def complete_proposal(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    barriers: bool = False,
    lights: bool = False,
    bells: bool = False,
) -> CrossingProposal:
    """Complete an approved proposal, applying it to the register.

    A closure (or a bridge, underpass or diversion that replaces the
    crossing) closes it, refusing while events are still open; an
    upgrade fits the stated kit, which must actually improve on what
    is there, and makes the crossing active.
    """
    with store.mutation(actor) as who:
        proposal = get_proposal(store, reference)
        if proposal.status != "approved":
            raise StateError(
                f"proposal {proposal.reference} is {proposal.status}; "
                "only an approved proposal can complete",
                code="crossing_proposal_not_approved",
            )
        crossing = crossings.live_crossing(
            store, proposal.crossing_code, "changed by a proposal"
        )
        if proposal.kind == "upgrade":
            fitted = (barriers, lights, bells)
            existing = (crossing.barriers, crossing.lights, crossing.bells)
            if not any(fitted) or all(
                new <= old for new, old in zip(fitted, existing, strict=True)
            ):
                raise ConflictError(
                    f"upgrade {proposal.reference} fits no kit beyond "
                    f"{crossing.protection}; state the new barriers, "
                    "lights or bells",
                    code="crossing_upgrade_kit",
                )
            store.execute(
                "UPDATE level_crossings SET kind = 'active', barriers = ?, "
                "lights = ?, bells = ? WHERE code = ?",
                (
                    int(barriers or crossing.barriers),
                    int(lights or crossing.lights),
                    int(bells or crossing.bells),
                    crossing.code,
                ),
            )
        else:
            if crossing.open_events:
                raise ConflictError(
                    f"crossing {crossing.code} has {crossing.open_events} open "
                    "event(s); clear them before completing the closure",
                    code="crossing_open_events",
                )
            store.execute(
                "UPDATE level_crossings SET status = 'closed' WHERE code = ?",
                (crossing.code,),
            )
        store.execute(
            "UPDATE crossing_proposals SET status = 'completed' WHERE reference = ?",
            (proposal.reference,),
        )
        store.audit(
            who,
            "crossing.proposal_complete",
            "level_crossing",
            proposal.crossing_code,
            proposal.reference,
        )
    return get_proposal(store, reference)


def list_proposals(
    store: Store,
    *,
    proposal_crossing: str | None = None,
    proposal_kind: str | None = None,
    proposal_status: str | None = None,
) -> list[CrossingProposal]:
    """Proposals, shortest payback first, optionally filtered."""
    filters = (
        crossings.crossing_code_or_none(store, proposal_crossing),
        values.choice_or_none(proposal_kind, PROPOSAL_KINDS, field="proposal kind"),
        values.choice_or_none(proposal_status, PROPOSAL_STATUSES, field="status"),
    )
    proposal_listing = records.filtered_list
    return proposal_listing(
        store,
        _PROPOSAL_SELECT,
        ("crossing_code", "kind", "status"),
        filters,
        "CASE WHEN annual_benefit_cents > 0 "
        "THEN cost_cents * 1.0 / annual_benefit_cents ELSE 1e18 END, reference",
        _proposal_from_row,
    )

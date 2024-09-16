"""Renewal candidates: proposal, scoring, approval and deferral.

A candidate is one proposed renewal of one asset, raised for a
stated reason -- life expired, condition, defects, inspection
evidence, obsolescence or safety -- with an estimated cost, an
annual benefit and safety, reliability and capacity points. One
live candidate per asset: a second proposal for the same asset is
the same argument restated, and the register refuses it until the
first is settled.

Scoring is evidence, not opinion. An assessment reads the asset's
condition grade, the share of its expected life already consumed
and its open work orders and overdue inspection, sets them beside
the candidate's own points and its benefit-cost ratio discounted
at the programme rate, and freezes the total with a verdict --
fund, consider or defer. Assessments are append-only; approval
takes a second person and a verdict that is not defer. Deferring
moves the target year later only with the risk points accepted
stated and approved by a second person, so slipped renewals carry
their risk on the record. Allocations, possession links, spend
and whole-life profiles live in :mod:`railora.capital_delivery`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import assets, capital, records, values
from railora.errors import ConflictError, StateError, Transitions
from railora.store import Store

CANDIDATE_REASONS = (
    "life_expired",
    "condition",
    "defect",
    "inspection",
    "obsolescence",
    "safety",
)
CANDIDATE_STATUSES = (
    "proposed",
    "approved",
    "deferred",
    "rejected",
    "completed",
    "cancelled",
)
LIVE_STATUSES = ("proposed", "approved", "deferred")
VERDICTS = ("fund", "consider", "defer")
CONDITION_POINTS = {"good": 0, "fair": 25, "poor": 60, "critical": 100}
FUND_THRESHOLD = 400
CONSIDER_THRESHOLD = 250
MAX_TOTAL_POINTS = 700

_CANDIDATE_TRANSITIONS: Transitions = {
    "proposed": ("approved", "rejected", "cancelled"),
    "approved": ("completed", "cancelled"),
    "deferred": ("approved", "rejected", "cancelled"),
    "rejected": (),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class Candidate(records.ReferencedRecord):
    id: int
    reference: str
    asset_code: str
    programme_code: str | None
    title: str
    reason: str
    estimated_cost_cents: int
    annual_benefit_cents: int
    safety_points: int
    reliability_points: int
    capacity_points: int
    target_year: int
    status: str
    completed_on: str | None
    created_by: str
    asset_kind: str = ""
    condition_grade: str = ""
    allocated_cents: int = 0
    spent_cents: int = 0
    latest_total_points: int | None = None
    latest_verdict: str | None = None

    presentation_money = (
        ("estimated_cost", "estimated_cost_cents"),
        ("annual_benefit", "annual_benefit_cents"),
        ("allocated", "allocated_cents"),
        ("spent", "spent_cents"),
    )

    def identity_fields(self) -> values.Report:
        """The candidate/asset pair every capital report row carries."""
        return {"candidate": self.reference, "asset_code": self.asset_code}

    @property
    def judged_points(self) -> int:
        """The candidate's own safety/reliability/capacity points."""
        return self.safety_points + self.reliability_points + self.capacity_points

    @property
    def benefit_cost_tenths(self) -> int:
        """One year of benefit against the whole cost, in tenths."""
        return capital.benefit_cost_tenths(self.annual_benefit_cents, self.estimated_cost_cents)

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "judged_points": self.judged_points,
            "benefit_cost_tenths": self.benefit_cost_tenths,
            "payback_years_tenths": capital.payback_years_tenths(
                self.estimated_cost_cents, self.annual_benefit_cents
            ),
            "funding_gap_cents": self.estimated_cost_cents - self.allocated_cents,
        }


_CANDIDATE_SELECT = (
    "SELECT c.*, a.kind AS asset_kind, a.condition_grade AS condition_grade, "
    "(SELECT COALESCE(SUM(al.amount_cents), 0) FROM capital_allocations al "
    "WHERE al.candidate_id = c.id AND al.status IN ('allocated', 'spent')) "
    "AS allocated_cents, "
    "(SELECT COALESCE(SUM(sp.amount_cents), 0) FROM capital_spend sp "
    "WHERE sp.candidate_id = c.id AND sp.status IN ('recorded', 'approved')) "
    "AS spent_cents, "
    "(SELECT s.total_points FROM candidate_assessments s WHERE s.candidate_id = c.id "
    "ORDER BY s.assessed_on DESC, s.id DESC LIMIT 1) AS latest_total_points, "
    "(SELECT s.verdict FROM candidate_assessments s WHERE s.candidate_id = c.id "
    "ORDER BY s.assessed_on DESC, s.id DESC LIMIT 1) AS latest_verdict "
    "FROM renewal_candidates c JOIN infrastructure_assets a ON a.code = c.asset_code "
)
_candidate_from_row = records.row_factory(Candidate)

get_candidate = records.reference_getter(
    _CANDIDATE_SELECT + "WHERE c.reference = ?", _candidate_from_row, "renewal candidate"
)

list_candidates = records.list_factory(
    _CANDIDATE_SELECT,
    _candidate_from_row,
    "c.target_year, c.reference",
    (
        records.store_filter("asset_code", "c.asset_code", assets.asset_code_or_none),
        records.store_filter("programme_code", "c.programme_code", capital.programme_code_or_none),
        *records.choice_filters(
            ("status", "c.status", CANDIDATE_STATUSES),
            ("reason", "c.reason", CANDIDATE_REASONS),
        ),
        records.value_filter("target_year", "c.target_year"),
    ),
)


@dataclass(frozen=True)
class CandidateDraft:
    """A renewal candidate as its proposer states it."""

    asset_code: str
    title: str
    reason: str
    estimated_cost_cents: int = 0
    annual_benefit_cents: int = 0
    safety_points: int = 0
    reliability_points: int = 0
    capacity_points: int = 0
    target_year: int | None = None
    programme_code: str | None = None


def _points(value: int, field: str) -> int:
    return values.int_range(value, field, 0, 100)


def propose_candidate(store: Store, actor: str | None, draft: CandidateDraft) -> Candidate:
    """Propose one renewal candidate against a live asset.

    An unstated estimate falls back to the asset register's own
    renewal cost and an unstated target year to the year its
    expected life expires; both refusals name the missing figure
    rather than inventing one.
    """
    title = values.require_text(draft.title, field="title", max_length=200)
    reason = values.require_choice(draft.reason, CANDIDATE_REASONS, field="reason")
    benefit = values.int_range(draft.annual_benefit_cents, "annual_benefit_cents", 0, 10**11)
    safety = _points(draft.safety_points, "safety_points")
    reliability = _points(draft.reliability_points, "reliability_points")
    capacity = _points(draft.capacity_points, "capacity_points")
    with store.mutation(actor) as who:
        asset = assets.live_asset(store, draft.asset_code, "proposed for renewal")
        programme = (
            capital.get_programme(store, draft.programme_code) if draft.programme_code else None
        )
        if programme is not None and programme.status == "closed":
            raise StateError(f"programme {programme.code} is closed", code="programme_closed")
        estimate = draft.estimated_cost_cents or asset.renewal_cost_cents
        estimate = values.int_range(estimate, "estimated_cost_cents", 1, 10**11)
        target = draft.target_year or asset.life_expires_on.year
        target = values.int_range(target, "target_year", 2000, 2100)
        if programme is not None and not programme.covers(target):
            raise ConflictError(
                f"target year {target} sits outside programme {programme.code} "
                f"({programme.starts_year}-{programme.ends_year})",
                code="candidate_target_outside",
            )
        live = store.fetchone(
            "SELECT reference FROM renewal_candidates WHERE asset_code = ? "
            "AND status IN ('proposed', 'approved', 'deferred')",
            (asset.code,),
        )
        if live is not None:
            raise ConflictError(
                f"asset {asset.code} already has live candidate {live['reference']}",
                code="candidate_exists",
            )
        reference = records.new_reference(store, "renewal_candidates", "REN")
        records.insert_register(
            store,
            who,
            "renewal_candidates",
            {
                "reference": reference,
                "asset_code": asset.code,
                "programme_code": programme.code if programme else None,
                "title": title,
                "reason": reason,
                "estimated_cost_cents": estimate,
                "annual_benefit_cents": benefit,
                "safety_points": safety,
                "reliability_points": reliability,
                "capacity_points": capacity,
                "target_year": target,
                "status": "proposed",
            },
            (
                "capital.candidate_propose",
                "renewal_candidate",
                reference,
                f"{asset.code} {reason} {values.format_money(estimate)} by {target}",
            ),
        )
    return get_candidate(store, reference)


def set_candidate_status(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    on_date: str | None = None,
    *,
    note: str = "",
) -> Candidate:
    """Approve, reject, cancel or complete a candidate.

    Approval is a second person holding a fund or consider verdict.
    Completion renews the asset itself -- life restarts, condition
    resets -- in the same transaction, so the register and the
    programme can never disagree about whether the renewal happened.
    """
    stated_note = values.note_text(note)

    def guard(who: str, candidate: Candidate, wanted: str) -> None:
        if wanted == "approved":
            if who == candidate.created_by:
                raise ConflictError(
                    f"candidate {candidate.reference} was proposed by {who}; "
                    "approval takes a second person",
                    code="segregation_of_duties",
                )
            if candidate.latest_verdict is None:
                raise StateError(
                    f"candidate {candidate.reference} has not been assessed; "
                    "score it before approval",
                    code="candidate_unassessed",
                )
            if candidate.latest_verdict == "defer":
                raise StateError(
                    f"candidate {candidate.reference} scored defer "
                    f"({candidate.latest_total_points} points); approval refuses",
                    code="candidate_defer_verdict",
                )
        if wanted in ("rejected", "cancelled") and candidate.allocated_cents:
            raise StateError(
                f"candidate {candidate.reference} still holds "
                f"{values.format_money(candidate.allocated_cents)} of allocations; "
                "release them first",
                code="candidate_allocated",
            )

    def extra(who: str, candidate: Candidate, wanted: str) -> dict[str, object]:
        if wanted != "completed":
            return {}
        completed = values.date_or_today(on_date, field="on")
        assets.renew_asset(
            store,
            who,
            candidate.asset_code,
            on_date=completed.isoformat(),
            renewal_cost_cents=candidate.estimated_cost_cents,
        )
        return {"completed_on": completed.isoformat()}

    candidate_spec = records.TransitionSpec(
        statuses=CANDIDATE_STATUSES,
        transitions=_CANDIDATE_TRANSITIONS,
        table="renewal_candidates",
        label="renewal candidate",
        action_prefix="capital.candidate",
        entity="renewal_candidate",
    )
    return candidate_spec.move(
        store,
        actor,
        target,
        lambda: get_candidate(store, reference),
        lambda row, _wanted: stated_note or row.title,
        guard,
        extra,
    )


def candidate_id_or_none(store: Store, reference: str | None) -> int | None:
    """An optional candidate filter as its row id, validated when given."""
    return get_candidate(store, reference).id if reference else None


@dataclass(frozen=True)
class Deferral(records.ReferencedRecord):
    id: int
    reference: str
    candidate_reference: str
    deferred_on: str
    from_year: int
    to_year: int
    reason: str
    risk_points: int
    approved_by: str
    created_by: str


_DEFERRAL_SELECT = (
    "SELECT d.id, d.reference, c.reference AS candidate_reference, d.deferred_on, "
    "d.from_year, d.to_year, d.reason, d.risk_points, d.approved_by, d.created_by "
    "FROM renewal_deferrals d JOIN renewal_candidates c ON c.id = d.candidate_id "
)
_deferral_from_row = records.row_factory(Deferral)

list_deferrals = records.list_factory(
    _DEFERRAL_SELECT,
    _deferral_from_row,
    "d.deferred_on DESC, d.id DESC",
    (records.store_filter("candidate_reference", "d.candidate_id", candidate_id_or_none),),
)


@dataclass(frozen=True)
class DeferralDraft:
    """A deferral as its approver states it."""

    to_year: int
    on_date: str
    reason: str
    risk_points: int


def defer_candidate(
    store: Store, actor: str | None, reference: str, draft: DeferralDraft
) -> Candidate:
    """Move a candidate's target year later, risk stated and approved.

    The actor approves the deferral and must differ from whoever
    proposed the candidate; the risk points accepted are frozen on
    the deferral row and summed in the deferred-risk report.
    """
    day = values.on_day(draft.on_date)
    why = values.require_text(draft.reason, field="reason", max_length=500)
    risk = _points(draft.risk_points, "risk_points")
    wanted_year = values.int_range(draft.to_year, "to_year", 2000, 2100)
    with store.mutation(actor) as who:
        candidate = get_candidate(store, reference)
        if candidate.status not in ("proposed", "approved", "deferred"):
            raise StateError(
                f"candidate {candidate.reference} is {candidate.status} and cannot be deferred",
                code="candidate_settled",
            )
        if who == candidate.created_by:
            raise ConflictError(
                f"candidate {candidate.reference} was proposed by {who}; "
                "deferral approval takes a second person",
                code="segregation_of_duties",
            )
        if wanted_year <= candidate.target_year:
            raise ConflictError(
                f"deferral to {wanted_year} does not move candidate "
                f"{candidate.reference} past {candidate.target_year}",
                code="deferral_not_later",
            )
        if candidate.programme_code:
            programme = capital.get_programme(store, candidate.programme_code)
            if not programme.covers(wanted_year):
                raise ConflictError(
                    f"deferral to {wanted_year} leaves programme {programme.code} "
                    f"({programme.starts_year}-{programme.ends_year})",
                    code="candidate_target_outside",
                )
        minted = records.new_reference(store, "renewal_deferrals", "DEF")
        records.insert_register(
            store,
            who,
            "renewal_deferrals",
            {
                "reference": minted,
                "candidate_id": candidate.id,
                "deferred_on": day.isoformat(),
                "from_year": candidate.target_year,
                "to_year": wanted_year,
                "reason": why,
                "risk_points": risk,
                "approved_by": who,
            },
            (
                "capital.candidate_defer",
                "renewal_candidate",
                candidate.reference,
                f"{candidate.target_year} to {wanted_year}, risk {risk}: {why}",
            ),
        )
        store.execute(
            "UPDATE renewal_candidates SET target_year = ?, status = 'deferred' WHERE id = ?",
            (wanted_year, candidate.id),
        )
    return get_candidate(store, reference)

"""Enhancement proposals and engineering-access trade-offs.

When a section is full, two honest answers exist: buy capacity,
or spend it on engineering access and say what that costs in
paths. An enhancement proposal states the purchase -- added
paths per hour, capital cost, annual benefit -- and appraisal
arithmetic (benefit-cost ratio, payback years, cost per added
path) is derived, never asserted, so proposals rank on the same
sums. Approval takes a second person and an appraised proposal:
approving an unappraised purchase is how railways buy loops
where they needed signalling.

An engineering-access plan states the spend: a closure window on
one section, optionally naming the possession that carries it,
with the paths displaced counted from the published timetable
inside the window at plan time and frozen -- the trade-off as
judged when access was granted, not as the timetable later
became. Access hours per displaced path is the exchange rate
the planner argues from; a window displacing nothing is free
access and says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import capacity, network, observability, records, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store

PROPOSAL_KINDS = (
    "headway",
    "extra_track",
    "passing_loop",
    "signalling",
    "platform",
    "junction",
    "timetable",
)
PROPOSAL_STATUSES = ("proposed", "appraised", "approved", "rejected", "deferred")
ACCESS_STATUSES = ("proposed", "approved", "completed", "cancelled")
_PROPOSAL_TRANSITIONS: Transitions = {
    "proposed": ("appraised", "rejected", "deferred"),
    "appraised": ("approved", "rejected", "deferred"),
    "deferred": ("proposed", "rejected"),
    "approved": (),
    "rejected": (),
}
_ACCESS_TRANSITIONS: Transitions = {
    "proposed": ("approved", "cancelled"),
    "approved": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class EnhancementProposal(records.Record):
    code: str
    title: str
    section_id: int | None
    section_label: str | None
    kind: str
    added_paths_per_hour: int
    cost_cents: int
    annual_benefit_cents: int
    status: str
    approved_by: str | None
    note: str
    created_by: str

    presentation_drop = ("section_id", "cost_cents", "annual_benefit_cents")
    presentation_rename: ClassVar[dict[str, str]] = {"section_label": "section"}
    presentation_money = (
        ("cost", "cost_cents"),
        ("annual_benefit", "annual_benefit_cents"),
    )

    @property
    def benefit_cost_bp(self) -> int | None:
        """Annual benefit over capital cost, basis points of cost."""
        return capacity.share_bp(self.annual_benefit_cents, self.cost_cents)

    @property
    def payback_years_tenths(self) -> int | None:
        """Years of benefit to repay cost, in tenths; None if no benefit."""
        if self.annual_benefit_cents <= 0:
            return None
        return (self.cost_cents * 10 + self.annual_benefit_cents // 2) // (
            self.annual_benefit_cents
        )

    @property
    def cost_per_path_cents(self) -> int:
        return self.cost_cents // self.added_paths_per_hour

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "benefit_cost_bp": self.benefit_cost_bp,
            "payback_years_tenths": self.payback_years_tenths,
            **records.money_presentation(cost_per_path=self.cost_per_path_cents),
        }


_PROPOSAL_SELECT = (
    "SELECT p.*, CASE WHEN s.id IS NULL THEN NULL "
    "ELSE s.from_code || '-' || s.to_code END AS section_label "
    "FROM enhancement_proposals p LEFT JOIN sections s ON s.id = p.section_id "
)
_proposal_from_row = records.row_factory(EnhancementProposal)

get_proposal = records.key_getter(
    _PROPOSAL_SELECT + "WHERE p.code = ?",
    _proposal_from_row,
    "enhancement proposal",
    prepare=lambda code: values.require_code(str(code), field="proposal code"),
)

list_proposals = records.list_factory(
    _PROPOSAL_SELECT,
    _proposal_from_row,
    "p.code",
    (
        *records.choice_filters(
            ("status", "p.status", PROPOSAL_STATUSES),
            ("kind", "p.kind", PROPOSAL_KINDS),
        ),
        records.section_filter("p.section_id", network.section_filter_id),
    ),
)


@dataclass(frozen=True)
class ProposalDraft:
    """An enhancement proposal as the planner states it."""

    code: str
    title: str
    kind: str
    added_paths_per_hour: int
    cost_cents: int
    annual_benefit_cents: int = 0
    section_from: str | None = None
    section_to: str | None = None
    note: str = ""


def create_proposal(store: Store, actor: str | None, draft: ProposalDraft) -> EnhancementProposal:
    """Propose one capacity enhancement, section-bound or network-wide."""
    proposal_code = values.require_code(draft.code, field="proposal code")
    title = values.require_text(draft.title, field="proposal title", max_length=200)
    kind = values.require_choice(draft.kind, PROPOSAL_KINDS, field="kind")
    added = values.int_range(draft.added_paths_per_hour, "added_paths_per_hour", 1, 120)
    cost = values.int_range(draft.cost_cents, "cost_cents", 0, 100000000000)
    benefit = values.int_range(draft.annual_benefit_cents, "annual_benefit_cents", 0, 100000000000)
    if bool(draft.section_from) != bool(draft.section_to):
        raise ConflictError("a section-bound proposal names both ends", code="proposal_section")
    with store.mutation(actor) as who:
        section = (
            network.require_section(store, draft.section_from or "", draft.section_to or "")
            if draft.section_from
            else None
        )
        if store.fetchone(
            "SELECT code FROM enhancement_proposals WHERE code = ?", (proposal_code,)
        ):
            raise ConflictError(
                f"enhancement proposal {proposal_code} already exists",
                code="proposal_exists",
            )
        store.insert_audited(
            who,
            "INSERT INTO enhancement_proposals(code, title, section_id, kind, "
            "added_paths_per_hour, cost_cents, annual_benefit_cents, status, note, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?)",
            (
                proposal_code,
                title,
                section.id if section else None,
                kind,
                added,
                cost,
                benefit,
                values.optional_text(draft.note, field="note"),
            ),
            (
                "capacity.proposal_create",
                "enhancement_proposal",
                proposal_code,
                f"{kind} +{added} paths/h for {values.format_money(cost)}",
            ),
        )
    observability.log_event(
        "capacity.proposal_created",
        entity="enhancement_proposal",
        reference=proposal_code,
        actor=actor,
        detail=kind,
    )
    return get_proposal(store, proposal_code)


def set_proposal_status(
    store: Store, actor: str | None, code: str, target: str
) -> EnhancementProposal:
    """Appraise, approve (second person), reject or defer a proposal."""
    wanted = values.require_choice(target, PROPOSAL_STATUSES, field="status")
    with store.mutation(actor) as who:
        proposal = get_proposal(store, code)
        require_transition(
            f"enhancement proposal {proposal.code}",
            proposal.status,
            wanted,
            _PROPOSAL_TRANSITIONS,
        )
        extra: dict[str, object] = {}
        if wanted == "approved":
            if who == proposal.created_by:
                raise ConflictError(
                    f"enhancement proposal {proposal.code} was proposed by {who}; "
                    "approval takes a second person",
                    code="segregation_of_duties",
                )
            extra = {"approved_by": who}
        columns = {"status": wanted, **extra}
        assignments = ", ".join(f"{column} = ?" for column in columns)
        store.execute(
            f"UPDATE enhancement_proposals SET {assignments} WHERE code = ?",  # noqa: S608
            (*columns.values(), proposal.code),
        )
        store.audit(
            who,
            f"capacity.proposal_{wanted}",
            "enhancement_proposal",
            proposal.code,
            proposal.title,
        )
    observability.log_event(
        f"capacity.proposal_{wanted}",
        entity="enhancement_proposal",
        reference=code,
        actor=actor,
    )
    return get_proposal(store, code)


def proposal_board(store: Store) -> values.Report:
    """Proposals ranked by benefit-cost, with the unappraised named."""
    proposals = list_proposals(store)
    ranked = sorted(
        proposals,
        key=lambda item: (-(item.benefit_cost_bp or 0), item.code),
    )
    return {
        "proposals": [item.to_dict() for item in ranked],
        "approved_added_paths_per_hour": sum(
            item.added_paths_per_hour for item in proposals if item.status == "approved"
        ),
        "unappraised": [item.code for item in proposals if item.status == "proposed"],
        "partial": any(item.status == "proposed" for item in proposals),
    }


@dataclass(frozen=True)
class EngineeringAccess(records.ReferencedRecord):
    id: int
    reference: str
    section_id: int
    from_code: str
    to_code: str
    possession_id: int | None
    access_date: str
    start_min: int
    end_min: int
    paths_displaced: int
    reason: str
    status: str
    approved_by: str | None
    created_by: str

    presentation_drop_extra = ("from_code", "to_code", "start_min", "end_min")

    @property
    def section_label(self) -> str:
        return f"{self.from_code}-{self.to_code}"

    @property
    def access_minutes(self) -> int:
        return self.end_min - self.start_min

    @property
    def minutes_per_displaced_path(self) -> int | None:
        """The exchange rate: access minutes bought per path lost."""
        if self.paths_displaced == 0:
            return None
        return self.access_minutes // self.paths_displaced

    def presentation_extra(self) -> values.Report:
        return {
            "section": self.section_label,
            "start": values.format_clock(self.start_min),
            "end": values.format_clock(self.end_min),
            "access_minutes": self.access_minutes,
            "minutes_per_displaced_path": self.minutes_per_displaced_path,
            "free_access": self.paths_displaced == 0,
        }


_ACCESS_SELECT = (
    "SELECT a.*, s.from_code AS from_code, s.to_code AS to_code "
    "FROM engineering_access a JOIN sections s ON s.id = a.section_id "
)
_access_from_row = records.row_factory(EngineeringAccess)

get_access = records.reference_getter(
    _ACCESS_SELECT + "WHERE a.reference = ?", _access_from_row, "engineering access plan"
)

list_access = records.list_factory(
    _ACCESS_SELECT,
    _access_from_row,
    "a.access_date, a.start_min, a.reference",
    (
        records.choice_filter("status", "a.status", ACCESS_STATUSES, field="status"),
        records.date_filter("access_date", "a.access_date", field="access_date"),
        records.section_filter("a.section_id", network.section_filter_id),
    ),
)


def displaced_paths(
    store: Store, section_id: int, *, on_date: str, start_min: int, end_min: int
) -> int:
    """Published traversals a closure window would displace."""
    return sum(
        1
        for leg in capacity.day_traversals(store, on_date)
        if leg.section_id == section_id and leg.start_min < end_min and start_min < leg.end_min
    )


def plan_access(
    store: Store,
    actor: str | None,
    section_from: str,
    section_to: str,
    *,
    access_date: str,
    start_min: int,
    end_min: int,
    reason: str,
    possession_id: int | None = None,
) -> EngineeringAccess:
    """Plan one engineering-access window, displaced paths counted now."""
    day = values.parse_date(access_date, field="access_date").isoformat()
    start = values.int_range(start_min, "start", 0, 2879)
    end = values.int_range(end_min, "end", 0, 2879)
    if end <= start:
        raise ConflictError("access window ends before it starts", code="access_window")
    why = values.require_text(reason, field="reason")
    with store.mutation(actor) as who:
        section = network.require_section(store, section_from, section_to)
        if possession_id is not None:
            row = store.fetchone(
                "SELECT id, section_id FROM possessions WHERE id = ?", (possession_id,)
            )
            if row is None:
                raise ConflictError(
                    f"possession {possession_id} does not exist", code="possession_not_found"
                )
            if row["section_id"] != section.id:
                raise ConflictError(
                    f"possession {possession_id} closes a different section",
                    code="access_possession_section",
                )
        displaced = displaced_paths(store, section.id, on_date=day, start_min=start, end_min=end)
        reference = records.new_reference(store, "engineering_access", "ACCESS")
        records.insert_register(
            store,
            who,
            "engineering_access",
            {
                "reference": reference,
                "section_id": section.id,
                "possession_id": possession_id,
                "access_date": day,
                "start_min": start,
                "end_min": end,
                "paths_displaced": displaced,
                "reason": why,
            },
            (
                "capacity.access_plan",
                "engineering_access",
                reference,
                f"{section.label} {day} displaces {displaced} paths: {why}",
            ),
        )
    observability.log_event(
        "capacity.access_planned",
        entity="engineering_access",
        reference=reference,
        actor=actor,
        detail=f"displaces {displaced}",
    )
    return get_access(store, reference)


def set_access_status(
    store: Store, actor: str | None, reference: str, target: str
) -> EngineeringAccess:
    """Approve access (second person), complete it, or cancel it."""
    wanted = values.require_choice(target, ACCESS_STATUSES, field="status")
    with store.mutation(actor) as who:
        access = get_access(store, reference)
        require_transition(
            f"engineering access {access.reference}",
            access.status,
            wanted,
            _ACCESS_TRANSITIONS,
        )
        extra: dict[str, object] = {}
        if wanted == "approved":
            if who == access.created_by:
                raise ConflictError(
                    f"engineering access {access.reference} was planned by {who}; "
                    "approval takes a second person",
                    code="segregation_of_duties",
                )
            extra = {"approved_by": who}
        if wanted == "completed" and access.approved_by is None:
            raise StateError("unapproved access cannot complete", code="access_unapproved")
        records.update_status(
            store,
            who,
            "engineering_access",
            access.id,
            wanted,
            (
                f"capacity.access_{wanted}",
                "engineering_access",
                access.reference,
                access.section_label,
            ),
            extra=extra,
        )
    observability.log_event(
        f"capacity.access_{wanted}",
        entity="engineering_access",
        reference=reference,
        actor=actor,
    )
    return get_access(store, reference)


def access_board(store: Store, *, on_date: str) -> values.Report:
    """One date's access trade-off: hours bought, paths spent, by section."""
    day = values.parse_date(on_date, field="date").isoformat()
    plans = list_access(store, access_date=day)
    live = [plan for plan in plans if plan.status in ("proposed", "approved")]
    return {
        "date": day,
        "plans": [plan.to_dict() for plan in plans],
        "access_minutes": sum(plan.access_minutes for plan in live),
        "paths_displaced": sum(plan.paths_displaced for plan in live),
        "unapproved": [plan.reference for plan in plans if plan.status == "proposed"],
        "partial": any(plan.status == "proposed" for plan in plans),
    }

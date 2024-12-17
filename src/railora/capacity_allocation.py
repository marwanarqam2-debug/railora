"""Capacity allocation: dividing a window's paths between users.

Utilisation says how full a section is; allocation says whose
the paths are. For one section, date and window, an allocation
divides the paths the planning standard offers between passenger,
freight and empty-stock use and engineering access, with a
reserve held back so the timetable keeps recovery room. The
division is judged against the same capacity arithmetic as
utilisation -- an allocation wider than the window can carry is
refused at approval, however worthy each share -- and against
what the published timetable already uses in that window, so a
freight share promised over paths passenger trains already hold
is named as over-committed rather than discovered on the day.

Shares are reported in basis points of the paths available, and
the unallocated remainder is stated, never hidden inside the
reserve: reserve is a decision, remainder is an oversight, and
the board should not confuse them. Approval is a second person;
superseding keeps the old division readable, because operators
planned against it.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import capacity, network, observability, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store

ALLOCATION_STATUSES = ("draft", "approved", "superseded")
_TRANSITIONS: Transitions = {
    "draft": ("approved", "superseded"),
    "approved": ("superseded",),
    "superseded": (),
}
_SHARES = ("passenger_paths", "freight_paths", "empty_paths", "engineering_paths", "reserve_paths")


@dataclass(frozen=True)
class CapacityAllocation(records.ReferencedRecord):
    id: int
    reference: str
    section_id: int
    from_code: str
    to_code: str
    alloc_date: str
    window_start_min: int
    window_end_min: int
    passenger_paths: int
    freight_paths: int
    empty_paths: int
    engineering_paths: int
    reserve_paths: int
    status: str
    approved_by: str | None
    created_by: str

    presentation_drop_extra = ("from_code", "to_code", "window_start_min", "window_end_min")

    @property
    def section_label(self) -> str:
        return f"{self.from_code}-{self.to_code}"

    @property
    def total_paths(self) -> int:
        return sum(getattr(self, share) for share in _SHARES)

    @property
    def window_minutes(self) -> int:
        return self.window_end_min - self.window_start_min

    def presentation_extra(self) -> values.Report:
        return {
            "section": self.section_label,
            "window_start": values.format_clock(self.window_start_min),
            "window_end": values.format_clock(self.window_end_min),
            "total_paths": self.total_paths,
        }


_ALLOCATION_SELECT = (
    "SELECT a.*, s.from_code AS from_code, s.to_code AS to_code "
    "FROM capacity_allocations a JOIN sections s ON s.id = a.section_id "
)
_allocation_from_row = records.row_factory(CapacityAllocation)

get_allocation = records.reference_getter(
    _ALLOCATION_SELECT + "WHERE a.reference = ?", _allocation_from_row, "capacity allocation"
)

list_allocations = records.list_factory(
    _ALLOCATION_SELECT,
    _allocation_from_row,
    "a.alloc_date, a.window_start_min, a.reference",
    (
        records.choice_filter("status", "a.status", ALLOCATION_STATUSES, field="status"),
        records.date_filter("alloc_date", "a.alloc_date", field="alloc_date"),
        records.section_filter("a.section_id", network.section_filter_id),
    ),
)


@dataclass(frozen=True)
class AllocationDraft:
    """A capacity allocation as the planner states it."""

    section_from: str
    section_to: str
    alloc_date: str
    window_start_min: int
    window_end_min: int
    passenger_paths: int = 0
    freight_paths: int = 0
    empty_paths: int = 0
    engineering_paths: int = 0
    reserve_paths: int = 0


def _available(store: Store, allocation: CapacityAllocation) -> tuple[int, capacity.Standard]:
    section = network.require_section(store, allocation.from_code, allocation.to_code)
    standard = capacity.standard_for(
        store,
        section,
        on_date=values.parse_date(allocation.alloc_date, field="date"),
        window_start_min=allocation.window_start_min,
    )
    return capacity.capacity_paths(section, allocation.window_minutes, standard.headway_min), (
        standard
    )


def create_allocation(
    store: Store, actor: str | None, draft: AllocationDraft
) -> CapacityAllocation:
    """Draft one allocation; width is judged at approval, not drafting."""
    day = values.parse_date(draft.alloc_date, field="alloc_date").isoformat()
    start = values.int_range(draft.window_start_min, "window_start", 0, 2879)
    end = values.int_range(draft.window_end_min, "window_end", 0, 2879)
    if end <= start:
        raise ConflictError("allocation window ends before it starts", code="allocation_window")
    shares = {share: values.int_range(getattr(draft, share), share, 0, 10000) for share in _SHARES}
    if sum(shares.values()) == 0:
        raise ConflictError("an allocation of no paths allocates nothing", code="allocation_empty")
    with store.mutation(actor) as who:
        section = network.require_section(store, draft.section_from, draft.section_to)
        reference = records.new_reference(store, "capacity_allocations", "ALLOC")
        records.insert_register(
            store,
            who,
            "capacity_allocations",
            {
                "reference": reference,
                "section_id": section.id,
                "alloc_date": day,
                "window_start_min": start,
                "window_end_min": end,
                **shares,
            },
            (
                "capacity.allocation_create",
                "capacity_allocation",
                reference,
                f"{section.label} {day} {sum(shares.values())} paths divided",
            ),
        )
    observability.log_event(
        "capacity.allocation_created",
        entity="capacity_allocation",
        reference=reference,
        actor=actor,
    )
    return get_allocation(store, reference)


def allocation_detail(store: Store, reference: str) -> values.Report:
    """One allocation judged: shares, remainder, use already committed.

    ``committed`` counts published traversals starting in the
    window by kind, so each share can be read against the trains
    already holding paths; a share below its committed use is
    over-committed and named. The reserve is judged against the
    profile buffer expectation only as a share -- whether the
    reserve is enough is the robustness board's question.
    """
    allocation = get_allocation(store, reference)
    available, standard = _available(store, allocation)
    legs = [
        leg
        for leg in capacity.day_traversals(store, allocation.alloc_date)
        if leg.section_id == allocation.section_id
        and allocation.window_start_min <= leg.start_min < allocation.window_end_min
    ]
    committed = {
        "passenger": sum(1 for leg in legs if leg.kind == "passenger"),
        "freight": sum(1 for leg in legs if leg.kind == "freight"),
        "empty": sum(1 for leg in legs if leg.kind == "empty"),
    }
    shares: values.Report = {}
    over_committed: list[str] = []
    for share in _SHARES:
        paths = int(getattr(allocation, share))
        kind = share.removesuffix("_paths")
        entry: values.Report = {
            "paths": paths,
            "share_bp": capacity.share_bp(paths, available),
        }
        if kind in committed:
            entry["committed"] = committed[kind]
            entry["headroom"] = paths - committed[kind]
            if committed[kind] > paths:
                over_committed.append(kind)
        shares[kind] = entry
    remainder = available - allocation.total_paths
    return {
        **allocation.to_dict(),
        "standard": standard.to_dict(),
        "paths_available": available,
        "shares": shares,
        "unallocated_paths": remainder,
        "over_allocated": remainder < 0,
        "over_committed": over_committed,
        "partial": remainder < 0 or bool(over_committed),
    }


def set_allocation_status(
    store: Store, actor: str | None, reference: str, target: str
) -> CapacityAllocation:
    """Approve an allocation (second person, width judged) or supersede it.

    Approval refuses its author, refuses a division wider than
    the window carries at the planning headway, and refuses a
    second approved allocation over the same section, date and
    overlapping window -- two approved divisions of one window
    promise the same paths twice.
    """
    wanted = values.require_choice(target, ALLOCATION_STATUSES, field="status")
    with store.mutation(actor) as who:
        allocation = get_allocation(store, reference)
        require_transition(
            f"capacity allocation {allocation.reference}",
            allocation.status,
            wanted,
            _TRANSITIONS,
        )
        extra: dict[str, object] = {}
        if wanted == "approved":
            if who == allocation.created_by:
                raise ConflictError(
                    f"capacity allocation {allocation.reference} was stated by {who}; "
                    "approval takes a second person",
                    code="segregation_of_duties",
                )
            available, _standard = _available(store, allocation)
            if allocation.total_paths > available:
                raise ConflictError(
                    f"allocation divides {allocation.total_paths} paths but "
                    f"{allocation.section_label} carries {available} in that window",
                    code="allocation_over_capacity",
                )
            for other in list_allocations(
                store, status="approved", alloc_date=allocation.alloc_date
            ):
                if other.id == allocation.id or other.section_id != allocation.section_id:
                    continue
                if (
                    other.window_start_min < allocation.window_end_min
                    and allocation.window_start_min < other.window_end_min
                ):
                    raise ConflictError(
                        f"capacity allocation {other.reference} already divides "
                        f"{allocation.section_label} in an overlapping window",
                        code="allocation_overlap",
                    )
            extra = {"approved_by": who}
        records.update_status(
            store,
            who,
            "capacity_allocations",
            allocation.id,
            wanted,
            (
                f"capacity.allocation_{wanted}",
                "capacity_allocation",
                allocation.reference,
                allocation.section_label,
            ),
            extra=extra,
        )
    observability.log_event(
        f"capacity.allocation_{wanted}",
        entity="capacity_allocation",
        reference=reference,
        actor=actor,
    )
    return get_allocation(store, reference)


def allocation_board(store: Store, *, on_date: str) -> values.Report:
    """Every allocation touching one date, judged, with the gaps named.

    Sections with published paths but no approved allocation that
    day are listed as unallocated sections: capacity being used
    without a division is exactly what the board exists to catch.
    """
    day = values.parse_date(on_date, field="date").isoformat()
    allocations = list_allocations(store, alloc_date=day)
    details = [allocation_detail(store, item.reference) for item in allocations]
    approved_sections = {item.section_id for item in allocations if item.status == "approved"}
    sections = {section.id: section for section in network.list_sections(store)}
    used_sections = {leg.section_id for leg in capacity.day_traversals(store, day)}
    unallocated = sorted(
        sections[section_id].label
        for section_id in used_sections - approved_sections
        if section_id in sections
    )
    return {
        "date": day,
        "allocations": details,
        "approved": sum(1 for item in allocations if item.status == "approved"),
        "draft": sum(1 for item in allocations if item.status == "draft"),
        "unallocated_sections": unallocated,
        "partial": bool(unallocated) or any(detail["partial"] for detail in details),
    }

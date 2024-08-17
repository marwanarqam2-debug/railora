"""Path requests: asking for a path, and the depth of the answer.

An operator who wants a train the timetable does not yet hold
submits a path request: kind, route, date, an earliest/latest
departure window and the departure they would choose. Submission
freezes the legs the shortest route implies -- each leg timed at
the section's minimum running time plus the planning buffer --
so the conflict answer judged then can be re-read after the
timetable moves, and a refused request keeps the evidence of why.

Conflict depth is more than a clash list. Each leg is judged
against the published timetable (headway spacing same-direction,
occupation on single track), against approved possessions
closing the section, and against paths already accepted for
other operators. Every clash is weighted -- a possession closure
blocks, a single-track occupation blocks, a headway squeeze
tightens -- and the verdict follows the weight: clear, tight or
blocked. A blocked request is marked conflicted at submission,
can be retimed inside its window (legs re-frozen, judgement
re-made), and the assessment names the nearest departure in the
window that would run clear, so refusal comes with the nearest
yes attached. Acceptance is a second person and refuses a
blocked path outright; there is no force flag, because a path
through a possession is not a decision, it is an incident.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import ClassVar

from railora import (
    capacity,
    capacity_conflicts,
    network,
    observability,
    records,
    values,
)
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.records import choice_filters, insert_register
from railora.store import Store

RequestLeg = capacity_conflicts.RequestLeg

REQUEST_KINDS = ("passenger", "freight", "empty", "engineering")
REQUEST_STATUSES = ("submitted", "accepted", "rejected", "withdrawn", "conflicted")
_TRANSITIONS: Transitions = {
    "submitted": ("accepted", "rejected", "withdrawn", "conflicted"),
    "conflicted": ("submitted", "rejected", "withdrawn"),
    "accepted": ("withdrawn",),
    "rejected": (),
    "withdrawn": (),
}


@dataclass(frozen=True)
class PathRequest(records.ReferencedRecord):
    id: int
    reference: str
    kind: str
    origin_code: str
    destination_code: str
    travel_date: str
    earliest_min: int
    latest_min: int
    desired_min: int
    priority: int
    status: str
    decided_by: str | None
    decision_note: str
    created_by: str
    leg_count: int = 0

    presentation_drop_extra = ("earliest_min", "latest_min", "desired_min")
    presentation_rename: ClassVar[dict[str, str]] = {
        "origin_code": "origin",
        "destination_code": "destination",
    }

    @property
    def open(self) -> bool:
        return self.status in ("submitted", "conflicted")

    def presentation_extra(self) -> values.Report:
        return {
            "earliest": values.format_clock(self.earliest_min),
            "latest": values.format_clock(self.latest_min),
            "desired": values.format_clock(self.desired_min),
            "open": self.open,
        }


_REQUEST_SELECT = (
    "SELECT r.*, (SELECT COUNT(*) FROM path_request_legs l "
    "WHERE l.request_id = r.id) AS leg_count FROM path_requests r "
)
_request_from_row = records.row_factory(PathRequest)

get_request = records.reference_getter(
    _REQUEST_SELECT + "WHERE r.reference = ?", _request_from_row, "path request"
)

list_requests = records.list_factory(
    _REQUEST_SELECT,
    _request_from_row,
    "r.travel_date, r.priority, r.desired_min",
    (
        *choice_filters(
            ("status", "r.status", REQUEST_STATUSES),
            ("kind", "r.kind", REQUEST_KINDS),
        ),
        records.date_filter("travel_date", "r.travel_date", field="travel_date"),
    ),
)


def request_legs(store: Store, request: PathRequest) -> list[RequestLeg]:
    rows = store.fetchall(
        "SELECT * FROM path_request_legs WHERE request_id = ? ORDER BY seq",
        (request.id,),
    )
    return [capacity_conflicts.leg_from_row(row) for row in rows]


def _freeze_legs(
    store: Store,
    request_id: int,
    origin: str,
    destination: str,
    *,
    day: str,
    depart_min: int,
) -> list[RequestLeg]:
    """Time the shortest route from ``depart_min`` and store its legs."""
    route = network.find_route(store, origin, destination)
    store.execute("DELETE FROM path_request_legs WHERE request_id = ?", (request_id,))
    cursor = depart_min
    legs: list[RequestLeg] = []
    for seq, section in enumerate(route.sections, start=1):
        from_code = route.stations[seq - 1]
        to_code = route.stations[seq]
        standard = capacity.standard_for(
            store,
            section,
            on_date=values.parse_date(day, field="date"),
            window_start_min=cursor,
        )
        running = math.ceil(section.min_running_minutes) + standard.buffer_min
        leg_id = store.insert_id(
            "INSERT INTO path_request_legs(request_id, seq, section_id, from_code, "
            "to_code, entry_min, exit_min) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (request_id, seq, section.id, from_code, to_code, cursor, cursor + running),
        )
        legs.append(
            RequestLeg(
                leg_id,
                request_id,
                seq,
                section.id,
                from_code,
                to_code,
                cursor,
                cursor + running,
            )
        )
        cursor += running
    return legs


@dataclass(frozen=True)
class RequestDraft:
    """A path request as the operator states it."""

    kind: str
    origin: str
    destination: str
    travel_date: str
    earliest_min: int
    latest_min: int
    desired_min: int
    priority: int = 5


def assess_request(store: Store, reference: str) -> values.Report:
    """Conflict depth for one request, with the nearest clear departure.

    The retime search steps through the request's own window at
    the planning headway and re-times the route at each step
    without storing anything; the first departure judged clear
    (or, failing that, merely tight) nearest the desired time is
    the suggestion. Searching only the stated window keeps the
    answer inside what the operator said they could accept.
    """
    request = get_request(store, reference)
    legs = request_legs(store, request)
    clashes = capacity_conflicts.judge_legs(
        store, day=request.travel_date, legs=legs, exclude_request_id=request.id
    )
    verdict = capacity_conflicts.verdict(clashes)
    suggestion: values.Report | None = None
    if verdict != "clear":
        suggestion = capacity_conflicts.nearest_departure(store, request)
    return {
        "reference": request.reference,
        "kind": request.kind,
        "origin": request.origin_code,
        "destination": request.destination_code,
        "date": request.travel_date,
        "desired": values.format_clock(request.desired_min),
        "status": request.status,
        "priority": request.priority,
        "legs": [leg.to_dict() for leg in legs],
        "conflicts": clashes,
        "conflict_count": len(clashes),
        "depth": sum(
            capacity_conflicts.severity_weight(str(clash["severity"]))
            for clash in clashes
        ),
        "verdict": verdict,
        "suggested_departure": suggestion,
        "partial": verdict != "clear",
    }


def submit_request(store: Store, actor: str | None, draft: RequestDraft) -> PathRequest:
    """Submit one path request; blocked at birth means conflicted."""
    kind = values.require_choice(draft.kind, REQUEST_KINDS, field="kind")
    day = values.parse_date(draft.travel_date, field="travel_date").isoformat()
    earliest = values.int_range(draft.earliest_min, "earliest", 0, 2879)
    latest = values.int_range(draft.latest_min, "latest", 0, 2879)
    desired = values.int_range(draft.desired_min, "desired", 0, 2879)
    priority = values.int_range(draft.priority, "priority", 1, 9)
    if latest < earliest:
        raise ConflictError(
            "path request window ends before it starts", code="request_window"
        )
    if not earliest <= desired <= latest:
        raise ConflictError(
            "desired departure sits outside the stated window", code="request_window"
        )
    with store.mutation(actor) as who:
        origin = network.get_station(store, draft.origin).code
        destination = network.get_station(store, draft.destination).code
        values.require_distinct_stations(origin, destination)
        reference = records.new_reference(store, "path_requests", "PATH")
        request_id = insert_register(
            store,
            who,
            "path_requests",
            (
                "capacity.path_submit",
                "path_request",
                reference,
                f"{kind} {origin}-{destination} {day} desired {values.format_clock(desired)}",
            ),
            reference,
            kind=kind,
            origin_code=origin,
            destination_code=destination,
            travel_date=day,
            earliest_min=earliest,
            latest_min=latest,
            desired_min=desired,
            priority=priority,
        )
        legs = _freeze_legs(
            store, request_id, origin, destination, day=day, depart_min=desired
        )
        clashes = capacity_conflicts.judge_legs(
            store, day=day, legs=legs, exclude_request_id=request_id
        )
        if capacity_conflicts.verdict(clashes) == "blocked":
            store.execute(
                "UPDATE path_requests SET status = 'conflicted' WHERE id = ?",
                (request_id,),
            )
            store.audit(
                who,
                "capacity.path_conflicted",
                "path_request",
                reference,
                f"{len(clashes)} clashes at submission",
            )
    observability.log_mutation(
        "capacity.path_submitted", "path_request", reference, actor, kind
    )
    return get_request(store, reference)


def retime_request(
    store: Store, actor: str | None, reference: str, *, desired_min: int
) -> PathRequest:
    """Move an open request inside its window and re-judge it."""
    desired = values.int_range(desired_min, "desired", 0, 2879)
    with store.mutation(actor) as who:
        request = get_request(store, reference)
        if not request.open:
            raise StateError(
                f"path request {request.reference} is {request.status}; "
                "only an open request can be retimed",
                code="request_not_open",
            )
        if not request.earliest_min <= desired <= request.latest_min:
            raise ConflictError(
                "desired departure sits outside the stated window",
                code="request_window",
            )
        legs = _freeze_legs(
            store,
            request.id,
            request.origin_code,
            request.destination_code,
            day=request.travel_date,
            depart_min=desired,
        )
        clashes = capacity_conflicts.judge_legs(
            store, day=request.travel_date, legs=legs, exclude_request_id=request.id
        )
        status = (
            "conflicted"
            if capacity_conflicts.verdict(clashes) == "blocked"
            else "submitted"
        )
        store.execute(
            "UPDATE path_requests SET desired_min = ?, status = ? WHERE id = ?",
            (desired, status, request.id),
        )
        store.audit(
            who,
            "capacity.path_retime",
            "path_request",
            request.reference,
            f"desired {values.format_clock(desired)} judged {status}",
        )
    observability.log_mutation(
        "capacity.path_retimed", "path_request", reference, actor
    )
    return get_request(store, reference)


def decide_request(
    store: Store,
    actor: str | None,
    reference: str,
    decision: str,
    *,
    note: str = "",
) -> PathRequest:
    """Accept, reject or withdraw a path request, on the record.

    Acceptance and rejection take a second person -- the operator
    who asked does not grant their own path -- and acceptance
    re-judges the frozen legs at decision time, refusing a path
    the timetable has since blocked. Rejection requires the note
    that tells the operator why; withdrawal is the requester's
    own act and needs no second pair of eyes.
    """
    wanted = values.require_choice(decision, REQUEST_STATUSES, field="status")
    if wanted not in ("accepted", "rejected", "withdrawn"):
        raise StateError(
            f"path requests are not decided to {wanted}", code="request_decision"
        )
    with store.mutation(actor) as who:
        request = get_request(store, reference)
        require_transition(
            f"path request {request.reference}", request.status, wanted, _TRANSITIONS
        )
        if wanted in ("accepted", "rejected") and who == request.created_by:
            raise ConflictError(
                f"path request {request.reference} was submitted by {who}; "
                "the decision takes a second person",
                code="segregation_of_duties",
            )
        if wanted == "withdrawn" and who != request.created_by:
            raise ConflictError(
                f"path request {request.reference} was submitted by "
                f"{request.created_by}; withdrawal is the requester's own act",
                code="segregation_of_duties",
            )
        if wanted == "rejected" and not note.strip():
            raise ConflictError(
                "a rejected path request states why", code="request_decision_note"
            )
        if wanted == "accepted":
            clashes = capacity_conflicts.judge_legs(
                store,
                day=request.travel_date,
                legs=request_legs(store, request),
                exclude_request_id=request.id,
            )
            if capacity_conflicts.verdict(clashes) == "blocked":
                raise ConflictError(
                    f"path request {request.reference} is blocked by "
                    f"{len(clashes)} clashes; retime it before acceptance",
                    code="path_blocked",
                )
        records.update_status(
            store,
            who,
            "path_requests",
            request.id,
            wanted,
            (
                f"capacity.path_{wanted}",
                "path_request",
                request.reference,
                note.strip() or wanted,
            ),
            extra={"decided_by": who, "decision_note": note.strip()},
        )
    observability.log_mutation(
        f"capacity.path_{wanted}", "path_request", reference, actor
    )
    return get_request(store, reference)

"""Timetable robustness: where the buffers are, and what they absorb.

A timetable's robustness is the slack it carries: minutes
scheduled beyond the fastest possible running on each leg, and
dwell beyond the minimum a stop needs. This module measures that
slack service by service -- total buffer, the tightest single
buffer, and recovery margin as a share of the journey -- rates
it, and answers the operational question directly: if this train
starts ``delay`` minutes late, how late does it arrive after its
own buffers absorb what they can, leg by leg in order, because
buffer after the delay point cannot help before it.

Assessments freeze the judgement: an assessment records one
service's buffer position as measured on the day, accepted
assessments are the figure quoted in planning arguments, and a
void assessment stays readable so a superseded judgement is not
mistaken for never having been made. The live measurement and
the frozen assessment use the same arithmetic, stated once here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import ClassVar

from railora import capacity, network, observability, records, timetable, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store

RATINGS = ("robust", "adequate", "tight", "fragile")
ASSESSMENT_STATUSES = ("recorded", "accepted", "void")
MIN_DWELL_MIN = 1
_TRANSITIONS: Transitions = {
    "recorded": ("accepted", "void"),
    "accepted": ("void",),
    "void": (),
}


def rating_for(*, min_buffer_min: int, recovery_bp: int) -> str:
    """The robustness rating one buffer position earns.

    Both readings must pass: a generous total hiding one leg with
    no slack at all is fragile where it matters, and a healthy
    minimum inside a journey with almost no recovery share is
    tight however it is spread.
    """
    if min_buffer_min <= 0 or recovery_bp < 300:
        return "fragile"
    if min_buffer_min <= 1 or recovery_bp < 600:
        return "tight"
    if min_buffer_min <= 3 or recovery_bp < 1000:
        return "adequate"
    return "robust"


def _leg_buffers(store: Store, service: timetable.Service) -> list[values.Report]:
    sections = network.sections_by_pair(store)
    legs: list[values.Report] = []
    for previous, current in zip(service.stops, service.stops[1:], strict=False):
        section = sections.get((previous.station_code, current.station_code))
        if section is None or previous.departure_min is None:
            continue
        scheduled = current.start_min - previous.departure_min
        fastest = math.ceil(section.min_running_minutes)
        legs.append(
            {
                "section": f"{previous.station_code}-{current.station_code}",
                "scheduled_min": scheduled,
                "fastest_min": fastest,
                "buffer_min": scheduled - fastest,
            }
        )
    return legs


def _dwell_buffers(service: timetable.Service) -> list[values.Report]:
    dwells: list[values.Report] = []
    for stop in service.stops[1:-1]:
        if stop.arrival_min is None or stop.departure_min is None:
            continue
        dwell = stop.departure_min - stop.arrival_min
        dwells.append(
            {
                "station": stop.station_code,
                "dwell_min": dwell,
                "buffer_min": dwell - MIN_DWELL_MIN,
            }
        )
    return dwells


def service_robustness(store: Store, code: str, service_date: str) -> values.Report:
    """One service's buffer position, measured live.

    Journey minutes run first departure to last arrival; recovery
    margin is total buffer as a share of that journey. A service
    with no measurable legs reports partial rather than a rating
    invented from nothing.
    """
    service = timetable.get_service(store, code, service_date)
    legs = _leg_buffers(store, service)
    dwells = _dwell_buffers(service)
    buffers = [values.as_int(leg["buffer_min"]) for leg in legs] + [
        values.as_int(dwell["buffer_min"]) for dwell in dwells
    ]
    total = sum(buffers)
    journey = (
        service.stops[-1].end_min - service.stops[0].start_min if len(service.stops) >= 2 else 0
    )
    recovery = capacity.share_bp(total, journey) or 0
    minimum = min(buffers) if buffers else 0
    return {
        **service.summary_fields(),
        "legs": legs,
        "dwells": dwells,
        "journey_min": journey,
        "total_buffer_min": total,
        "min_buffer_min": minimum,
        "recovery_bp": recovery,
        "rating": rating_for(min_buffer_min=minimum, recovery_bp=recovery) if buffers else None,
        "partial": not buffers,
    }


def delay_scenario(store: Store, code: str, service_date: str, *, delay_min: int) -> values.Report:
    """What a starting delay becomes after the service's own buffers.

    Buffers absorb in journey order -- leg slack, then the dwell
    at the next stop, then the next leg -- so the residual delay
    at each arrival is stated, not just the final one. A delay
    fully absorbed still names the leg that absorbed the last of
    it, which is where the timetable earned its keep.
    """
    delay = values.int_range(delay_min, "delay_min", 0, 10000)
    service = timetable.get_service(store, code, service_date)
    legs = _leg_buffers(store, service)
    dwells = {
        str(dwell["station"]): values.as_int(dwell["buffer_min"])
        for dwell in _dwell_buffers(service)
    }
    residual = delay
    steps: list[values.Report] = []
    absorbed_at: str | None = None
    for leg in legs:
        before = residual
        residual = max(0, residual - values.as_int(leg["buffer_min"]))
        if before > 0 and residual == 0 and absorbed_at is None:
            absorbed_at = str(leg["section"])
        steps.append(
            {
                "section": leg["section"],
                "buffer_min": leg["buffer_min"],
                "delay_before_min": before,
                "delay_after_min": residual,
            }
        )
        station = str(leg["section"]).split("-")[-1]
        if station in dwells and residual > 0:
            residual = max(0, residual - dwells[station])
    return {
        **service.summary_fields(),
        "starting_delay_min": delay,
        "arrival_delay_min": residual,
        "absorbed_min": delay - residual,
        "fully_absorbed": residual == 0 and delay > 0,
        "absorbed_at": absorbed_at,
        "steps": steps,
        "partial": residual > 0,
    }


@dataclass(frozen=True)
class RobustnessAssessment(records.ReferencedRecord):
    id: int
    reference: str
    service_code: str
    service_date: str
    assessed_on: str
    total_buffer_min: int
    min_buffer_min: int
    recovery_bp: int
    rating: str
    status: str
    note: str
    created_by: str

    presentation_rename: ClassVar[dict[str, str]] = {
        "service_code": "service",
        "service_date": "date",
    }


_assessment_from_row = records.row_factory(RobustnessAssessment)

get_assessment = records.reference_getter(
    "SELECT * FROM robustness_assessments WHERE reference = ?",
    _assessment_from_row,
    "robustness assessment",
)

list_assessments = records.list_factory(
    "SELECT * FROM robustness_assessments ",
    _assessment_from_row,
    "assessed_on, reference",
    (
        *records.choice_filters(
            ("status", "status", ASSESSMENT_STATUSES),
            ("rating", "rating", RATINGS),
        ),
        records.code_filter("service_code", "service_code", field="service code"),
    ),
)


def assess_service(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    *,
    assessed_on: str | None = None,
    note: str = "",
) -> RobustnessAssessment:
    """Freeze one service's measured buffer position as an assessment."""
    day = values.date_or_today(assessed_on, field="assessed_on").isoformat()
    measured = service_robustness(store, code, service_date)
    if measured["partial"]:
        raise ConflictError(
            f"service {code} has no measurable legs to assess", code="robustness_unmeasurable"
        )
    with store.mutation(actor) as who:
        reference = records.new_reference(store, "robustness_assessments", "ROB")
        records.insert_register(
            store,
            who,
            "robustness_assessments",
            {
                "reference": reference,
                "service_code": str(measured["service"]),
                "service_date": str(measured["date"]),
                "assessed_on": day,
                "total_buffer_min": values.as_int(measured["total_buffer_min"]),
                "min_buffer_min": values.as_int(measured["min_buffer_min"]),
                "recovery_bp": values.as_int(measured["recovery_bp"]),
                "rating": str(measured["rating"]),
                "note": values.optional_text(note, field="note"),
            },
            (
                "capacity.robustness_assess",
                "robustness_assessment",
                reference,
                f"{measured['service']}@{measured['date']} rated {measured['rating']}",
            ),
        )
    observability.log_event(
        "capacity.robustness_assessed",
        entity="robustness_assessment",
        reference=reference,
        actor=actor,
        detail=str(measured["rating"]),
    )
    return get_assessment(store, reference)


def set_assessment_status(
    store: Store, actor: str | None, reference: str, target: str
) -> RobustnessAssessment:
    """Accept an assessment (second person) or void it."""
    wanted = values.require_choice(target, ASSESSMENT_STATUSES, field="status")
    with store.mutation(actor) as who:
        assessment = get_assessment(store, reference)
        require_transition(
            f"robustness assessment {assessment.reference}",
            assessment.status,
            wanted,
            _TRANSITIONS,
        )
        if wanted == "accepted" and who == assessment.created_by:
            raise ConflictError(
                f"robustness assessment {assessment.reference} was recorded by {who}; "
                "acceptance takes a second person",
                code="segregation_of_duties",
            )
        records.update_status(
            store,
            who,
            "robustness_assessments",
            assessment.id,
            wanted,
            (
                f"capacity.robustness_{wanted}",
                "robustness_assessment",
                assessment.reference,
                assessment.rating,
            ),
        )
    observability.log_event(
        f"capacity.robustness_{wanted}",
        entity="robustness_assessment",
        reference=reference,
        actor=actor,
    )
    return get_assessment(store, reference)


def robustness_board(store: Store, *, on_date: str) -> values.Report:
    """Every published service that day rated, tightest first.

    The board is the timetable planner's morning question -- which
    of today's trains has no slack to give -- so fragile and tight
    services lead, and the rating counts state the day whole.
    """
    day = values.parse_date(on_date, field="date").isoformat()
    rows: list[values.Report] = []
    for service in timetable.list_services(store, service_date=day):
        if service.status not in ("published", "completed"):
            continue
        measured = service_robustness(store, service.code, day)
        if measured["partial"]:
            continue
        rows.append(
            {
                "service": service.code,
                "kind": service.kind,
                "rating": measured["rating"],
                "total_buffer_min": measured["total_buffer_min"],
                "min_buffer_min": measured["min_buffer_min"],
                "recovery_bp": measured["recovery_bp"],
            }
        )
    order = {rating: index for index, rating in enumerate(reversed(RATINGS))}
    rows.sort(key=lambda row: (order[str(row["rating"])], str(row["service"])))
    counts = {rating: sum(1 for row in rows if row["rating"] == rating) for rating in RATINGS}
    return {
        "date": day,
        "services": rows,
        "ratings": counts,
        "fragile": counts["fragile"],
        "partial": counts["fragile"] > 0,
    }

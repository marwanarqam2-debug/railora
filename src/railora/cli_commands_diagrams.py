"""Diagram command dispatch: diagrams to handbook."""

from __future__ import annotations

import railora.diagram_feasibility as feasibility
import railora.diagram_legs as legs
import railora.diagram_reference as reference
import railora.diagram_reports as reports
import railora.diagram_swaps as swaps
import railora.diagrams as diagrams
from railora import cli_handlers as handlers
from railora.values import parse_clock


def _leg_minutes(text: str | None, day_offset: int | None, field: str) -> int | None:
    """A leg clock plus its day offset, in diagram minutes."""
    if text is None:
        return None
    return parse_clock(text, field=field) + 1440 * (day_offset or 0)


def _diagram_transition(target: str) -> handlers.Handler:
    return lambda args, store: legs.transition_diagram(
        store, args.actor, args.reference, target
    ).to_dict()


def _window_transition(target: str) -> handlers.Handler:
    return lambda args, store: feasibility.transition_window(
        store, args.actor, args.reference, target
    ).to_dict()


def _swap_transition(target: str) -> handlers.Handler:
    return lambda args, store: swaps.transition_swap(
        store, args.actor, args.reference, target
    ).to_dict()


def _short_transition(target: str) -> handlers.Handler:
    return lambda args, store: swaps.transition_short_formation(
        store,
        args.actor,
        args.reference,
        target,
        mitigation=args.mitigation,
        notice_issued=True if args.notice else None,
    ).to_dict()


DIAGRAM_COMMANDS: dict[str, handlers.Handler] = {
    "create": lambda args, store: diagrams.create_diagram(
        store,
        args.actor,
        args.unit,
        args.date,
        start_station=args.start,
        kind=args.kind or "base",
        disruption_reference=args.disruption,
        end_station=args.end_station,
        depot_code=args.depot,
        min_turnaround_min=args.min_turnaround or diagrams.DEFAULT_MIN_TURNAROUND_MIN,
        required_seats=args.required_seats or 0,
        notes=args.notes or "",
    ).to_dict(),
    "list": lambda args, store: handlers.dicts(
        diagrams.list_diagrams(
            store, on_date=args.on_date, unit_code=args.unit, status=args.status, kind=args.kind
        )
    ),
    "show": handlers.call(legs.diagram_detail, "reference"),
    "publish": _diagram_transition("published"),
    "complete": _diagram_transition("completed"),
    "cancel": _diagram_transition("cancelled"),
    "leg": lambda args, store: legs.add_leg(
        store,
        args.actor,
        args.reference,
        args.kind,
        service_code=args.service,
        from_station=args.from_station,
        to_station=args.to_station,
        starts_min=_leg_minutes(args.starts, args.starts_day_offset, "starts"),
        ends_min=_leg_minutes(args.ends, args.ends_day_offset, "ends"),
        depot_code=args.depot,
        road_code=args.road,
        planned_seats=args.planned_seats or 0,
        planned_units=args.planned_units or 1,
        distance_m=args.distance_m or 0,
        notes=args.notes or "",
    ).to_dict(),
    "unleg": lambda args, store: legs.remove_leg(store, args.actor, args.reference, args.seq),
    "copy": lambda args, store: legs.copy_diagram(
        store,
        args.actor,
        args.reference,
        diagram_date=args.date,
        unit_code=args.unit,
        kind=args.kind,
        disruption_reference=args.disruption,
    ).to_dict(),
    "feasibility": handlers.call(feasibility.feasibility, "reference"),
    "board": handlers.dated_report(feasibility.day_board),
    "window": lambda args, store: feasibility.book_window(
        store,
        args.actor,
        args.unit,
        args.depot,
        args.kind,
        starts_on=args.starts_on,
        starts_min=parse_clock(args.starts_at, field="starts-at"),
        ends_on=args.ends_on,
        ends_min=parse_clock(args.ends_at, field="ends-at"),
        maintenance_record_id=args.record,
        notes=args.notes or "",
    ).to_dict(),
    "windows": lambda args, store: handlers.dicts(
        feasibility.list_windows(
            store,
            unit_code=args.unit,
            depot_code=args.depot,
            status=args.status,
            on_date=args.on_date,
        )
    ),
    "window-show": handlers.presented(feasibility.get_window, "reference"),
    "window-book": _window_transition("booked"),
    "window-start": _window_transition("in_progress"),
    "window-complete": _window_transition("completed"),
    "window-cancel": _window_transition("cancelled"),
    "swap": lambda args, store: swaps.plan_swap(
        store,
        args.actor,
        args.service,
        args.date,
        args.out_unit,
        args.in_unit,
        reason=args.reason,
        diagram_reference=args.diagram,
        notice_issued=args.notice,
    ).to_dict(),
    "swaps": lambda args, store: handlers.dicts(
        swaps.list_swaps(store, status=args.status, on_date=args.on_date)
    ),
    "swap-show": handlers.presented(swaps.get_swap, "reference"),
    "swap-apply": _swap_transition("applied"),
    "swap-cancel": _swap_transition("cancelled"),
    "short": lambda args, store: swaps.record_short_formation(
        store,
        args.actor,
        args.service,
        args.date,
        cause=args.cause,
        planned_seats=args.planned_seats,
        actual_seats=args.actual_seats,
        mitigation=args.mitigation or "none",
        notice_issued=args.notice,
        diagram_reference=args.diagram,
    ).to_dict(),
    "shorts": lambda args, store: handlers.dicts(
        swaps.list_short_formations(store, status=args.status, on_date=args.on_date)
    ),
    "short-show": handlers.presented(swaps.get_short_formation, "reference"),
    "short-mitigate": _short_transition("mitigated"),
    "short-close": _short_transition("closed"),
    "short-detect": handlers.dated_report(swaps.detect_short_formations),
    "crew-link": lambda args, store: reports.link_crew(
        store,
        args.actor,
        args.reference,
        args.crew,
        role=args.role,
        from_seq=args.from_seq,
        to_seq=args.to_seq,
    ).to_dict(),
    "crew-links": lambda args, store: handlers.dicts(
        reports.list_crew_links(store, args.reference)
    ),
    "crew-linkage": handlers.call(reports.crew_linkage, "reference"),
    "efficiency": handlers.call(reports.efficiency, "reference"),
    "efficiency-day": handlers.dated_report(reports.day_efficiency),
    "contingency": handlers.dated_report(reports.contingency_board),
    "snapshot": handlers.call(reports.snapshot, on_date=None),
    "plan": handlers.horizon_plan(reports.diagram_plan, default_days=7),
    "report": handlers.range_report(reports.diagram_report),
    "handbook": handlers.handbook_handler(reference),
    "glossary": handlers.glossary_handler(reference),
    "standards": handlers.reference_handler(
        reference.standard_search, reference.standard, reference.standards, "standard"
    ),
}

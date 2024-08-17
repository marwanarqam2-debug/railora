"""Diagram efficiency, contingency, crew linkage and range reports.

Efficiency is derived, never stored: revenue minutes and
distance against empty running, turnaround and idle time, per
diagram and per day, so a plan that wastes a unit says so in
numbers a planner can argue with. Contingency reporting pairs
each disruption with the diagrams declared against it and the
base diagrams they replace. Crew linkage ties crew members to a
span of legs and judges the link against the service roster --
a linked driver nobody rostered, or a revenue leg with no linked
driver, is a gap stated before the day starts, not discovered
at departure.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import ClassVar

from railora import (
    crew,
    diagram_feasibility,
    diagram_legs,
    diagram_swaps,
    diagrams,
    records,
    timetable,
    values,
)
from railora.errors import ConflictError, IntegrityConflictError, StateError
from railora.records import insert_register
from railora.store import Store

LINK_ROLES = ("driver", "conductor", "shunter")


@dataclass(frozen=True)
class CrewLink(records.Record):
    id: int
    diagram_id: int
    crew_id: int
    role: str
    from_seq: int
    to_seq: int
    created_by: str
    created_at: str
    crew_code: str = ""
    crew_name: str = ""
    diagram_reference: str = ""

    presentation_drop = ("id", "diagram_id", "crew_id")
    presentation_rename: ClassVar[dict[str, str]] = {
        "crew_code": "crew",
        "diagram_reference": "diagram",
    }


_LINK_SELECT = (
    "SELECT k.*, c.code AS crew_code, c.name AS crew_name, "
    "d.reference AS diagram_reference FROM diagram_crew_links k "
    "JOIN crew_members c ON c.id = k.crew_id "
    "JOIN unit_diagrams d ON d.id = k.diagram_id "
)
_link_from_row = records.row_factory(CrewLink)


def list_crew_links(store: Store, reference: str) -> list[CrewLink]:
    """Crew linked to one diagram, in leg order."""
    linked_diagram = diagrams.get_diagram(store, reference)
    return store.query(
        _LINK_SELECT + "WHERE k.diagram_id = ? ORDER BY k.from_seq, k.role, c.code",
        (linked_diagram.id,),
        _link_from_row,
    )


def link_crew(
    store: Store,
    actor: str | None,
    reference: str,
    crew_code: str,
    *,
    role: str,
    from_seq: int,
    to_seq: int,
) -> CrewLink:
    """Tie one crew member to a span of a diagram's legs."""
    link_role = values.require_choice(role, LINK_ROLES, field="role")
    link_from = values.int_range(from_seq, "from_seq", 1, 10000)
    link_to = values.int_range(to_seq, "to_seq", 1, 10000)
    if link_to < link_from:
        raise ConflictError(
            "a crew link ends at or after it starts", code="crew_link_span"
        )
    with store.mutation(actor) as who:
        link_diagram = diagrams.get_diagram(store, reference)
        if link_diagram.status in ("completed", "cancelled"):
            raise StateError(
                f"diagram {link_diagram.reference} is {link_diagram.status}",
                code="crew_link_closed",
            )
        link_member = crew.get_member(store, crew_code)
        if link_member.role != link_role:
            raise ConflictError(
                f"{link_member.code} is a {link_member.role}, not a {link_role}",
                code="crew_link_role",
            )
        leg_seqs = {leg.seq for leg in diagram_legs.diagram_legs(store, link_diagram)}
        if link_from not in leg_seqs or link_to not in leg_seqs:
            raise ConflictError(
                f"diagram {link_diagram.reference} has no leg span {link_from}-{link_to}",
                code="crew_link_legs",
            )
        try:
            insert_register(
                store,
                who,
                "diagram_crew_links",
                (
                    "diagram.crew_link",
                    "unit_diagram",
                    link_diagram.reference,
                    link_member.code,
                ),
                diagram_id=link_diagram.id,
                crew_id=link_member.id,
                role=link_role,
                from_seq=link_from,
                to_seq=link_to,
            )
        except IntegrityConflictError as exc:
            raise ConflictError(
                f"{link_member.code} is already linked as {link_role} to {link_diagram.reference}",
                code="crew_link_exists",
            ) from exc
    return list_crew_links(store, reference)[-1]


def crew_linkage(store: Store, reference: str) -> values.Report:
    """Judge a diagram's crew links against the service roster.

    Every revenue leg needs a linked driver; every linked member
    must be rostered on each service leg in their span and
    qualified for its ends. Gaps are listed leg by leg.
    """
    linkage_diagram = diagrams.get_diagram(store, reference)
    linkage_legs = diagram_legs.diagram_legs(store, linkage_diagram)
    linkage_links = list_crew_links(store, reference)
    gaps: list[str] = []
    leg_entries: list[values.Report] = []
    for linkage_leg in linkage_legs:
        covering = [
            link
            for link in linkage_links
            if link.from_seq <= linkage_leg.seq <= link.to_seq
        ]
        leg_entries.append(
            {
                "seq": linkage_leg.seq,
                "leg_kind": linkage_leg.leg_kind,
                "service": linkage_leg.service_code,
                "crew": [
                    {"crew": link.crew_code, "role": link.role} for link in covering
                ],
            }
        )
        if linkage_leg.leg_kind != "service" or not linkage_leg.service_code:
            continue
        if not any(link.role == "driver" for link in covering):
            gaps.append(
                f"leg {linkage_leg.seq} ({linkage_leg.service_code}) has no linked driver"
            )
        leg_service = timetable.get_service(
            store, linkage_leg.service_code, linkage_diagram.diagram_date
        )
        rostered_codes = {member.code for member in crew.roster_for(store, leg_service)}
        for covering_link in covering:
            if covering_link.crew_code not in rostered_codes:
                gaps.append(
                    f"leg {linkage_leg.seq}: linked {covering_link.role} "
                    f"{covering_link.crew_code} is not rostered on "
                    f"{leg_service.code}"
                )
            member = crew.get_member(store, covering_link.crew_code)
            for end_station in (linkage_leg.from_station, linkage_leg.to_station):
                if end_station not in member.qualifications:
                    gaps.append(
                        f"leg {linkage_leg.seq}: {member.code} is not qualified for {end_station}"
                    )
    return {
        "diagram": linkage_diagram.reference,
        "date": linkage_diagram.diagram_date,
        "unit": linkage_diagram.unit_code,
        "links": [link.to_dict() for link in linkage_links],
        "legs": leg_entries,
        "gaps": gaps,
        "linked": not gaps,
        "partial": bool(gaps),
    }


def efficiency(store: Store, reference: str) -> values.Report:
    """One diagram's utilisation: revenue against joining work."""
    efficient_diagram = diagrams.get_diagram(store, reference)
    efficient_legs = diagram_legs.diagram_legs(store, efficient_diagram)
    summary = diagram_legs.diagram_summary(efficient_legs)
    minutes_by_kind = summary["minutes_by_kind"]
    revenue_min = (
        records.as_int(minutes_by_kind["service"])
        if isinstance(minutes_by_kind, dict)
        else 0
    )
    span_min = records.as_int(summary["span_min"])
    distance_m = records.as_int(summary["distance_m"])
    empty_m = records.as_int(summary["empty_distance_m"])
    return {
        "diagram": efficient_diagram.reference,
        "date": efficient_diagram.diagram_date,
        "unit": efficient_diagram.unit_code,
        "kind": efficient_diagram.kind,
        "status": efficient_diagram.status,
        **summary,
        "revenue_min": revenue_min,
        "utilisation_percent": round(revenue_min * 100 / span_min, 1)
        if span_min
        else None,
        "empty_percent": round(empty_m * 100 / distance_m, 1) if distance_m else None,
        "seat_km": round(
            sum(
                leg.planned_seats * leg.distance_m
                for leg in efficient_legs
                if leg.leg_kind == "service"
            )
            / 1000,
            1,
        ),
        "partial": efficient_diagram.status == "draft",
    }


def day_efficiency(store: Store, on_date: str) -> values.Report:
    """Every live diagram on a date ranked by utilisation."""
    efficiency_day = values.on_day(on_date)
    entries = [
        efficiency(store, day_diagram.reference)
        for day_diagram in diagrams.list_diagrams(
            store, on_date=efficiency_day.isoformat()
        )
        if day_diagram.status != "cancelled"
    ]
    entries.sort(
        key=lambda entry: (
            entry["utilisation_percent"] is None,
            -(entry["utilisation_percent"] or 0),  # type: ignore[operator]
        )
    )
    total_span = sum(records.as_int(entry["span_min"]) for entry in entries)
    total_revenue = sum(records.as_int(entry["revenue_min"]) for entry in entries)
    return {
        "as_of": efficiency_day.isoformat(),
        "diagrams": entries,
        "count": len(entries),
        "fleet_utilisation_percent": (
            round(total_revenue * 100 / total_span, 1) if total_span else None
        ),
        "empty_distance_m": sum(
            records.as_int(entry["empty_distance_m"]) for entry in entries
        ),
        "partial": any(bool(entry["partial"]) for entry in entries),
    }


def contingency_board(store: Store, on_date: str) -> values.Report:
    """Contingency diagrams on a date, paired with what they answer."""
    contingency_day = values.on_day(on_date)
    contingency_entries: list[values.Report] = []
    for contingency_diagram in diagrams.list_diagrams(
        store, on_date=contingency_day.isoformat(), kind="contingency"
    ):
        if contingency_diagram.status == "cancelled":
            continue
        base_diagram = next(
            (
                candidate
                for candidate in diagrams.list_diagrams(
                    store,
                    on_date=contingency_day.isoformat(),
                    unit_code=contingency_diagram.unit_code,
                    kind="base",
                )
                if candidate.status != "cancelled"
            ),
            None,
        )
        verdict = diagram_feasibility.feasibility(store, contingency_diagram.reference)
        contingency_entries.append(
            {
                "diagram": contingency_diagram.reference,
                "unit": contingency_diagram.unit_code,
                "disruption": contingency_diagram.disruption_reference,
                "status": contingency_diagram.status,
                "replaces": base_diagram.reference if base_diagram else None,
                "feasible": verdict["feasible"],
                "problems": verdict["problems"],
            }
        )
    return {
        "as_of": contingency_day.isoformat(),
        "contingency_diagrams": contingency_entries,
        "count": len(contingency_entries),
        "partial": any(not bool(entry["feasible"]) for entry in contingency_entries),
    }


def snapshot(store: Store, *, on_date: str) -> values.Report:
    """Planning counts and open risk across the diagram estate."""
    diagram_snapshot_day = values.on_day(on_date)
    day_diagrams = diagrams.list_diagrams(
        store, on_date=diagram_snapshot_day.isoformat()
    )
    live_day_diagrams = [d for d in day_diagrams if d.status != "cancelled"]
    open_shorts = diagram_swaps.list_short_formations(
        store, on_date=diagram_snapshot_day.isoformat()
    )
    planned_swaps = diagram_swaps.list_swaps(
        store, status="planned", on_date=diagram_snapshot_day.isoformat()
    )
    return {
        "as_of": diagram_snapshot_day.isoformat(),
        "diagrams": len(live_day_diagrams),
        "draft": sum(1 for d in live_day_diagrams if d.status == "draft"),
        "published": sum(1 for d in live_day_diagrams if d.status == "published"),
        "contingency": sum(1 for d in live_day_diagrams if d.kind == "contingency"),
        "units_diagrammed": len({d.unit_code for d in live_day_diagrams}),
        "service_legs": sum(d.service_legs for d in live_day_diagrams),
        "open_short_formations": sum(1 for s in open_shorts if s.status != "closed"),
        "shortfall_seats": sum(
            s.shortfall_seats for s in open_shorts if s.status != "closed"
        ),
        "planned_swaps": len(planned_swaps),
        "windows_covering": len(
            [
                w
                for w in diagram_feasibility.list_windows(
                    store, on_date=diagram_snapshot_day.isoformat()
                )
                if w.status not in ("completed", "cancelled")
            ]
        ),
        "partial": any(d.status == "draft" for d in live_day_diagrams)
        or any(s.status == "open" for s in open_shorts),
    }


def diagram_plan(store: Store, *, on_date: str, horizon_days: int = 7) -> values.Report:
    """What planning owes inside the horizon: drafts, windows, swaps."""
    plan_day, plan_horizon = values.plan_window(on_date, horizon_days)
    plan_until = plan_day + timedelta(days=plan_horizon)
    draft_entries: list[values.Report] = []
    for offset in range(plan_horizon + 1):
        horizon_day = (plan_day + timedelta(days=offset)).isoformat()
        draft_entries.extend(
            draft.to_dict()
            for draft in diagrams.list_diagrams(
                store, on_date=horizon_day, status="draft"
            )
        )
    window_entries = [
        window.to_dict()
        for window in diagram_feasibility.list_windows(store)
        if plan_day.isoformat() <= window.starts_on <= plan_until.isoformat()
        and window.status in ("planned", "booked")
    ]
    swap_entries = [
        swap.to_dict()
        for swap in diagram_swaps.list_swaps(store, status="planned")
        if plan_day.isoformat() <= swap.service_date <= plan_until.isoformat()
    ]
    short_entries = [
        short.to_dict()
        for short in diagram_swaps.list_short_formations(store)
        if short.status != "closed"
        and plan_day.isoformat() <= short.service_date <= plan_until.isoformat()
    ]
    return values.plan_fields(
        plan_day,
        plan_horizon,
        until=plan_until.isoformat(),
        draft_diagrams=draft_entries,
        maintenance_windows=window_entries,
        planned_swaps=swap_entries,
        open_short_formations=short_entries,
        partial=bool(draft_entries or window_entries or swap_entries or short_entries),
    )


@values.range_report
def diagram_report(store: Store, report_start: date, report_end: date) -> values.Report:
    """Planning activity over a range: diagrams, swaps, shortfalls."""
    range_diagrams: list[diagrams.UnitDiagram] = []
    cursor_day = report_start
    while cursor_day <= report_end:
        range_diagrams.extend(
            diagrams.list_diagrams(store, on_date=cursor_day.isoformat())
        )
        cursor_day += timedelta(days=1)
    range_swaps = [
        swap
        for swap in diagram_swaps.list_swaps(store)
        if report_start.isoformat() <= swap.service_date <= report_end.isoformat()
    ]
    range_shorts = [
        short
        for short in diagram_swaps.list_short_formations(store)
        if report_start.isoformat() <= short.service_date <= report_end.isoformat()
    ]
    live_range = [d for d in range_diagrams if d.status != "cancelled"]
    return {
        "diagrams": len(live_range),
        "published": sum(
            1 for d in live_range if d.status in ("published", "completed")
        ),
        "contingency": sum(1 for d in live_range if d.kind == "contingency"),
        "service_legs": sum(d.service_legs for d in live_range),
        "swaps_planned": len(range_swaps),
        "swaps_applied": sum(1 for s in range_swaps if s.status == "applied"),
        "short_formations": len(range_shorts),
        "shortfall_seats": sum(s.shortfall_seats for s in range_shorts),
        "notices_issued": sum(1 for s in range_shorts if s.notice_issued),
        "partial": any(s.status == "open" for s in range_shorts),
    }

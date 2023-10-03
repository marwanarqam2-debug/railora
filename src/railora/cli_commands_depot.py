"""Depot dispatch: roads, stabling and shunt handlers.

Split from :mod:`railora.cli_commands_operations` at the depot seam,
following the energy dispatch split, so the operations file keeps to
possessions, incidents, safety and complaints. Handlers remain one
expression each -- translation only.
"""

from __future__ import annotations

import argparse

from railora import depot_reports, depots, shunt_moves, stabling, stabling_departures, values
from railora.cli_handlers import Handler, dicts, listed
from railora.values import parse_clock


def _planned_out(args: argparse.Namespace) -> values.Report:
    return {
        "planned_out_on": args.planned_out_on,
        "planned_out_min": (
            parse_clock(args.planned_out_at, field="planned-out-at")
            if args.planned_out_at
            else None
        ),
    }


def _shunt_transition(target: str) -> Handler:
    return lambda a, s: shunt_moves.transition_move(s, a.actor, a.reference, target).to_dict()


DEPOT_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: depots.add_depot(
        s, a.actor, a.code, station_code=a.station, name=a.name
    ).to_dict(),
    "list": listed(lambda a, s: depots.list_depots(s, status=a.status, station_code=a.station)),
    "show": lambda a, s: {
        **depots.get_depot(s, a.code).to_dict(),
        "roads": dicts(depots.list_roads(s, a.code)),
    },
    "close": lambda a, s: depots.close_depot(s, a.actor, a.code).to_dict(),
    "road-add": lambda a, s: depots.add_road(
        s,
        a.actor,
        a.depot,
        a.code,
        kind=a.kind,
        length_m=a.length_m,
        road_electrified=a.electrified,
    ).to_dict(),
    "road-list": listed(lambda a, s: depots.list_roads(s, a.depot, status=a.status)),
    "road-close": lambda a, s: depots.set_road_status(
        s, a.actor, a.depot, a.code, "closed"
    ).to_dict(),
    "road-open": lambda a, s: depots.set_road_status(s, a.actor, a.depot, a.code, "open").to_dict(),
    "stable": lambda a, s: stabling.stable_unit(
        s,
        a.actor,
        a.depot,
        a.road,
        a.unit,
        starts_on=a.on_date,
        starts_min=parse_clock(a.at, field="at"),
        arrival_code=a.service,
        arrival_date=a.date,
        **_planned_out(a),  # type: ignore[arg-type]
    ).to_dict(),
    "stable-formation": listed(
        lambda a, s: stabling.stable_formation(
            s,
            a.actor,
            a.depot,
            a.road,
            a.service,
            a.date,
            starts_min=parse_clock(a.at, field="at"),
            formation_out_on=a.planned_out_on,
            formation_out_min=(
                parse_clock(a.planned_out_at, field="planned-out-at") if a.planned_out_at else None
            ),
        )
    ),
    "depart": lambda a, s: stabling_departures.depart_unit(
        s,
        a.actor,
        a.reference,
        departed_on=a.on_date,
        departed_min=parse_clock(a.at, field="at"),
        departure_code=a.service,
        departure_date=a.date,
    ).to_dict(),
    "depart-formation": listed(
        lambda a, s: stabling_departures.depart_formation(
            s,
            a.actor,
            a.depot,
            a.service,
            a.date,
            departed_min=parse_clock(a.at, field="at"),
        )
    ),
    "stabling-list": listed(
        lambda a, s: stabling.list_stabling(
            s, depot=a.depot, road=a.road, unit=a.unit, stabling_status=a.status
        )
    ),
    "shunt-plan": lambda a, s: shunt_moves.plan_move(
        s,
        a.actor,
        a.depot,
        a.unit,
        from_road=a.from_road,
        to_road=a.to_road,
        move_date=a.on_date,
        starts_min=parse_clock(a.start, field="start"),
        ends_min=parse_clock(a.end, field="end"),
        driver_code=a.driver,
        shunter_code=a.shunter,
        reason=a.reason or "",
    ).to_dict(),
    "shunt-list": listed(
        lambda a, s: shunt_moves.list_moves(
            s, depot=a.depot, move_status=a.status, move_on=a.on_date, unit=a.unit
        )
    ),
    "shunt-authorise": _shunt_transition("authorised"),
    "shunt-complete": _shunt_transition("completed"),
    "shunt-cancel": _shunt_transition("cancelled"),
    "report": lambda a, s: depot_reports.stabling_report(s, depot=a.depot, on=a.on_date),
}

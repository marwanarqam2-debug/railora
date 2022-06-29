"""Thin command-line layer: parse, call the domain, format the answer.

Handlers never compute domain derivations; they translate arguments, call one
domain function, and render its result as text or JSON. Every handler obeys
the exit-code contract in :mod:`railora.errors`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from railora import (
    actors,
    compensation,
    crew,
    crew_reports,
    defects,
    freight,
    incidents,
    interchange,
    maintenance,
    network,
    observability,
    passes,
    possessions,
    reports,
    scheduling,
    stock,
    tickets,
    timetable,
)
from railora.cli_parser import build_parser
from railora.errors import RailoraError
from railora.store import Store
from railora.values import parse_clock, parse_money_cents

Handler = Callable[[argparse.Namespace, Store], object]


def _dicts(items: list) -> list[dict[str, object]]:  # type: ignore[type-arg]
    return [item.to_dict() for item in items]


def _service_stop(args: argparse.Namespace, store: Store) -> object:
    offset = args.day_offset * 24 * 60
    return timetable.add_stop(
        store,
        args.actor,
        args.code,
        args.date,
        args.station,
        arrival_min=parse_clock(args.arr, field="arrival") + offset if args.arr else None,
        departure_min=parse_clock(args.dep, field="departure") + offset if args.dep else None,
        platform=args.platform,
    ).to_dict()


def _service_transition(target: str) -> Handler:
    return lambda a, s: scheduling.transition_service(s, a.actor, a.code, a.date, target).to_dict()


def _possession_transition(target: str) -> Handler:
    return lambda a, s: possessions.transition_possession(s, a.actor, a.id, target).to_dict()


def _maintenance_transition(fn: Callable[..., object]) -> Handler:
    return lambda a, s: fn(s, a.actor, a.id, on_date=a.on_date).to_dict()  # type: ignore[attr-defined]


# Dispatch table: each leaf command maps to one domain call. Handlers are
# deliberately one expression -- translation only, no derivation -- so the
# table is the whole CLI surface and can be audited against the reference.
_COMMANDS: dict[str, dict[str, Handler]] = {
    "station": {
        "add": lambda a, s: network.add_station(
            s,
            a.actor,
            a.code,
            a.name,
            platforms=a.platforms,
            zone=a.zone,
            step_free=a.step_free,
            opened_on=a.opened_on,
        ).to_dict(),
        "list": lambda a, s: _dicts(network.list_stations(s, zone=a.zone)),
        "show": lambda a, s: network.get_station(s, a.code).to_dict(),
    },
    "section": {
        "add": lambda a, s: network.add_section(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            length_m=a.length_m,
            tracks=a.tracks,
            max_speed_kmh=a.max_speed_kmh,
            electrified=a.electrified,
        ).to_dict(),
        "list": lambda a, s: _dicts(network.list_sections(s, station=a.station)),
    },
    "service": {
        "create": lambda a, s: timetable.create_service(
            s, a.actor, a.code, a.date, kind=a.kind
        ).to_dict(),
        "stop": _service_stop,
        "list": lambda a, s: [
            svc.to_dict(with_stops=False)
            for svc in timetable.list_services(s, service_date=a.date, status=a.status)
        ],
        "show": lambda a, s: timetable.get_service(s, a.code, a.date).to_dict(),
        "publish": _service_transition("published"),
        "complete": _service_transition("completed"),
        "cancel": _service_transition("cancelled"),
        "conflicts": lambda a, s: scheduling.find_conflicts(
            s, timetable.get_service(s, a.code, a.date)
        ),
        "validate": lambda a, s: scheduling.validate_service(
            s, timetable.get_service(s, a.code, a.date)
        ),
        "copy": lambda a, s: timetable.copy_service(
            s, a.actor, a.code, a.date, a.new_code, a.new_date
        ).to_dict(),
        "repeat": lambda a, s: timetable.repeat_service(
            s,
            a.actor,
            a.code,
            a.date,
            start_date=a.start_date,
            end_date=a.end_date,
            weekdays=tuple(int(day) for day in a.weekdays.split(",") if day.strip()),
        ),
    },
    "stock": {
        "add": lambda a, s: stock.add_unit(
            s,
            a.actor,
            a.code,
            kind=a.kind,
            power=a.power,
            home_station=a.home,
            seats=a.seats,
            capacity_kg=a.capacity_kg,
            max_speed_kmh=a.max_speed_kmh,
        ).to_dict(),
        "list": lambda a, s: _dicts(stock.list_units(s, status=a.status)),
        "status": lambda a, s: stock.set_unit_status(s, a.actor, a.code, a.status).to_dict(),
        "assign": lambda a, s: _dicts(stock.assign_unit(s, a.actor, a.service, a.date, a.unit)),
        "maintenance-schedule": lambda a, s: maintenance.schedule_maintenance(
            s,
            a.actor,
            a.unit,
            kind=a.kind,
            description=a.description,
            due_date=a.due,
            estimated_cents=parse_money_cents(a.estimate, field="estimate"),
        ).to_dict(),
        "maintenance-list": lambda a, s: _dicts(
            maintenance.list_maintenance(s, unit_code=a.unit, status=a.status)
        ),
        "maintenance-start": _maintenance_transition(maintenance.start_maintenance),
        "maintenance-complete": lambda a, s: maintenance.complete_maintenance(
            s,
            a.actor,
            a.id,
            on_date=a.on_date,
            actual_cents=(
                parse_money_cents(a.actual, field="actual") if a.actual is not None else None
            ),
            parts_cents=parse_money_cents(a.parts, field="parts"),
        ).to_dict(),
        "maintenance-cancel": lambda a, s: maintenance.cancel_maintenance(
            s, a.actor, a.id
        ).to_dict(),
        "maintenance-overdue": lambda a, s: maintenance.overdue_maintenance(s, a.on_date),
        "maintenance-report": lambda a, s: maintenance.maintenance_report(
            s, a.from_date, a.to_date
        ),
        "show": lambda a, s: stock.get_unit(s, a.code).to_dict(),
        "maintenance-due": lambda a, s: maintenance.maintenance_due(
            s, a.from_date, within_days=a.within_days
        ),
        "maintenance-costs": lambda a, s: maintenance.maintenance_costs(s, a.from_date, a.to_date),
        "history": lambda a, s: stock.unit_history(s, a.code, limit=a.limit),
        "unassign": lambda a, s: _dicts(stock.unassign_unit(s, a.actor, a.service, a.date, a.unit)),
        "defect-report": lambda a, s: defects.report_defect(
            s, a.actor, a.unit, severity=a.severity, description=a.description
        ).to_dict(),
        "defect-list": lambda a, s: _dicts(
            defects.list_defects(s, unit_code=a.unit, status=a.status, severity=a.severity)
        ),
        "defect-resolve": lambda a, s: defects.resolve_defect(
            s, a.actor, a.id, resolution=a.resolution
        ).to_dict(),
        "defect-summary": lambda a, s: defects.defect_report(s, a.from_date, a.to_date),
        "defect-stale": lambda a, s: defects.stale_defects(
            s, a.on_date, min_age_days=a.min_age_days
        ),
    },
    "crew": {
        "add": lambda a, s: crew.add_member(
            s, a.actor, a.code, a.name, role=a.role, home_station=a.home
        ).to_dict(),
        "list": lambda a, s: _dicts(crew.list_members(s, role=a.role)),
        "qualify": lambda a, s: crew.qualify(s, a.actor, a.code, a.station).to_dict(),
        "assign": lambda a, s: _dicts(crew.assign_crew(s, a.actor, a.service, a.date, a.crew)),
        "readiness": lambda a, s: crew_reports.readiness(
            s, timetable.get_service(s, a.service, a.date)
        ),
        "unassign": lambda a, s: _dicts(crew.unassign_crew(s, a.actor, a.service, a.date, a.crew)),
        "replace": lambda a, s: _dicts(
            crew.replace_crew(s, a.actor, a.service, a.date, a.old_crew, a.new_crew)
        ),
        "duties": lambda a, s: crew_reports.duty_report(s, a.code, a.from_date, a.to_date),
        "unavailable-add": lambda a, s: crew.add_unavailability(
            s,
            a.actor,
            a.code,
            kind=a.kind,
            from_date=a.from_date,
            to_date=a.to_date,
            reason=a.reason,
        ).to_dict(),
        "unavailable-list": lambda a, s: _dicts(
            crew.list_unavailability(s, crew_code=a.crew, status=a.status)
        ),
        "unavailable-cancel": lambda a, s: crew.cancel_unavailability(s, a.actor, a.id).to_dict(),
    },
    "fare": {
        "add": lambda a, s: tickets.add_fare(
            s,
            a.actor,
            a.code,
            a.name,
            base_cents=parse_money_cents(a.base, field="base"),
            per_zone_cents=parse_money_cents(a.per_zone, field="per-zone"),
            first_class_percent=a.first_percent,
            refundable=not a.non_refundable,
        ).to_dict(),
        "list": lambda _a, s: _dicts(tickets.list_fares(s)),
        "quote": lambda a, s: tickets.quote(s, a.fare, a.origin, a.destination, a.travel_class),
    },
    "ticket": {
        "sell": lambda a, s: tickets.sell_ticket(
            s,
            a.actor,
            a.service,
            a.date,
            a.fare,
            a.origin,
            a.destination,
            travel_class=a.travel_class,
        ).to_dict(),
        "refund": lambda a, s: tickets.refund_ticket(s, a.actor, a.reference).to_dict(),
        "list": lambda a, s: _dicts(
            tickets.list_tickets(s, timetable.get_service(s, a.service, a.date), status=a.status)
        ),
        "show": lambda a, s: tickets.get_ticket(s, a.reference).to_dict(),
        "check-in": lambda a, s: tickets.check_in_ticket(s, a.actor, a.reference).to_dict(),
        "change-class": lambda a, s: tickets.change_ticket_class(
            s, a.actor, a.reference, a.travel_class
        ).to_dict(),
    },
    "pass": {
        "sell": lambda a, s: passes.sell_pass(
            s,
            a.actor,
            a.fare,
            a.origin,
            a.destination,
            valid_from=a.valid_from,
            duration_days=a.days,
            travel_class=a.travel_class,
        ).to_dict(),
        "show": lambda a, s: passes.get_pass(s, a.reference).to_dict(),
        "list": lambda a, s: _dicts(passes.list_passes(s, status=a.status, valid_on=a.valid_on)),
        "validate": lambda a, s: passes.validate_pass(
            s, a.reference, on_date=a.on_date, origin=a.origin, destination=a.destination
        ),
        "refund": lambda a, s: passes.refund_pass(s, a.actor, a.reference).to_dict(),
    },
    "freight": {
        "book": lambda a, s: freight.book_consignment(
            s,
            a.actor,
            a.service,
            a.date,
            a.origin,
            a.destination,
            commodity=a.commodity,
            weight_kg=a.weight_kg,
            rate_cents_per_kg=parse_money_cents(a.rate_per_kg, field="rate-per-kg"),
        ).to_dict(),
        "list": lambda a, s: _dicts(
            freight.list_consignments(
                s, timetable.get_service(s, a.service, a.date), status=a.status
            )
        ),
        "show": lambda a, s: freight.get_consignment(s, a.reference).to_dict(),
        "events": lambda a, s: _dicts(freight.consignment_events(s, a.reference)),
        "amend": lambda a, s: freight.amend_weight(
            s, a.actor, a.reference, a.weight_kg, note=a.note or ""
        ).to_dict(),
        "split": lambda a, s: freight.split_consignment(
            s, a.actor, a.reference, a.weight_kg, note=a.note or ""
        ),
        "merge": lambda a, s: freight.merge_consignments(
            s, a.actor, a.reference, a.other_reference, note=a.note or ""
        ).to_dict(),
        "report": lambda a, s: freight.freight_report(s, a.from_date, a.to_date),
        **{
            name: (
                lambda target: (
                    lambda a, s: freight.transition_consignment(
                        s, a.actor, a.reference, target, note=a.note or ""
                    ).to_dict()
                )
            )(status)
            for name, status in (
                ("load", "loaded"),
                ("depart", "in_transit"),
                ("deliver", "delivered"),
                ("cancel", "cancelled"),
            )
        },
    },
    "possession": {
        "propose": lambda a, s: possessions.propose_possession(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            a.date,
            start_min=parse_clock(a.start, field="start"),
            end_min=parse_clock(a.end, field="end"),
            reason=a.reason,
        ).to_dict(),
        "approve": _possession_transition("approved"),
        "activate": _possession_transition("active"),
        "complete": _possession_transition("completed"),
        "cancel": _possession_transition("cancelled"),
        "show": lambda a, s: possessions.get_possession(s, a.id).to_dict(),
        "conflicts": lambda a, s: possessions.possession_conflicts(
            s, possessions.get_possession(s, a.id)
        ),
        "list": lambda a, s: _dicts(
            possessions.list_possessions(s, possession_date=a.date, status=a.status)
        ),
        "impact": lambda a, s: possessions.possession_impact(s, a.id),
        "propose-series": lambda a, s: possessions.propose_series(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            start_date=a.start_date,
            end_date=a.end_date,
            weekdays=tuple(int(day) for day in a.weekdays.split(",") if day.strip()),
            start_min=parse_clock(a.start, field="start"),
            end_min=parse_clock(a.end, field="end"),
            reason=a.reason,
        ),
    },
    "incident": {
        "report": lambda a, s: incidents.report_incident(
            s,
            a.actor,
            a.service,
            a.date,
            category=a.category,
            severity=a.severity,
            delay_min=a.delay_min,
            description=a.description,
            at_station=a.at_station,
        ).to_dict(),
        **{
            name: (
                lambda target: (
                    lambda a, s: incidents.transition_incident(s, a.actor, a.id, target).to_dict()
                )
            )(status)
            for name, status in (("investigate", "investigating"), ("resolve", "resolved"))
        },
        "show": lambda a, s: incidents.get_incident(s, a.id).to_dict(),
        "propagation": lambda a, s: incidents.delay_propagation(s, incidents.get_incident(s, a.id)),
        "action-add": lambda a, s: incidents.add_action(
            s, a.actor, a.id, title=a.title, owner=a.owner, due_date=a.due
        ).to_dict(),
        "actions": lambda a, s: _dicts(incidents.list_actions(s, a.id, status=a.status)),
        **{
            name: (
                lambda target: (
                    lambda a, s: incidents.transition_action(s, a.actor, a.id, target).to_dict()
                )
            )(status)
            for name, status in (("action-done", "done"), ("action-cancel", "cancelled"))
        },
        "overdue": lambda a, s: incidents.overdue_actions(s, a.on_date),
        "summary": lambda a, s: incidents.incident_summary(s, a.from_date, a.to_date),
        "claim-file": lambda a, s: compensation.file_claim(s, a.actor, a.id, a.reference).to_dict(),
        "claim-list": lambda a, s: _dicts(
            compensation.list_claims(s, incident_id=a.incident, status=a.status)
        ),
        **{
            name: (
                lambda target: (
                    lambda a, s: compensation.transition_claim(
                        s, a.actor, a.id, target, note=a.note or ""
                    ).to_dict()
                )
            )(status)
            for name, status in (
                ("claim-approve", "approved"),
                ("claim-reject", "rejected"),
                ("claim-pay", "paid"),
            )
        },
        "claim-report": lambda a, s: compensation.compensation_report(s, a.from_date, a.to_date),
        "list": lambda a, s: _dicts(
            incidents.list_incidents(s, status=a.status, service_code=a.service)
        ),
    },
    "report": {
        "daily": lambda a, s: reports.daily_summary(s, a.date),
        "board": lambda a, s: reports.departure_board(
            s,
            a.station,
            a.date,
            after_min=parse_clock(a.after, field="after") if a.after else 0,
            limit=a.limit,
        ),
        "revenue": lambda a, s: reports.revenue_by_fare(s, service_date=a.date),
        "overview": lambda _a, s: reports.network_overview(s),
        "metrics": lambda _a, s: observability.metrics_text(s),
        "load": lambda a, s: reports.service_load(s, timetable.get_service(s, a.service, a.date)),
        "punctuality": lambda a, s: reports.punctuality(s, a.from_date, a.to_date),
        "possessions": lambda a, s: reports.possession_calendar(s, a.from_date, a.to_date),
        "revenue-range": lambda a, s: reports.revenue_range(s, a.from_date, a.to_date),
    },
    "actor": {
        "register": lambda a, s: actors.register_actor(s, a.actor, a.name, role=a.role).to_dict(),
        "list": lambda _a, s: _dicts(actors.list_actors(s)),
        "strict": lambda a, s: actors.set_strict_actors(s, a.actor, enabled=a.state == "on"),
    },
    "audit": {
        "list": lambda a, s: s.audit_entries(entity=a.entity, limit=a.limit),
    },
}


def _dispatch(args: argparse.Namespace) -> Handler:
    if args.command == "health":
        return lambda a, s: observability.health(s, on_date=a.on_date)
    if args.command == "init":
        return lambda _a, s: {
            "database": str(s.path),
            "schema_version": s.schema_version,
            "status": "ready",
        }
    if args.command == "route":
        return lambda a, s: network.find_route(s, a.origin, a.destination).to_dict()
    if args.command == "export":
        return lambda a, s: interchange.write_export(s, a.path, csv_stations=a.csv)
    if args.command == "import":
        return lambda a, s: interchange.import_network(s, a.actor, interchange.read_import(a.path))
    if args.command == "backup":
        return lambda a, s: interchange.backup(s, a.path)
    if args.command == "restore":
        return lambda a, _s: interchange.restore(a.path, a.db, force=a.force)
    leaf = getattr(args, f"{args.command}_command")
    return _COMMANDS[args.command][leaf]


def render(result: object, *, as_json: bool, out: TextIO) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True), file=out)
        return
    if isinstance(result, list):
        if not result:
            print("(none)", file=out)
            return
        for item in result:
            print(_render_row(item), file=out)
        return
    print(_render_row(result), file=out)


def _render_row(item: object) -> str:
    if isinstance(item, dict):
        return "  ".join(f"{key}={value}" for key, value in item.items())
    return str(item)


def main(
    argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    """Entry point. Returns the exit status instead of raising SystemExit,
    except for argparse's own usage errors and --help/--version."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    args = build_parser().parse_args(argv)
    logger = observability.configure_logging(args.log_level)
    with observability.log_command(logger, args.command) as outcome:
        try:
            if args.command == "restore":
                # Restore replaces the database file itself, so it must not
                # open (and thereby create) the target first.
                result = _dispatch(args)(args, None)  # type: ignore[arg-type]
            else:
                with Store(args.db) as store:
                    result = _dispatch(args)(args, store)
        except RailoraError as exc:
            outcome["exit_status"] = exc.exit_status
            outcome["error_code"] = exc.code
            if args.json:
                print(json.dumps(exc.to_dict(), sort_keys=True), file=stderr)
            else:
                print(f"error[{exc.code}]: {exc.message}", file=stderr)
            return exc.exit_status
        render(result, as_json=args.json, out=stdout)
        exit_status = 1 if isinstance(result, dict) and result.get("partial") else 0
        outcome["exit_status"] = exit_status
        return exit_status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

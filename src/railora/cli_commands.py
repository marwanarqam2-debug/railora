"""The CLI dispatch table: each leaf command maps to one domain call.

Handlers are deliberately one expression -- translation only, no
derivation -- so this table is the whole command surface and can be
audited against the reference. Parsing lives in
:mod:`railora.cli_parser`; rendering and the entry point live in
:mod:`railora.cli`. Splitting the table out keeps both files under
the size where a reader can hold them whole.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from railora import (
    actors,
    component_reports,
    components,
    conflict_proposals,
    conflict_resolution,
    defects,
    maintenance,
    maintenance_reports,
    network,
    observability,
    patterns,
    reports,
    scheduling,
    stock,
    timetable,
    timetable_repeat,
)
from railora.cli_commands_capacity import CAPACITY_COMMANDS
from railora.cli_commands_capital import CAPITAL_COMMANDS
from railora.cli_commands_commercial import COMMERCIAL_COMMANDS
from railora.cli_commands_crew import CREW_COMMANDS
from railora.cli_commands_diagrams import DIAGRAM_COMMANDS
from railora.cli_commands_disruption import DISRUPTION_COMMANDS
from railora.cli_commands_operations import OPERATIONS_COMMANDS
from railora.cli_commands_passenger import PASSENGER_COMMANDS
from railora.cli_commands_performance import PERFORMANCE_COMMANDS
from railora.cli_commands_power import POWER_COMMANDS
from railora.cli_commands_revenue import REVENUE_COMMANDS
from railora.cli_commands_station import STATION_COMMANDS
from railora.cli_commands_structures import STRUCTURE_COMMANDS
from railora.cli_commands_wagon import WAGON_COMMANDS
from railora.cli_commands_welfare import WELFARE_COMMANDS
from railora.cli_handlers import Handler, dicts, parse_weekdays
from railora.store import Store
from railora.values import parse_clock, parse_money_cents


def _stop_times(args: argparse.Namespace) -> dict[str, int | None]:
    offset = args.day_offset * 24 * 60
    return {
        "arrival_min": parse_clock(args.arr, field="arrival") + offset
        if args.arr
        else None,
        "departure_min": parse_clock(args.dep, field="departure") + offset
        if args.dep
        else None,
    }


def _service_stop(args: argparse.Namespace, store: Store) -> object:
    return timetable.add_stop(
        store,
        args.actor,
        args.code,
        args.date,
        args.station,
        platform=args.platform,
        **_stop_times(args),
    ).to_dict()


def _pattern_stop(args: argparse.Namespace, store: Store) -> object:
    return patterns.add_pattern_stop(
        store,
        args.actor,
        args.code,
        args.station,
        platform=args.platform,
        **_stop_times(args),
    ).to_dict()


def _service_transition(target: str) -> Handler:
    return lambda a, s: scheduling.transition_service(
        s, a.actor, a.code, a.date, target
    ).to_dict()


def _pattern_transition(target: str) -> Handler:
    return lambda a, s: patterns.set_pattern_status(
        s, a.actor, a.code, target
    ).to_dict()


def _maintenance_transition(fn: Callable[..., object]) -> Handler:
    return lambda a, s: fn(s, a.actor, a.id, on_date=a.on_date).to_dict()  # type: ignore[attr-defined]


# Dispatch table: each leaf command maps to one domain call. Handlers are
# deliberately one expression -- translation only, no derivation -- so the
# table is the whole CLI surface and can be audited against the reference.
COMMANDS: dict[str, dict[str, Handler]] = {
    "station": STATION_COMMANDS,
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
        "list": lambda a, s: dicts(network.list_sections(s, station=a.station)),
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
        "copy": lambda a, s: timetable_repeat.copy_service(
            s, a.actor, a.code, a.date, a.new_code, a.new_date
        ).to_dict(),
        "repeat": lambda a, s: timetable_repeat.repeat_service(
            s,
            a.actor,
            a.code,
            a.date,
            start_date=a.start_date,
            end_date=a.end_date,
            weekdays=parse_weekdays(a.weekdays),
        ),
        "pattern-create": lambda a, s: patterns.create_pattern(
            s,
            a.actor,
            a.code,
            kind=a.kind,
            weekdays=parse_weekdays(a.weekdays) or [0, 1, 2, 3, 4],
            valid_from=a.valid_from,
            valid_to=a.valid_to,
        ).to_dict(),
        "pattern-stop": _pattern_stop,
        "pattern-show": lambda a, s: patterns.get_pattern(s, a.code).to_dict(),
        "pattern-list": lambda a, s: dicts(patterns.list_patterns(s, status=a.status)),
        "pattern-activate": _pattern_transition("active"),
        "pattern-deactivate": _pattern_transition("inactive"),
        "pattern-coverage": lambda a, s: patterns.pattern_coverage(s, a.code),
        "pattern-clone": lambda a, s: patterns.clone_pattern(
            s, a.actor, a.code, a.new_code, valid_from=a.valid_from, valid_to=a.valid_to
        ).to_dict(),
        "pattern-generate": lambda a, s: patterns.generate_services(
            s, a.actor, a.code, a.from_date, a.to_date
        ),
        "conflict-diagnose": lambda a, s: conflict_resolution.diagnose_service(
            s, a.code, a.date, include_drafts=a.include_drafts
        ),
        "conflict-proposals": lambda a, s: conflict_proposals.proposals(
            s, a.code, a.date, include_drafts=a.include_drafts
        ),
        "conflict-apply": lambda a, s: conflict_proposals.apply_proposal(
            s, a.actor, a.code, a.date, a.proposal, include_drafts=a.include_drafts
        ),
        "conflict-day": lambda a, s: conflict_resolution.diagnose_day(
            s, a.date, include_drafts=not a.published_only
        ),
        "conflict-recurring": lambda a, s: conflict_resolution.recurring_conflicts(
            s, a.code, a.from_date, a.to_date
        ),
        "publish-check": lambda a, s: conflict_resolution.publication_gate(
            s, a.code, a.date, strict=a.strict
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
            regenerative=a.regenerative,
            length_m=a.length_m,
            axle_load_tenths_t=a.axle_load_tenths_t,
            gauge_mm=a.gauge_mm,
            height_mm=a.height_mm,
            collector_kind=a.collector,
            supply_voltage_v=a.supply_voltage_v,
            max_current_a=a.max_current_a,
            rated_power_kw=a.rated_power_kw,
        ).to_dict(),
        "list": lambda a, s: dicts(stock.list_units(s, status=a.status)),
        "status": lambda a, s: stock.set_unit_status(
            s, a.actor, a.code, a.status
        ).to_dict(),
        "assign": lambda a, s: dicts(
            stock.assign_unit(s, a.actor, a.service, a.date, a.unit)
        ),
        "maintenance-schedule": lambda a, s: maintenance.schedule_maintenance(
            s,
            a.actor,
            a.unit,
            kind=a.kind,
            description=a.description,
            due_date=a.due,
            estimated_cents=parse_money_cents(a.estimate, field="estimate"),
        ).to_dict(),
        "maintenance-list": lambda a, s: dicts(
            maintenance.list_maintenance(s, unit_code=a.unit, status=a.status)
        ),
        "maintenance-start": _maintenance_transition(maintenance.start_maintenance),
        "maintenance-complete": lambda a, s: maintenance.complete_maintenance(
            s,
            a.actor,
            a.id,
            on_date=a.on_date,
            actual_cents=(
                parse_money_cents(a.actual, field="actual")
                if a.actual is not None
                else None
            ),
            parts_cents=parse_money_cents(a.parts, field="parts"),
        ).to_dict(),
        "maintenance-cancel": lambda a, s: maintenance.cancel_maintenance(
            s, a.actor, a.id
        ).to_dict(),
        "maintenance-overdue": lambda a, s: maintenance_reports.overdue_maintenance(
            s, a.on_date
        ),
        "maintenance-report": lambda a, s: maintenance_reports.maintenance_report(
            s, a.from_date, a.to_date
        ),
        "show": lambda a, s: stock.get_unit(s, a.code).to_dict(),
        "maintenance-due": lambda a, s: maintenance_reports.maintenance_due(
            s, a.from_date, within_days=a.within_days
        ),
        "maintenance-costs": lambda a, s: maintenance_reports.maintenance_costs(
            s, a.from_date, a.to_date
        ),
        "history": lambda a, s: stock.unit_history(s, a.code, limit=a.limit),
        "unassign": lambda a, s: dicts(
            stock.unassign_unit(s, a.actor, a.service, a.date, a.unit)
        ),
        "defect-report": lambda a, s: defects.report_defect(
            s, a.actor, a.unit, severity=a.severity, description=a.description
        ).to_dict(),
        "defect-list": lambda a, s: dicts(
            defects.list_defects(
                s, unit_code=a.unit, status=a.status, severity=a.severity
            )
        ),
        "defect-resolve": lambda a, s: defects.resolve_defect(
            s, a.actor, a.id, resolution=a.resolution
        ).to_dict(),
        "defect-summary": lambda a, s: defects.defect_report(s, a.from_date, a.to_date),
        "component-install": lambda a, s: components.install_component(
            s,
            a.actor,
            a.unit,
            a.kind,
            a.serial,
            installed_on=a.installed_on,
            life_km=a.life_km,
            life_days=a.life_days,
        ),
        "component-remove": lambda a, s: components.remove_component(
            s, a.actor, a.id, removed_on=a.removed_on
        ),
        "component-inspect": lambda a, s: components.inspect_component(
            s, a.actor, a.id, inspected_on=a.inspected_on, extend_days=a.extend_days
        ),
        "component-replace": lambda a, s: components.replace_component(
            s,
            a.actor,
            a.id,
            a.serial,
            on_date=a.on_date,
            life_km=a.life_km,
            life_days=a.life_days,
        ),
        "component-show": lambda a, s: components.component_view(
            s, components.get_component(s, a.id), on_date=a.on_date
        ),
        "component-list": lambda a, s: components.list_components(
            s, unit_code=a.unit, status=a.status, kind=a.kind, on_date=a.on_date
        ),
        "component-due": lambda a, s: component_reports.components_due(s, a.on_date),
        "component-report": lambda a, s: component_reports.component_report(
            s, a.on_date
        ),
        "component-horizon": lambda a, s: component_reports.expiry_horizon(
            s, a.on_date, within_days=a.within_days
        ),
        "component-summary": lambda a, s: component_reports.unit_component_summary(
            s, a.unit, on_date=a.on_date
        ),
        "defect-stale": lambda a, s: defects.stale_defects(
            s, a.on_date, min_age_days=a.min_age_days
        ),
    },
    "crew": CREW_COMMANDS,
    "disruption": DISRUPTION_COMMANDS,
    **COMMERCIAL_COMMANDS,
    **OPERATIONS_COMMANDS,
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
        "load": lambda a, s: reports.service_load(
            s, timetable.get_service(s, a.service, a.date)
        ),
        "punctuality": lambda a, s: reports.punctuality(s, a.from_date, a.to_date),
        "possessions": lambda a, s: reports.possession_calendar(
            s, a.from_date, a.to_date
        ),
        "revenue-range": lambda a, s: reports.revenue_range(s, a.from_date, a.to_date),
    },
    "actor": {
        "register": lambda a, s: actors.register_actor(
            s, a.actor, a.name, role=a.role
        ).to_dict(),
        "list": lambda _a, s: dicts(actors.list_actors(s)),
        "strict": lambda a, s: actors.set_strict_actors(
            s, a.actor, enabled=a.state == "on"
        ),
    },
    "audit": {
        "list": lambda a, s: s.audit_entries(entity=a.entity, limit=a.limit),
    },
    "structure": STRUCTURE_COMMANDS,
    "power": POWER_COMMANDS,
    "diagram": DIAGRAM_COMMANDS,
    "passenger": PASSENGER_COMMANDS,
    "performance": PERFORMANCE_COMMANDS,
    "welfare": WELFARE_COMMANDS,
    "wagon": WAGON_COMMANDS,
    "capital": CAPITAL_COMMANDS,
    "revenue": REVENUE_COMMANDS,
    "capacity": CAPACITY_COMMANDS,
}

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
    compensation,
    components,
    crew,
    crew_coverage,
    crew_reports,
    defects,
    facilities,
    incident_reviews,
    incidents,
    maintenance,
    network,
    observability,
    patterns,
    payroll,
    possession_costs,
    possessions,
    reports,
    scheduling,
    stock,
    timetable,
)
from railora.cli_commands_commercial import COMMERCIAL_COMMANDS
from railora.cli_handlers import Handler, dicts, listed, parse_weekdays
from railora.store import Store
from railora.values import parse_clock, parse_money_cents


def _stop_times(args: argparse.Namespace) -> dict[str, int | None]:
    offset = args.day_offset * 24 * 60
    return {
        "arrival_min": parse_clock(args.arr, field="arrival") + offset if args.arr else None,
        "departure_min": parse_clock(args.dep, field="departure") + offset if args.dep else None,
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
    return lambda a, s: scheduling.transition_service(s, a.actor, a.code, a.date, target).to_dict()


def _possession_window(args: argparse.Namespace) -> dict[str, int]:
    """Start/end clock options as minutes, shared by propose and series."""
    return {
        "start_min": parse_clock(args.start, field="start"),
        "end_min": parse_clock(args.end, field="end"),
    }


def _category_amount(args: argparse.Namespace) -> dict[str, object]:
    return {
        "category": args.category,
        "amount_cents": parse_money_cents(args.amount, field="amount"),
    }


def _possession_transition(target: str) -> Handler:
    return lambda a, s: possessions.transition_possession(s, a.actor, a.id, target).to_dict()


def _maintenance_transition(fn: Callable[..., object]) -> Handler:
    return lambda a, s: fn(s, a.actor, a.id, on_date=a.on_date).to_dict()  # type: ignore[attr-defined]


# Dispatch table: each leaf command maps to one domain call. Handlers are
# deliberately one expression -- translation only, no derivation -- so the
# table is the whole CLI surface and can be audited against the reference.
COMMANDS: dict[str, dict[str, Handler]] = {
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
        "list": lambda a, s: dicts(network.list_stations(s, zone=a.zone)),
        "show": lambda a, s: network.get_station(s, a.code).to_dict(),
        "facility-add": lambda a, s: facilities.add_facility(
            s,
            a.actor,
            a.station,
            a.code,
            kind=a.kind,
            name=a.name,
            capacity=a.capacity,
            step_free=a.step_free,
            opens_min=parse_clock(a.opens, field="opens") if a.opens else None,
            closes_min=parse_clock(a.closes, field="closes") if a.closes else None,
            inspection_interval_days=a.inspection_days,
            last_inspected_on=a.inspected_on,
        ).to_dict(),
        "facility-list": lambda a, s: dicts(
            facilities.list_facilities(s, station_code=a.station, status=a.status, kind=a.kind)
        ),
        "facility-show": lambda a, s: facilities.get_facility(s, a.station, a.code).to_dict(),
        "facility-close": lambda a, s: facilities.transition_facility(
            s, a.actor, a.station, a.code, a.status, reason=a.reason
        ).to_dict(),
        "facility-reopen": lambda a, s: facilities.transition_facility(
            s, a.actor, a.station, a.code, "open"
        ).to_dict(),
        "facility-inspect": lambda a, s: facilities.inspect_facility(
            s,
            a.actor,
            a.station,
            a.code,
            on_date=a.on_date,
            outcome=a.outcome,
            interval_days=a.interval_days,
        ).to_dict(),
        "facility-overdue": lambda a, s: facilities.overdue_inspections(s, a.on_date),
        "facility-access": lambda a, s: facilities.station_accessibility(s, a.station),
        "facility-report": lambda _a, s: facilities.facility_report(s),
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
        "pattern-activate": lambda a, s: patterns.set_pattern_status(
            s, a.actor, a.code, "active"
        ).to_dict(),
        "pattern-deactivate": lambda a, s: patterns.set_pattern_status(
            s, a.actor, a.code, "inactive"
        ).to_dict(),
        "pattern-coverage": lambda a, s: patterns.pattern_coverage(s, a.code),
        "pattern-clone": lambda a, s: patterns.clone_pattern(
            s, a.actor, a.code, a.new_code, valid_from=a.valid_from, valid_to=a.valid_to
        ).to_dict(),
        "pattern-generate": lambda a, s: patterns.generate_services(
            s, a.actor, a.code, a.from_date, a.to_date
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
        "list": lambda a, s: dicts(stock.list_units(s, status=a.status)),
        "status": lambda a, s: stock.set_unit_status(s, a.actor, a.code, a.status).to_dict(),
        "assign": lambda a, s: dicts(stock.assign_unit(s, a.actor, a.service, a.date, a.unit)),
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
        "unassign": lambda a, s: dicts(stock.unassign_unit(s, a.actor, a.service, a.date, a.unit)),
        "defect-report": lambda a, s: defects.report_defect(
            s, a.actor, a.unit, severity=a.severity, description=a.description
        ).to_dict(),
        "defect-list": lambda a, s: dicts(
            defects.list_defects(s, unit_code=a.unit, status=a.status, severity=a.severity)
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
        "component-due": lambda a, s: components.components_due(s, a.on_date),
        "component-report": lambda a, s: components.component_report(s, a.on_date),
        "component-horizon": lambda a, s: components.expiry_horizon(
            s, a.on_date, within_days=a.within_days
        ),
        "component-summary": lambda a, s: components.unit_component_summary(
            s, a.unit, on_date=a.on_date
        ),
        "defect-stale": lambda a, s: defects.stale_defects(
            s, a.on_date, min_age_days=a.min_age_days
        ),
    },
    "crew": {
        "add": lambda a, s: crew.add_member(
            s, a.actor, a.code, a.name, role=a.role, home_station=a.home
        ).to_dict(),
        "list": lambda a, s: dicts(crew.list_members(s, role=a.role)),
        "qualify": lambda a, s: crew.qualify(s, a.actor, a.code, a.station).to_dict(),
        "assign": lambda a, s: dicts(crew.assign_crew(s, a.actor, a.service, a.date, a.crew)),
        "readiness": lambda a, s: crew_reports.readiness(
            s, timetable.get_service(s, a.service, a.date)
        ),
        "unassign": lambda a, s: dicts(crew.unassign_crew(s, a.actor, a.service, a.date, a.crew)),
        "replace": lambda a, s: dicts(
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
        "unavailable-list": lambda a, s: dicts(
            crew.list_unavailability(s, crew_code=a.crew, status=a.status)
        ),
        "unavailable-cancel": lambda a, s: crew.cancel_unavailability(s, a.actor, a.id).to_dict(),
        "coverage-gaps": lambda a, s: crew_coverage.coverage_gaps(s, a.from_date, a.to_date),
        "coverage-candidates": lambda a, s: crew_coverage.candidates(s, a.service, a.date, a.role),
        "coverage-fill": lambda a, s: crew_coverage.fill_gap(
            s, a.actor, a.service, a.date, a.role, crew_code=a.crew
        ),
        "coverage-auto": lambda a, s: crew_coverage.auto_fill(s, a.actor, a.from_date, a.to_date),
        "pay-rate-add": lambda a, s: payroll.add_rate(
            s,
            a.actor,
            a.role,
            hourly_cents=parse_money_cents(a.hourly, field="hourly"),
            overtime_percent=a.overtime_percent,
            effective_from=a.effective_from,
        ).to_dict(),
        "pay-rate-list": lambda a, s: dicts(payroll.list_rates(s, role=a.role)),
        "payslip-generate": lambda a, s: payroll.generate_payslip(
            s, a.actor, a.code, a.from_date, a.to_date
        ).to_dict(),
        "payslip-show": lambda a, s: payroll.payslip_detail(s, a.id),
        "payslip-list": lambda a, s: dicts(
            payroll.list_payslips(s, crew_code=a.crew, status=a.status)
        ),
        "payslip-approve": lambda a, s: payroll.approve_payslip(s, a.actor, a.id).to_dict(),
        "payslip-pay": lambda a, s: payroll.pay_payslip(s, a.actor, a.id).to_dict(),
        "payslip-void": lambda a, s: payroll.void_payslip(s, a.actor, a.id).to_dict(),
        "payroll-report": lambda a, s: payroll.payroll_report(s, a.from_date, a.to_date),
    },
    **COMMERCIAL_COMMANDS,
    "possession": {
        "propose": lambda a, s: possessions.propose_possession(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            a.date,
            **_possession_window(a),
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
        "list": listed(
            lambda a, s: possessions.list_possessions(s, possession_date=a.date, status=a.status)
        ),
        "impact": lambda a, s: possessions.possession_impact(s, a.id),
        "cost-estimate": lambda a, s: possession_costs.add_estimate(
            s,
            a.actor,
            a.id,
            **_category_amount(a),  # type: ignore[arg-type]
        ).to_dict(),
        "cost-approve": lambda a, s: possession_costs.approve_estimate(s, a.actor, a.id).to_dict(),
        "cost-record": lambda a, s: possession_costs.record_cost(
            s,
            a.actor,
            a.id,
            **_category_amount(a),  # type: ignore[arg-type]
            description=a.description,
            on_date=a.on_date,
        ).to_dict(),
        "cost-list": lambda a, s: {
            "estimates": dicts(possession_costs.list_estimates(s, a.id)),
            "entries": dicts(possession_costs.list_entries(s, a.id)),
        },
        "cost-summary": lambda a, s: possession_costs.cost_summary(s, a.id),
        "cost-report": lambda a, s: possession_costs.cost_report(s, a.from_date, a.to_date),
        "propose-series": lambda a, s: possessions.propose_series(
            s,
            a.actor,
            a.from_code,
            a.to_code,
            start_date=a.start_date,
            end_date=a.end_date,
            weekdays=parse_weekdays(a.weekdays),
            **_possession_window(a),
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
        "actions": lambda a, s: dicts(incidents.list_actions(s, a.id, status=a.status)),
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
        "review-open": lambda a, s: incident_reviews.open_review(s, a.actor, a.id).to_dict(),
        "review-findings": lambda a, s: incident_reviews.record_findings(
            s,
            a.actor,
            a.id,
            root_cause_category=a.root_cause_category,
            root_cause=a.root_cause,
            contributing_factors=a.contributing_factors,
            lessons=a.lessons,
        ).to_dict(),
        "review-submit": lambda a, s: incident_reviews.submit_review(s, a.actor, a.id).to_dict(),
        "review-show": lambda a, s: incident_reviews.get_review(s, a.id).to_dict(),
        "review-decide": lambda a, s: incident_reviews.decide_review(
            s, a.actor, a.id, decision=a.decision, note=a.note or ""
        ).to_dict(),
        "review-list": lambda a, s: dicts(
            incident_reviews.list_reviews(
                s, status=a.status, root_cause_category=a.root_cause_category
            )
        ),
        "review-queue": lambda _a, s: incident_reviews.review_queue(s),
        "recurrence": lambda a, s: incident_reviews.recurrence_report(s, a.from_date, a.to_date),
        "claim-file": lambda a, s: compensation.file_claim(s, a.actor, a.id, a.reference).to_dict(),
        "claim-list": lambda a, s: dicts(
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
        "list": listed(
            lambda a, s: incidents.list_incidents(s, status=a.status, service_code=a.service)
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
        "list": lambda _a, s: dicts(actors.list_actors(s)),
        "strict": lambda a, s: actors.set_strict_actors(s, a.actor, enabled=a.state == "on"),
    },
    "audit": {
        "list": lambda a, s: s.audit_entries(entity=a.entity, limit=a.limit),
    },
}

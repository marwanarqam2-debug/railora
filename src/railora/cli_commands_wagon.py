"""Wagon command dispatch: fleet register to service levels."""

from __future__ import annotations

import argparse

import railora.dangerous_goods as dangerous
import railora.freight_sla as sla
import railora.terminal_ops as terminal
import railora.wagon_cycles as cycles
import railora.wagon_inspections as fitness
import railora.wagon_reference as reference
import railora.wagon_reports as analytics
import railora.wagons as wagons
from railora import cli_handlers as handlers
from railora.errors import ValidationError
from railora.store import Store
from railora.values import parse_clock, parse_money_cents


def _profile_draft(args: argparse.Namespace) -> wagons.ProfileDraft:
    return wagons.ProfileDraft(
        wagon_type=args.type,
        tare_kg=args.tare_kg or 0,
        volume_litres=args.volume_litres or 0,
        brake_system=args.brake or "air",
        coupler_kind=args.coupler or "screw",
        loading_gauge=args.loading_gauge or "standard",
        owner_code=args.owner,
        permitted_hazards=args.hazards or "none",
        inspection_interval_days=args.interval_days or wagons.DEFAULT_INSPECTION_INTERVAL_DAYS,
        built_year=args.built_year,
    )


def _register(args: argparse.Namespace, store: Store) -> object:
    return wagons.register_wagon(store, args.actor, args.unit, _profile_draft(args)).to_dict()


def _update_profile(args: argparse.Namespace, store: Store) -> object:
    return wagons.update_profile(store, args.actor, args.unit, _profile_draft(args)).to_dict()


def _inspect(args: argparse.Namespace, store: Store) -> object:
    draft = fitness.InspectionDraft(
        kind=args.kind,
        inspected_on=args.on_date,
        inspector=args.inspector,
        result=args.result,
        next_due_on=args.due,
        brake_force_kn=args.brake_force_kn,
        note=args.note or "",
    )
    return fitness.record_inspection(store, args.actor, args.unit, draft).to_dict()


def _defect(args: argparse.Namespace, store: Store) -> object:
    draft = fitness.DefectDraft(
        category=args.category,
        severity=args.severity,
        description=args.description,
        reported_on=args.on_date,
        due_on=args.due,
        inspection_reference=args.inspection,
    )
    return fitness.report_defect(store, args.actor, args.unit, draft).to_dict()


def _detain(args: argparse.Namespace, store: Store) -> object:
    draft = fitness.DetentionDraft(
        reason=args.reason,
        authority=args.authority,
        detained_on=args.on_date,
        terminal_code=args.terminal,
        note=args.note or "",
    )
    return fitness.detain_wagon(store, args.actor, args.unit, draft).to_dict()


def _assign(args: argparse.Namespace, store: Store) -> object:
    draft = cycles.AssignmentDraft(
        unit_code=args.unit,
        origin_terminal=args.origin,
        destination_terminal=args.destination,
        load_state=args.load_state,
        planned_depart_on=args.depart,
        planned_arrive_on=args.arrive,
        commodity=args.commodity or "",
        hazard_class=args.hazard or "none",
        weight_kg=args.weight_kg or 0,
        customer_code=args.customer,
        flow_reference=args.flow,
    )
    return cycles.plan_assignment(store, args.actor, draft).to_dict()


def _slot(args: argparse.Namespace, store: Store) -> object:
    return terminal.create_slot(
        store,
        args.actor,
        args.terminal,
        slot_date=args.on_date,
        starts_min=parse_clock(args.start, field="start"),
        ends_min=parse_clock(args.end, field="end"),
        kind=args.kind,
        capacity_wagons=args.capacity,
    ).to_dict()


def _shunt(args: argparse.Namespace, store: Store) -> object:
    draft = terminal.JobDraft(
        unit_code=args.unit,
        direction=args.direction,
        planned_on=args.on_date,
        starts_min=parse_clock(args.start, field="start"),
        ends_min=parse_clock(args.end, field="end"),
        driver_code=args.driver,
        shunter_code=args.shunter,
        reason=args.note or "",
    )
    return terminal.plan_job(store, args.actor, args.reference, draft).to_dict()


def _demurrage_terms(args: argparse.Namespace) -> dict[str, int]:
    return {
        "free_days": terminal.DEFAULT_FREE_DAYS if args.free_days is None else args.free_days,
        "rate_cents_per_day": (
            parse_money_cents(args.rate, field="rate")
            if args.rate
            else terminal.DEFAULT_RATE_CENTS_PER_DAY
        ),
    }


def _demurrage_quote(args: argparse.Namespace, store: Store) -> object:
    assignment = cycles.get_assignment(store, args.reference)
    return terminal.demurrage_quote(assignment, as_of=args.on_date, **_demurrage_terms(args))


def _demurrage_assess(args: argparse.Namespace, store: Store) -> object:
    return terminal.assess_demurrage(
        store, args.actor, args.reference, assessed_on=args.on_date, **_demurrage_terms(args)
    ).to_dict()


def _target_tenths(text: str) -> int:
    hundredths = parse_money_cents(text, field="target")
    if hundredths % 10:
        raise ValidationError(f"target is stated in tenths, got {text!r}", code="sla_target")
    return hundredths // 10


def _sla_create(args: argparse.Namespace, store: Store) -> object:
    draft = sla.SlaDraft(
        customer_code=args.customer,
        metric=args.metric,
        target_tenths=_target_tenths(args.target),
        starts_on=args.from_date,
        ends_on=args.to_date,
        origin_terminal=args.origin,
        destination_terminal=args.destination,
        penalty_cents_per_point=(
            parse_money_cents(args.penalty, field="penalty") if args.penalty else 0
        ),
        bonus_cents_per_point=parse_money_cents(args.bonus, field="bonus") if args.bonus else 0,
    )
    return sla.create_sla(store, args.actor, draft).to_dict()


def _consist(args: argparse.Namespace, store: Store) -> object:
    entries = [
        dangerous.ConsistEntry(part.strip()) for part in args.hazards.split(",") if part.strip()
    ]
    if not entries:
        raise ValidationError("a consist names at least one hazard class", code="dg_consist")
    return dangerous.judge_consist(store, entries)


def _transition(fn: object, target: str) -> handlers.Handler:
    return lambda args, store: fn(store, args.actor, args.reference, target).to_dict()  # type: ignore[operator]


def _note_transition(fn: object, target: str) -> handlers.Handler:
    return lambda args, store: fn(  # type: ignore[operator]
        store, args.actor, args.reference, target, note=args.note or ""
    ).to_dict()


WAGON_COMMANDS: dict[str, handlers.Handler] = {
    "register": _register,
    "profile-update": _update_profile,
    "profile": handlers.presented(wagons.get_profile, "unit"),
    "list": handlers.listed_kwargs(
        wagons.list_profiles,
        wagon_type="type",
        brake_system="brake",
        status=None,
        owner_code="owner",
    ),
    "summary": handlers.call(wagons.fleet_summary),
    "unprofiled": lambda _args, store: handlers.dicts(wagons.unprofiled_wagons(store)),
    "detail": handlers.call(analytics.wagon_detail, "unit", on_date=None),
    "compatibility": lambda args, store: wagons.compatibility(
        store,
        args.unit,
        hazard_class=args.hazard or "none",
        weight_kg=args.weight_kg or 0,
        brake_system=args.brake,
        coupler_kind=args.coupler,
        gauge_mm=args.gauge_mm,
        loading_gauge=args.loading_gauge,
    ),
    "inspect": _inspect,
    "inspections": handlers.listed_kwargs(
        fitness.list_inspections, unit_code="unit", kind=None, result=None
    ),
    "defect-report": _defect,
    "defects": handlers.listed_kwargs(
        fitness.list_defects, unit_code="unit", status=None, severity=None, category=None
    ),
    "defect-repair": lambda args, store: fitness.transition_defect(
        store, args.actor, args.reference, "repairing", evidence=args.evidence or ""
    ).to_dict(),
    "defect-rectify": lambda args, store: fitness.transition_defect(
        store, args.actor, args.reference, "rectified", evidence=args.evidence or ""
    ).to_dict(),
    "defect-defer": lambda args, store: fitness.transition_defect(
        store, args.actor, args.reference, "deferred", evidence=args.evidence or ""
    ).to_dict(),
    "detain": _detain,
    "detentions": handlers.listed_kwargs(
        fitness.list_detentions,
        unit_code="unit",
        status=None,
        reason=None,
        terminal_code="terminal",
    ),
    "detention-release": lambda args, store: fitness.release_detention(
        store, args.actor, args.reference, released_on=args.on_date
    ).to_dict(),
    "fitness": handlers.call(fitness.fitness_board, "on_date"),
    "assign": _assign,
    "assignments": handlers.listed_kwargs(
        cycles.list_assignments,
        unit_code="unit",
        status=None,
        load_state=None,
        customer_code="customer",
        origin_terminal="origin",
        destination_terminal="destination",
    ),
    "assignment-show": handlers.call(cycles.assignment_detail, "reference"),
    **handlers.transitions(
        lambda args, store, target: cycles.transition_assignment(
            store, args.actor, args.reference, target, on_date=args.on_date
        ).to_dict(),
        (
            ("assignment-load", "loaded"),
            ("assignment-depart", "in_transit"),
            ("assignment-arrive", "arrived"),
            ("assignment-unload", "unloading"),
            ("assignment-release", "released"),
            ("assignment-cancel", "cancelled"),
        ),
    ),
    "cycle": handlers.call(cycles.cycle_times, "unit", "from_date", "to_date"),
    "flow-balance": handlers.call(cycles.flow_balance, "from_date", "to_date"),
    "slot-create": _slot,
    "slots": handlers.listed_kwargs(
        terminal.list_slots,
        terminal_code="terminal",
        kind=None,
        status=None,
        slot_date="date",
    ),
    "slot-show": handlers.call(terminal.slot_detail, "reference"),
    "slot-close": _transition(terminal.set_slot_status, "closed"),
    "slot-reopen": _transition(terminal.set_slot_status, "open"),
    "slot-cancel": _transition(terminal.set_slot_status, "cancelled"),
    "slot-book": lambda args, store: terminal.book_slot(
        store, args.actor, args.reference, args.unit, assignment_reference=args.assignment
    ).to_dict(),
    "bookings": handlers.listed_kwargs(
        terminal.list_bookings, unit_code="unit", status=None, terminal_code="terminal"
    ),
    "booking-complete": _transition(terminal.transition_booking, "completed"),
    "booking-cancel": _transition(terminal.transition_booking, "cancelled"),
    "booking-no-show": _transition(terminal.transition_booking, "no_show"),
    "link-add": lambda args, store: terminal.add_link(
        store,
        args.actor,
        args.terminal,
        args.code,
        name=args.name,
        capacity_wagons=args.capacity,
        depot_code=args.depot,
        max_length_m=args.max_length_m or 0,
    ).to_dict(),
    "links": handlers.listed_kwargs(terminal.list_links, terminal_code="terminal", status=None),
    "link-close": _transition(terminal.set_link_status, "closed"),
    "link-reopen": _transition(terminal.set_link_status, "open"),
    "shunt-plan": _shunt,
    "shunt-jobs": handlers.listed_kwargs(
        terminal.list_jobs, status=None, terminal_code="terminal", unit_code="unit"
    ),
    "shunt-authorise": _transition(terminal.transition_job, "authorised"),
    "shunt-complete": _transition(terminal.transition_job, "completed"),
    "shunt-cancel": _transition(terminal.transition_job, "cancelled"),
    "terminal-board": handlers.call(terminal.terminal_board, "terminal", "on_date"),
    "demurrage-quote": _demurrage_quote,
    "demurrage-assess": _demurrage_assess,
    "demurrage": handlers.listed_kwargs(
        terminal.list_demurrage, status=None, terminal_code="terminal", customer_code="customer"
    ),
    "demurrage-waive": _note_transition(terminal.transition_demurrage, "waived"),
    "demurrage-dispute": _note_transition(terminal.transition_demurrage, "disputed"),
    "demurrage-settle": _note_transition(terminal.transition_demurrage, "settled"),
    "dg-rules": handlers.listed_kwargs(dangerous.list_rules, status=None, rule=None),
    "dg-rule-add": lambda args, store: dangerous.add_rule(
        store,
        args.actor,
        args.hazard_a,
        args.hazard_b,
        rule=args.rule or "forbidden",
        separation_wagons=args.separation or 0,
        note=args.note or "",
    ).to_dict(),
    "dg-rule-retire": handlers.presented(dangerous.retire_rule, "actor", "reference"),
    "dg-consist": _consist,
    "dg-check-load": handlers.call(dangerous.check_load, "reference"),
    "dg-board": handlers.call(dangerous.segregation_board),
    "sla-create": _sla_create,
    "sla-list": handlers.listed_kwargs(
        sla.list_slas, customer_code="customer", status=None, metric=None
    ),
    "sla-suspend": _transition(sla.set_sla_status, "suspended"),
    "sla-reactivate": _transition(sla.set_sla_status, "active"),
    "sla-end": _transition(sla.set_sla_status, "ended"),
    "sla-measure": lambda args, store: sla.measure(
        store, sla.get_sla(store, args.reference), args.from_date, args.to_date
    ),
    "sla-assess": handlers.presented(sla.assess_sla, "actor", "reference", "from_date", "to_date"),
    "sla-assessments": handlers.listed_kwargs(
        sla.list_assessments, status=None, customer_code="customer"
    ),
    "sla-acknowledge": _note_transition(sla.transition_assessment, "acknowledged"),
    "sla-dispute": _note_transition(sla.transition_assessment, "disputed"),
    "sla-settle": _note_transition(sla.transition_assessment, "settled"),
    "sla-board": handlers.call(sla.sla_board, "on_date"),
    "utilisation": handlers.call(analytics.utilisation, "from_date", "to_date"),
    "availability": handlers.call(analytics.availability, "on_date", wagon_type="type"),
    "digest": handlers.call(analytics.digest, "from_date", "to_date", on_date=None),
    "trend": handlers.call(analytics.trend, "from_date", "to_date"),
    "export": handlers.call(analytics.export_csv, "kind"),
    "snapshot": lambda _args, store: analytics.snapshot(store),
    **handlers.reference_commands(reference.serving),
}

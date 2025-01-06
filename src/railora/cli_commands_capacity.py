"""Capacity command dispatch: profiles to contract check."""

from __future__ import annotations

import argparse

import railora.capacity as capacity
import railora.capacity_allocation as allocation
import railora.capacity_contract as contract
import railora.capacity_enhancements as enhancements
import railora.capacity_paths as paths
import railora.capacity_reports as reports
import railora.capacity_robustness as robustness
from railora import cli_handlers as handlers
from railora.store import Store
from railora.values import parse_clock, parse_money_cents


def _clock(text: str | None, field: str) -> int | None:
    return parse_clock(text, field=field) if text else None


def _profile_create(args: argparse.Namespace, store: Store) -> object:
    draft = capacity.ProfileDraft(
        code=args.code,
        section_from=args.section_from,
        section_to=args.section_to,
        period_kind=args.period,
        valid_from=args.valid_from,
        valid_to=args.valid_to,
        window_start_min=parse_clock(args.window_start, field="window_start"),
        window_end_min=parse_clock(args.window_end, field="window_end"),
        headway_min=args.headway or capacity.DEFAULT_HEADWAY_MIN,
        buffer_min=capacity.DEFAULT_BUFFER_MIN if args.buffer is None else args.buffer,
        max_utilisation_bp=(
            capacity.DEFAULT_MAX_UTILISATION_BP
            if args.max_utilisation_bp is None
            else args.max_utilisation_bp
        ),
    )
    return capacity.create_profile(store, args.actor, draft).to_dict()


def _path_submit(args: argparse.Namespace, store: Store) -> object:
    draft = paths.RequestDraft(
        kind=args.kind,
        origin=args.origin,
        destination=args.destination,
        travel_date=args.date,
        earliest_min=parse_clock(args.earliest, field="earliest"),
        latest_min=parse_clock(args.latest, field="latest"),
        desired_min=parse_clock(args.desired, field="desired"),
        priority=args.priority or 5,
    )
    return paths.submit_request(store, args.actor, draft).to_dict()


def _allocation_create(args: argparse.Namespace, store: Store) -> object:
    draft = allocation.AllocationDraft(
        section_from=args.from_code,
        section_to=args.to_code,
        alloc_date=args.date,
        window_start_min=parse_clock(args.window_start, field="window_start"),
        window_end_min=parse_clock(args.window_end, field="window_end"),
        passenger_paths=args.passenger or 0,
        freight_paths=args.freight or 0,
        empty_paths=args.empty or 0,
        engineering_paths=args.engineering or 0,
        reserve_paths=args.reserve or 0,
    )
    return allocation.create_allocation(store, args.actor, draft).to_dict()


def _proposal_create(args: argparse.Namespace, store: Store) -> object:
    draft = enhancements.ProposalDraft(
        code=args.code,
        title=args.title,
        kind=args.kind,
        added_paths_per_hour=args.added_paths,
        cost_cents=parse_money_cents(args.cost, field="cost"),
        annual_benefit_cents=(
            parse_money_cents(args.benefit, field="benefit") if args.benefit else 0
        ),
        section_from=args.section_from,
        section_to=args.section_to,
        note=args.note or "",
    )
    return enhancements.create_proposal(store, args.actor, draft).to_dict()


def _access_plan(args: argparse.Namespace, store: Store) -> object:
    return enhancements.plan_access(
        store,
        args.actor,
        args.from_code,
        args.to_code,
        access_date=args.date,
        start_min=parse_clock(args.start, field="start"),
        end_min=parse_clock(args.end, field="end"),
        reason=args.reason,
        possession_id=args.possession,
    ).to_dict()


def _robustness(args: argparse.Namespace, store: Store) -> object:
    if args.delay is not None:
        return robustness.delay_scenario(store, args.code, args.date, delay_min=args.delay)
    return robustness.service_robustness(store, args.code, args.date)


CAPACITY_COMMANDS: dict[str, handlers.Handler] = {
    "profile-create": _profile_create,
    **handlers.code_transitions(
        capacity.set_profile_status,
        (("profile-activate", "active"), ("profile-retire", "retired")),
    ),
    "profiles": handlers.listed_kwargs(
        capacity.list_profiles,
        status=None,
        period_kind="period",
        section_from=None,
        section_to=None,
    ),
    "utilisation": lambda args, store: capacity.section_utilisation(
        store,
        args.from_code,
        args.to_code,
        on_date=args.date,
        period_kind=args.period,
        window_start_min=_clock(args.window_start, "window_start"),
        window_end_min=_clock(args.window_end, "window_end"),
    ),
    "headway": handlers.call(
        capacity.headway_analysis,
        "from_code",
        "to_code",
        on_date="date",
        period_kind="period",
    ),
    "path-submit": _path_submit,
    "path-assess": handlers.call(paths.assess_request, "reference"),
    "path-retime": lambda args, store: paths.retime_request(
        store,
        args.actor,
        args.reference,
        desired_min=parse_clock(args.desired, field="desired"),
    ).to_dict(),
    **handlers.reference_transitions(
        paths.decide_request,
        (("path-accept", "accepted"), ("path-withdraw", "withdrawn")),
    ),
    "path-reject": handlers.transition_handler(paths.decide_request, "rejected", note=True),
    "paths": handlers.listed_kwargs(
        paths.list_requests, status=None, kind=None, travel_date="date"
    ),
    "allocation-create": _allocation_create,
    **handlers.reference_transitions(
        allocation.set_allocation_status,
        (("allocation-approve", "approved"), ("allocation-supersede", "superseded")),
    ),
    "allocation": handlers.call(allocation.allocation_detail, "reference"),
    "allocations": handlers.listed_kwargs(
        allocation.list_allocations,
        status=None,
        alloc_date="date",
        section_from=None,
        section_to=None,
    ),
    "robustness": _robustness,
    "robustness-assess": lambda args, store: robustness.assess_service(
        store,
        args.actor,
        args.code,
        args.date,
        assessed_on=args.on_date,
        note=args.note or "",
    ).to_dict(),
    **handlers.reference_transitions(
        robustness.set_assessment_status,
        (("assessment-accept", "accepted"), ("assessment-void", "void")),
    ),
    "assessments": handlers.listed_kwargs(
        robustness.list_assessments, status=None, rating=None, service_code="service"
    ),
    "proposal-create": _proposal_create,
    **handlers.code_transitions(
        enhancements.set_proposal_status,
        (
            ("proposal-appraise", "appraised"),
            ("proposal-approve", "approved"),
            ("proposal-reject", "rejected"),
            ("proposal-defer", "deferred"),
        ),
    ),
    "proposals": handlers.listed_kwargs(
        enhancements.list_proposals,
        status=None,
        kind=None,
        section_from=None,
        section_to=None,
    ),
    "access-plan": _access_plan,
    **handlers.reference_transitions(
        enhancements.set_access_status,
        (
            ("access-approve", "approved"),
            ("access-complete", "completed"),
            ("access-cancel", "cancelled"),
        ),
    ),
    "access": handlers.listed_kwargs(
        enhancements.list_access,
        status=None,
        access_date="date",
        section_from=None,
        section_to=None,
    ),
    "bottlenecks": lambda args, store: reports.bottleneck_board(
        store, on_date=args.on_date, period_kind=args.period or "peak"
    ),
    "request-board": handlers.call(reports.request_board, on_date="on_date"),
    "robustness-board": handlers.call(robustness.robustness_board, on_date="on_date"),
    "allocation-board": handlers.call(allocation.allocation_board, on_date="on_date"),
    "access-board": handlers.call(enhancements.access_board, on_date="on_date"),
    "digest": handlers.call(reports.digest, on_date="on_date"),
    "proposal-board": lambda _args, store: enhancements.proposal_board(store),
    "export": handlers.call(reports.export_csv, "kind"),
    "snapshot": lambda _args, store: reports.snapshot(store),
    "contract": lambda _args, _store: contract.contract_schema(),
    "contract-check": lambda _args, store: reports.contract_check(store),
}

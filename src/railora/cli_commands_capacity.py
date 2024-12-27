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
    "profile-activate": lambda args, store: capacity.set_profile_status(
        store, args.actor, args.code, "active"
    ).to_dict(),
    "profile-retire": lambda args, store: capacity.set_profile_status(
        store, args.actor, args.code, "retired"
    ).to_dict(),
    "profiles": lambda args, store: handlers.dicts(
        capacity.list_profiles(
            store,
            status=args.status,
            period_kind=args.period,
            section_from=args.section_from,
            section_to=args.section_to,
        )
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
    "headway": lambda args, store: capacity.headway_analysis(
        store, args.from_code, args.to_code, on_date=args.date, period_kind=args.period
    ),
    "path-submit": _path_submit,
    "path-assess": lambda args, store: paths.assess_request(store, args.reference),
    "path-retime": lambda args, store: paths.retime_request(
        store,
        args.actor,
        args.reference,
        desired_min=parse_clock(args.desired, field="desired"),
    ).to_dict(),
    "path-accept": lambda args, store: paths.decide_request(
        store, args.actor, args.reference, "accepted"
    ).to_dict(),
    "path-reject": lambda args, store: paths.decide_request(
        store, args.actor, args.reference, "rejected", note=args.note
    ).to_dict(),
    "path-withdraw": lambda args, store: paths.decide_request(
        store, args.actor, args.reference, "withdrawn"
    ).to_dict(),
    "paths": lambda args, store: handlers.dicts(
        paths.list_requests(store, status=args.status, kind=args.kind, travel_date=args.date)
    ),
    "allocation-create": _allocation_create,
    "allocation-approve": lambda args, store: allocation.set_allocation_status(
        store, args.actor, args.reference, "approved"
    ).to_dict(),
    "allocation-supersede": lambda args, store: allocation.set_allocation_status(
        store, args.actor, args.reference, "superseded"
    ).to_dict(),
    "allocation": lambda args, store: allocation.allocation_detail(store, args.reference),
    "allocations": lambda args, store: handlers.dicts(
        allocation.list_allocations(
            store,
            status=args.status,
            alloc_date=args.date,
            section_from=args.section_from,
            section_to=args.section_to,
        )
    ),
    "robustness": _robustness,
    "robustness-assess": lambda args, store: robustness.assess_service(
        store, args.actor, args.code, args.date, assessed_on=args.on_date, note=args.note or ""
    ).to_dict(),
    "assessment-accept": lambda args, store: robustness.set_assessment_status(
        store, args.actor, args.reference, "accepted"
    ).to_dict(),
    "assessment-void": lambda args, store: robustness.set_assessment_status(
        store, args.actor, args.reference, "void"
    ).to_dict(),
    "assessments": lambda args, store: handlers.dicts(
        robustness.list_assessments(
            store, status=args.status, rating=args.rating, service_code=args.service
        )
    ),
    "proposal-create": _proposal_create,
    "proposal-appraise": lambda args, store: enhancements.set_proposal_status(
        store, args.actor, args.code, "appraised"
    ).to_dict(),
    "proposal-approve": lambda args, store: enhancements.set_proposal_status(
        store, args.actor, args.code, "approved"
    ).to_dict(),
    "proposal-reject": lambda args, store: enhancements.set_proposal_status(
        store, args.actor, args.code, "rejected"
    ).to_dict(),
    "proposal-defer": lambda args, store: enhancements.set_proposal_status(
        store, args.actor, args.code, "deferred"
    ).to_dict(),
    "proposals": lambda args, store: handlers.dicts(
        enhancements.list_proposals(
            store,
            status=args.status,
            kind=args.kind,
            section_from=args.section_from,
            section_to=args.section_to,
        )
    ),
    "access-plan": _access_plan,
    "access-approve": lambda args, store: enhancements.set_access_status(
        store, args.actor, args.reference, "approved"
    ).to_dict(),
    "access-complete": lambda args, store: enhancements.set_access_status(
        store, args.actor, args.reference, "completed"
    ).to_dict(),
    "access-cancel": lambda args, store: enhancements.set_access_status(
        store, args.actor, args.reference, "cancelled"
    ).to_dict(),
    "access": lambda args, store: handlers.dicts(
        enhancements.list_access(
            store,
            status=args.status,
            access_date=args.date,
            section_from=args.section_from,
            section_to=args.section_to,
        )
    ),
    "bottlenecks": lambda args, store: reports.bottleneck_board(
        store, on_date=args.on_date, period_kind=args.period or "peak"
    ),
    "request-board": lambda args, store: reports.request_board(store, on_date=args.on_date),
    "robustness-board": lambda args, store: robustness.robustness_board(
        store, on_date=args.on_date
    ),
    "allocation-board": lambda args, store: allocation.allocation_board(
        store, on_date=args.on_date
    ),
    "access-board": lambda args, store: enhancements.access_board(store, on_date=args.on_date),
    "digest": lambda args, store: reports.digest(store, on_date=args.on_date),
    "proposal-board": lambda _args, store: enhancements.proposal_board(store),
    "export": lambda args, store: reports.export_csv(store, args.kind),
    "snapshot": lambda _args, store: reports.snapshot(store),
    "contract": lambda _args, _store: contract.contract_schema(),
    "contract-check": lambda _args, store: reports.contract_check(store),
}

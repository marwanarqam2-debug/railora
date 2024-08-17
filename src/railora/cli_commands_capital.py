"""Capital command dispatch: programme to whole-life cost."""

from __future__ import annotations

import argparse

import railora.capital as capital
import railora.capital_analytics as analytics
import railora.capital_candidates as candidates
import railora.capital_contract as contract
import railora.capital_delivery as delivery
import railora.capital_funding as funding
import railora.capital_lifecycle as lifecycle
import railora.capital_portfolio as portfolio
import railora.capital_reference as reference
import railora.capital_reports as reports
import railora.capital_scoring as scoring
from railora import cli_handlers as handlers
from railora.errors import ValidationError
from railora.store import Store
from railora.values import parse_money_cents


def _money(text: str | None, field: str) -> int:
    return parse_money_cents(text, field=field) if text else 0


def _year(text: str) -> int:
    if not text.isdigit():
        raise ValidationError(f"year must be a whole year, got {text!r}", code="year")
    return int(text)


def _possession_id(text: str) -> int:
    if not text.isdigit():
        raise ValidationError(
            f"possession must be its numeric id, got {text!r}", code="possession_id"
        )
    return int(text)


def _programme_create(args: argparse.Namespace, store: Store) -> object:
    return capital.create_programme(
        store,
        args.actor,
        args.code,
        name=args.name,
        starts_year=args.from_year,
        ends_year=args.to_year,
        discount_rate_bp=(
            capital.DEFAULT_DISCOUNT_RATE_BP
            if args.discount_bp is None
            else args.discount_bp
        ),
    ).to_dict()


def _year_budget(args: argparse.Namespace, store: Store) -> object:
    return capital.set_year_budget(
        store,
        args.actor,
        args.code,
        args.year,
        budget_cents=parse_money_cents(args.budget, field="budget"),
        contingency_bp=(
            capital.DEFAULT_CONTINGENCY_BP
            if args.contingency_bp is None
            else args.contingency_bp
        ),
    ).to_dict()


def _year_status(target: str) -> handlers.Handler:
    return lambda args, store: capital.set_year_status(
        store, args.actor, args.code, _year(args.year), target
    ).to_dict()


def _pledge(args: argparse.Namespace, store: Store) -> object:
    draft = funding.TrancheDraft(
        programme_code=args.code,
        year=args.year,
        source=args.source,
        amount_cents=parse_money_cents(args.amount, field="amount"),
        expires_on=args.expires,
        note=args.note,
    )
    return funding.pledge_tranche(store, args.actor, draft).to_dict()


def _propose(args: argparse.Namespace, store: Store) -> object:
    draft = candidates.CandidateDraft(
        asset_code=args.asset,
        title=args.title,
        reason=args.reason,
        estimated_cost_cents=_money(args.estimate, "estimate"),
        annual_benefit_cents=_money(args.benefit, "benefit"),
        safety_points=args.safety_points or 0,
        reliability_points=args.reliability_points or 0,
        capacity_points=args.capacity_points or 0,
        target_year=args.target_year,
        programme_code=args.programme,
    )
    return candidates.propose_candidate(store, args.actor, draft).to_dict()


def _profile_set(args: argparse.Namespace, store: Store) -> object:
    draft = lifecycle.ProfileDraft(
        maintenance_cents_per_year=_money(args.maintenance, "maintenance"),
        inspection_cents_per_year=_money(args.inspection, "inspection"),
        failure_cents_per_year=_money(args.failure, "failure"),
        residual_value_cents=_money(args.residual, "residual"),
        disposal_cost_cents=_money(args.disposal, "disposal"),
    )
    return lifecycle.set_profile(store, args.actor, args.asset, draft).to_dict()


CAPITAL_COMMANDS: dict[str, handlers.Handler] = {
    "programme-create": _programme_create,
    "programme-approve": lambda args, store: capital.set_programme_status(
        store, args.actor, args.code, "active", on_date=args.on_date
    ).to_dict(),
    "programme-close": lambda args, store: capital.set_programme_status(
        store, args.actor, args.code, "closed", on_date=args.on_date
    ).to_dict(),
    "programmes": handlers.listed_status(capital.list_programmes),
    "programme": handlers.by_code(funding.programme_board),
    "year-budget": _year_budget,
    "reprofile": lambda args, store: capital.reprofile_budget(
        store,
        args.actor,
        args.code,
        from_year=args.from_year,
        to_year=args.to_year,
        amount_cents=parse_money_cents(args.amount, field="amount"),
        reason=args.note or "",
    ),
    "year-freeze": _year_status("frozen"),
    "year-reopen": _year_status("planned"),
    "year-close": _year_status("closed"),
    "years": handlers.listed_kwargs(
        capital.list_years, programme_code="programme", status=None, year=None
    ),
    "tranche-pledge": _pledge,
    "tranches": handlers.listed_kwargs(
        funding.list_tranches,
        programme_code="programme",
        status=None,
        source=None,
        year=None,
    ),
    **handlers.ref_transitions(
        funding.set_tranche_status,
        (
            ("tranche-confirm", "confirmed"),
            ("tranche-draw", "drawn"),
            ("tranche-expire", "expired"),
            ("tranche-cancel", "cancelled"),
        ),
    ),
    "candidate-propose": _propose,
    "candidates": handlers.listed_kwargs(
        candidates.list_candidates,
        asset_code="asset",
        programme_code="programme",
        status=None,
        reason=None,
        target_year=None,
    ),
    "candidate": handlers.call(scoring.candidate_detail, "reference", on_date=None),
    "candidate-score": lambda args, store: scoring.score_candidate(
        store,
        candidates.get_candidate(store, args.reference),
        handlers.dated(args),
    ),
    "candidate-assess": lambda args, store: scoring.assess_candidate(
        store, args.actor, args.reference, on_date=args.on_date, note=args.note
    ).to_dict(),
    "assessments": handlers.listed_kwargs(
        scoring.list_assessments, candidate_reference="candidate", verdict=None
    ),
    "candidate-approve": handlers.transition_handler(
        candidates.set_candidate_status, "approved", note=True
    ),
    "candidate-reject": handlers.transition_handler(
        candidates.set_candidate_status, "rejected", note=True
    ),
    "candidate-cancel": handlers.transition_handler(
        candidates.set_candidate_status, "cancelled", note=True
    ),
    "candidate-complete": lambda args, store: candidates.set_candidate_status(
        store, args.actor, args.reference, "completed", on_date=args.on_date
    ).to_dict(),
    "candidate-defer": lambda args, store: candidates.defer_candidate(
        store,
        args.actor,
        args.reference,
        candidates.DeferralDraft(
            to_year=args.to_year,
            on_date=args.on_date,
            reason=args.reason,
            risk_points=args.risk_points,
        ),
    ).to_dict(),
    "deferrals": handlers.listed_kwargs(
        candidates.list_deferrals, candidate_reference="candidate"
    ),
    "allocate": lambda args, store: delivery.allocate(
        store,
        args.actor,
        args.candidate,
        args.tranche,
        amount_cents=parse_money_cents(args.amount, field="amount"),
    ).to_dict(),
    "allocations": handlers.listed_kwargs(
        delivery.list_allocations,
        candidate_reference="candidate",
        tranche_reference="tranche",
        programme_code="programme",
        status=None,
        year=None,
    ),
    **handlers.ref_transitions(
        delivery.set_allocation_status,
        (("allocation-release", "released"), ("allocation-spent", "spent")),
    ),
    "link-possession": lambda args, store: delivery.link_possession(
        store,
        args.actor,
        args.candidate,
        _possession_id(args.possession),
        note=args.note,
    ).to_dict(),
    "links": handlers.listed_kwargs(
        delivery.list_links,
        candidate_reference="candidate",
        status=None,
        possession_id="possession",
    ),
    **handlers.ref_transitions(
        delivery.set_link_status,
        (
            ("link-confirm", "confirmed"),
            ("link-complete", "completed"),
            ("link-cancel", "cancelled"),
        ),
    ),
    "spend-record": lambda args, store: delivery.record_spend(
        store,
        args.actor,
        args.candidate,
        delivery.SpendDraft(
            spent_on=args.on_date,
            kind=args.kind,
            amount_cents=parse_money_cents(args.amount, field="amount"),
            invoice_ref=args.invoice or "",
        ),
    ).to_dict(),
    "spend": handlers.listed_kwargs(
        delivery.list_spend, candidate_reference="candidate", status=None, kind=None
    ),
    **handlers.ref_transitions(
        delivery.set_spend_status,
        (("spend-approve", "approved"), ("spend-reverse", "reversed")),
        note=True,
    ),
    "profile-set": _profile_set,
    "profiles": handlers.listed_kwargs(lifecycle.list_profiles, asset_code="asset"),
    "whole-life": lambda args, store: lifecycle.whole_life_cost(
        store,
        args.asset,
        years=args.years,
        discount_rate_bp=(
            capital.DEFAULT_DISCOUNT_RATE_BP
            if args.discount_bp is None
            else args.discount_bp
        ),
    ),
    "sensitivity": handlers.call(lifecycle.sensitivity, "asset"),
    "whole-life-board": lambda args, store: reports.whole_life_board(
        store,
        discount_rate_bp=(
            capital.DEFAULT_DISCOUNT_RATE_BP
            if args.discount_bp is None
            else args.discount_bp
        ),
    ),
    "age-profile": handlers.dated_board(reports.age_profile),
    "deferred-risk": handlers.dated_board(reports.deferred_risk),
    "funding-board": handlers.dated_board(reports.funding_board),
    "derived": lambda args, store: reports.derived_candidates(
        store, on_date=args.on_date, horizon_years=args.horizon_years or 5
    ),
    "ranking": lambda args, store: reports.ranking(
        store, programme_code=args.programme, on_date=args.on_date
    ),
    "readiness": handlers.dated_board(reports.readiness_board),
    "funding-plan": lambda args, store: reports.funding_plan(
        store, args.code, on_date=args.on_date
    ),
    "wave": lambda args, store: reports.renewal_wave(
        store, on_date=args.on_date, horizon_years=args.horizon_years or 10
    ),
    "bundles": handlers.dated_board(portfolio.bundle_board),
    "concentration": handlers.dated_board(portfolio.concentration_board),
    "access": handlers.dated_board(portfolio.access_board),
    "scenario": lambda args, store: portfolio.scenario_plan(
        store,
        args.code,
        on_date=args.on_date,
        scale_bp=10000 if args.scale_bp is None else args.scale_bp,
    ),
    "spend-report": handlers.call(reports.spend_report, "from_date", "to_date"),
    "forecast": lambda args, store: analytics.forecast(
        store, args.code, on_date=args.on_date
    ),
    "contract": lambda _args, _store: contract.contract_schema(),
    "contract-check": handlers.call(analytics.contract_check),
    **handlers.analytics_commands(analytics, reference.serving),
}

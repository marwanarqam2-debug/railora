"""Revenue command dispatch: catalogue to evasion board."""

from __future__ import annotations

import argparse

import railora.revenue as revenue
import railora.revenue_allocation as allocation
import railora.revenue_analytics as analytics
import railora.revenue_contract as contract
import railora.revenue_corporate as corporate
import railora.revenue_links as links
import railora.revenue_method as method
import railora.revenue_pricing as pricing
import railora.revenue_quotas as quotas
import railora.revenue_reference as reference
import railora.revenue_reports as reports
import railora.revenue_scenarios as scenarios
from railora import cli_handlers as handlers
from railora.store import Store
from railora.values import parse_money_cents


def _money(text: str | None, field: str) -> int:
    return parse_money_cents(text, field=field) if text else 0


def _journey(args: argparse.Namespace) -> links.Journey:
    return links.Journey(
        catalogue_code=args.code,
        origin=args.origin,
        destination=args.destination,
        travel_date=args.travel,
        purchase_date=args.purchase,
    )


def _catalogue_create(args: argparse.Namespace, store: Store) -> object:
    draft = revenue.CatalogueDraft(
        code=args.code,
        fare_code=args.fare,
        title=args.title,
        valid_from=args.valid_from,
        valid_to=args.valid_to,
        channel=args.channel or "all",
        travel_class=args.travel_class or "any",
        advance_min_days=args.advance_min or 0,
        advance_max_days=(
            revenue.MAX_ADVANCE_DAYS if args.advance_max is None else args.advance_max
        ),
        discount_bp=args.discount_bp or 0,
        refund_policy_code=args.policy,
    )
    return revenue.create_entry(store, args.actor, draft).to_dict()


def _quote(args: argparse.Namespace, store: Store) -> object:
    request = pricing.QuoteRequest(
        catalogue_code=args.code,
        origin=args.origin,
        destination=args.destination,
        travel_date=args.travel,
        purchase_date=args.purchase,
        travel_class=args.travel_class or "standard",
        channel=args.channel or "online",
        party_size=args.party or 1,
        loyalty_member=args.loyalty,
        service_code=args.service,
        load_bp=args.load_bp,
        departure_hour=args.departure_hour,
    )
    return pricing.managed_quote(store, request)


def _rule_create(args: argparse.Namespace, store: Store) -> object:
    draft = pricing.RuleDraft(
        catalogue_code=args.code,
        name=args.name,
        kind=args.kind,
        adjustment_bp=args.adjustment_bp,
        priority=args.priority,
        threshold_bp=args.threshold_bp or 0,
    )
    return pricing.create_rule(store, args.actor, draft).to_dict()


def _quota_create(args: argparse.Namespace, store: Store) -> object:
    draft = quotas.QuotaDraft(
        catalogue_code=args.code,
        service_code=args.service,
        service_date=args.date,
        quota_seats=args.seats,
        travel_class=args.travel_class or "standard",
    )
    return quotas.create_quota(store, args.actor, draft).to_dict()


def _account_create(args: argparse.Namespace, store: Store) -> object:
    draft = corporate.AccountDraft(
        code=args.code,
        name=args.name,
        credit_limit_cents=parse_money_cents(args.limit, field="limit"),
        discount_bp=args.discount_bp or 0,
        terms_days=30 if args.terms is None else args.terms,
        freight_customer_code=args.customer,
    )
    return corporate.create_account(store, args.actor, draft).to_dict()


def _agreement_create(args: argparse.Namespace, store: Store) -> object:
    draft = allocation.AgreementDraft(
        operator_code=args.operator,
        share_bp=args.share_bp,
        valid_from=args.valid_from,
        valid_to=args.valid_to,
        origin_code=args.origin,
        destination_code=args.destination,
    )
    return allocation.create_agreement(store, args.actor, draft).to_dict()


def _forecast_create(args: argparse.Namespace, store: Store) -> object:
    draft = allocation.ForecastDraft(
        period_from=args.from_date,
        period_to=args.to_date,
        basis=args.basis,
        expected_tickets=args.tickets,
        expected_cents=parse_money_cents(args.amount, field="amount"),
        confidence_bp=5000 if args.confidence_bp is None else args.confidence_bp,
        note=args.note or "",
    )
    return allocation.create_forecast(store, args.actor, draft).to_dict()


def _survey_record(args: argparse.Namespace, store: Store) -> object:
    draft = allocation.SurveyDraft(
        surveyed_on=args.on_date,
        checked_count=args.checked,
        invalid_count=args.invalid,
        average_fare_cents=parse_money_cents(args.average_fare, field="average_fare"),
        station_code=args.station,
        note=args.note or "",
    )
    return allocation.record_survey(store, args.actor, draft).to_dict()


def _code_status(fn: object, target: str) -> handlers.Handler:
    return lambda args, store: fn(store, args.actor, args.code, target).to_dict()  # type: ignore[operator]


REVENUE_COMMANDS: dict[str, handlers.Handler] = {
    "policy-create": lambda args, store: revenue.create_policy(
        store, args.actor, args.code, name=args.name
    ).to_dict(),
    "policy-activate": _code_status(revenue.set_policy_status, "active"),
    "policy-retire": _code_status(revenue.set_policy_status, "retired"),
    "policies": handlers.listed_status(revenue.list_policies),
    "tier-add": lambda args, store: revenue.add_tier(
        store,
        args.actor,
        args.code,
        min_hours=args.min_hours,
        refund_bp=args.refund_bp,
        exchange_fee_cents=_money(args.exchange_fee, "exchange_fee"),
    ).to_dict(),
    "tiers": handlers.listed_kwargs(revenue.list_tiers, policy_code="policy"),
    "refund-quote": lambda args, store: revenue.refund_quote(
        store,
        args.code,
        amount_cents=parse_money_cents(args.amount, field="amount"),
        hours_before=args.hours,
    ),
    "catalogue-create": _catalogue_create,
    "catalogue-activate": lambda args, store: revenue.set_entry_status(
        store, args.actor, args.code, "active", on_date=args.on_date
    ).to_dict(),
    "catalogue-retire": lambda args, store: revenue.set_entry_status(
        store, args.actor, args.code, "retired", on_date=args.on_date
    ).to_dict(),
    "catalogue": lambda args, store: handlers.dicts(
        revenue.list_entries(
            store,
            status=args.status,
            channel=args.channel,
            travel_class=args.travel_class,
            fare_code=args.fare,
        )
    ),
    "entry": handlers.by_code(revenue.entry_detail),
    "quote": _quote,
    "ladder": lambda args, store: pricing.price_ladder(
        store,
        args.code,
        origin=args.origin,
        destination=args.destination,
        travel_date=args.travel,
    ),
    "rule-create": _rule_create,
    **handlers.reference_transitions(
        pricing.set_rule_status,
        (("rule-activate", "active"), ("rule-retire", "retired")),
    ),
    "rules": handlers.listed_kwargs(
        pricing.list_rules, catalogue_code="catalogue", status=None, kind=None
    ),
    "quota-create": _quota_create,
    **handlers.reference_transitions(
        quotas.set_quota_status,
        (("quota-close", "closed"), ("quota-reopen", "open")),
    ),
    "quotas": lambda args, store: handlers.dicts(
        quotas.list_quotas(
            store,
            catalogue_code=args.catalogue,
            service_code=args.service,
            service_date=args.date,
            travel_class=args.travel_class,
            status=args.status,
        )
    ),
    "quota-check": lambda args, store: quotas.check_quota(
        store,
        quotas.QuotaSale(
            catalogue_code=args.code,
            service_code=args.service,
            service_date=args.date,
            travel_class=args.travel_class or "standard",
            seats=args.seats or 1,
        ),
    ),
    "account-create": _account_create,
    "account-activate": _code_status(corporate.set_account_status, "active"),
    "account-suspend": _code_status(corporate.set_account_status, "suspended"),
    "account-close": _code_status(corporate.set_account_status, "closed"),
    "accounts": handlers.listed_status(corporate.list_accounts),
    "statement": handlers.call(corporate.account_statement, "code", on_date=None),
    "charge-raise": lambda args, store: corporate.raise_charge(
        store,
        args.actor,
        args.code,
        amount_cents=(parse_money_cents(args.amount, field="amount") if args.amount else None),
        ticket_reference=args.ticket,
        charged_on=args.on_date,
        note=args.note or "",
    ).to_dict(),
    "charge-invoice": lambda args, store: corporate.set_charge_status(
        store, args.actor, args.reference, "invoiced", invoice_reference=args.invoice
    ).to_dict(),
    "charge-pay": handlers.transition_handler(corporate.set_charge_status, "paid", note=True),
    "charge-void": handlers.transition_handler(corporate.set_charge_status, "void", note=True),
    "charges": handlers.listed_kwargs(corporate.list_charges, account_code="account", status=None),
    "operator-create": lambda args, store: allocation.create_operator(
        store, args.actor, args.code, name=args.name
    ).to_dict(),
    "operator-activate": _code_status(allocation.set_operator_status, "active"),
    "operator-deactivate": _code_status(allocation.set_operator_status, "inactive"),
    "operators": handlers.listed_status(allocation.list_operators),
    "agreement-create": _agreement_create,
    **handlers.reference_transitions(
        allocation.set_agreement_status,
        (
            ("agreement-activate", "active"),
            ("agreement-expire", "expired"),
            ("agreement-cancel", "cancelled"),
        ),
    ),
    "agreements": handlers.listed_kwargs(
        allocation.list_agreements, operator_code="operator", status=None
    ),
    "run-build": lambda args, store: allocation.build_run(
        store, args.actor, args.from_date, args.to_date
    ).to_dict(),
    "run-approve": lambda args, store: allocation.set_run_status(
        store, args.actor, args.reference, "approved", on_date=args.on_date
    ).to_dict(),
    "run-settle": lambda args, store: allocation.set_run_status(
        store, args.actor, args.reference, "settled", on_date=args.on_date
    ).to_dict(),
    "run-void": lambda args, store: allocation.set_run_status(
        store, args.actor, args.reference, "void", on_date=args.on_date
    ).to_dict(),
    "runs": handlers.listed_status(allocation.list_runs),
    "run": handlers.by_reference(allocation.run_detail),
    "forecast-create": _forecast_create,
    **handlers.reference_transitions(
        allocation.set_forecast_status,
        (("forecast-publish", "published"), ("forecast-supersede", "superseded")),
    ),
    "forecasts": handlers.listed_kwargs(allocation.list_forecasts, status=None, basis=None),
    "forecast": handlers.by_reference(allocation.forecast_view),
    "survey-record": _survey_record,
    **handlers.reference_transitions(
        allocation.set_survey_status,
        (("survey-accept", "accepted"), ("survey-void", "void")),
    ),
    "surveys": handlers.listed_kwargs(allocation.list_surveys, status=None, station_code="station"),
    "catalogue-board": handlers.dated_board(reports.catalogue_board),
    "refund-exposure": handlers.dated_board(reports.refund_exposure),
    "quota-board": handlers.dated_board(reports.quota_board),
    "corporate-board": handlers.dated_board(reports.corporate_board),
    "allocation-board": handlers.dated_board(reports.allocation_board),
    "forecast-board": handlers.dated_board(reports.forecast_board),
    "yield": handlers.call(reports.yield_board, "from_date", "to_date"),
    "evasion": handlers.call(reports.evasion_board, "from_date", "to_date"),
    "mix": handlers.call(reports.revenue_mix, "from_date", "to_date"),
    "scenario-elasticity": lambda args, _store: scenarios.elasticity_scenario(
        price_cents=_money(args.price, "price"),
        tickets=args.tickets,
        price_change_bp=args.price_change_bp,
        elasticity_bp=args.elasticity_bp,
    ),
    "scenario-catalogue": lambda args, store: scenarios.catalogue_scenario(
        store,
        args.code,
        origin=args.origin,
        destination=args.destination,
        travel_date=args.travel,
        purchase_date=args.purchase,
        capacity=args.capacity,
    ),
    "scenario-refund": lambda args, store: scenarios.refund_scenario(
        store,
        args.code,
        amount_cents=_money(args.amount, "amount"),
        hours=[int(part) for part in args.hours.split(",") if part.strip()],
    ),
    "scenario-quota": lambda args, store: scenarios.quota_scenario(
        store,
        args.reference,
        demand_seats=args.demand,
        fare_cents=_money(args.fare, "fare"),
    ),
    "scenario-corporate": lambda args, store: scenarios.corporate_scenario(
        store, args.code, extra_cents=_money(args.extra, "extra")
    ),
    "scenario-allocation": lambda args, store: scenarios.allocation_scenario(
        store,
        total_cents=_money(args.total, "total"),
        shift_bp=args.shift_bp,
        on_date=args.on_date,
    ),
    "scenario-forecast": lambda args, store: scenarios.forecast_scenario(
        store, args.reference, growth_bp=args.growth_bp
    ),
    "scenario-evasion": lambda args, store: scenarios.evasion_scenario(
        store,
        args.reference,
        inspection_uplift_bp=args.uplift_bp,
        recovery_bp=args.recovery_bp,
    ),
    "rule-board": handlers.call(scenarios.rule_board),
    "channel-board": handlers.dated_board(scenarios.channel_board),
    "concentration-board": handlers.call(scenarios.concentration_board),
    "scenario-breakeven": lambda args, _store: scenarios.breakeven_elasticity(
        price_change_bp=args.price_change_bp
    ),
    "scenario-discount": lambda args, store: scenarios.discount_scenario(
        store,
        args.code,
        extra_discount_bp=args.extra_discount_bp,
        base_tickets=args.tickets,
        fare_cents=_money(args.fare, "fare"),
        elasticity_bp=args.elasticity_bp,
    ),
    "scenario-quota-sizing": lambda args, store: scenarios.quota_sizing(
        store,
        args.reference,
        forecast_demand=args.demand,
        target_utilisation_bp=args.target_utilisation_bp,
    ),
    "scenario-limit": lambda args, store: scenarios.corporate_limit_scenario(
        store, args.code, cover_days=args.cover_days
    ),
    "allocation-preview": lambda args, store: scenarios.allocation_preview(
        store, period_from=args.from_date, period_to=args.to_date
    ),
    "inspection-plan": lambda args, store: scenarios.inspection_plan(
        store,
        period_from=args.from_date,
        period_to=args.to_date,
        target_rate_bp=args.target_rate_bp,
    ),
    "member-quote": lambda args, store: links.member_quote(
        store, args.member, _journey(args), on_date=args.on_date
    ),
    "pass-compare": lambda args, store: links.pass_comparison(
        store,
        _journey(args),
        duration_days=args.duration_days,
        trips_per_week=args.trips_per_week,
    ),
    "quota-inventory": handlers.by_reference(links.quota_inventory),
    "group-quote": lambda args, store: links.group_quote(
        store, _journey(args), party_size=args.party, service_code=args.service
    ),
    "member-board": lambda args, store: links.member_board(store, on_date=args.on_date),
    "fare-calendar": lambda args, store: scenarios.fare_calendar(
        store,
        args.code,
        (args.origin, args.destination, args.travel),
        notice_days=[int(part) for part in args.notice.split(",") if part.strip()],
    ),
    "entry-compare": lambda args, store: scenarios.entry_comparison(
        store,
        (args.code, args.other),
        (args.origin, args.destination, args.travel, args.purchase),
    ),
    "policy-compare": lambda args, store: scenarios.policy_comparison(
        store,
        args.code,
        args.other,
        amount_cents=_money(args.amount, "amount"),
        hours=args.hours,
    ),
    "operator-history": handlers.by_code(scenarios.operator_history),
    "forecast-calibration": handlers.call(scenarios.forecast_calibration),
    "method": lambda _args, _store: method.method_table(),
    "method-entry": lambda args, _store: method.method_entry(args.name),
    "worked-examples": handlers.call(method.worked_examples),
    "audit-trail": lambda args, store: method.audit_trail(store, limit=args.limit or 20),
    "contract": lambda _args, _store: contract.contract_schema(),
    "contract-check": handlers.call(analytics.contract_check),
    **handlers.analytics_commands(analytics, reference.serving),
}

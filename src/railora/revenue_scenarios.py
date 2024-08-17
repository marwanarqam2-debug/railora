"""Revenue scenarios: what-if arithmetic over the live registers.

The boards state what the registers hold; scenarios state what a
decision would do before anyone takes it. Every scenario reads
the same catalogue, rules, quotas, accounts, agreements,
forecasts and surveys the acts write, applies one stated change,
and answers with the figures that change -- writing nothing, so
a scenario can be run in a meeting and discarded without an
audit trail pretending a decision happened.

Elasticity is stated, never assumed silently: the caller names
how demand answers price, in basis points of demand per basis
point of price, and the scenario shows the arithmetic. A price
rise that loses more demand than it gains in fare is named as
such, because yield management that only ever raises prices is
how a railway empties its own trains.
"""

from __future__ import annotations

import itertools
from datetime import date

from railora import revenue, values
from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_pricing as pricing
from railora import revenue_quotas as quotas
from railora.errors import ValidationError
from railora.records import money_fields
from railora.revenue_scenario_base import MAX_ELASTICITY_BP as MAX_ELASTICITY_BP
from railora.revenue_scenario_base import _bounded, _entry_quote
from railora.revenue_scenario_base import elasticity_scenario as elasticity_scenario
from railora.revenue_scenario_more import allocation_preview as allocation_preview
from railora.revenue_scenario_more import breakeven_elasticity as breakeven_elasticity
from railora.revenue_scenario_more import (
    corporate_limit_scenario as corporate_limit_scenario,
)
from railora.revenue_scenario_more import discount_scenario as discount_scenario
from railora.revenue_scenario_more import entry_comparison as entry_comparison
from railora.revenue_scenario_more import fare_calendar as fare_calendar
from railora.revenue_scenario_more import forecast_calibration as forecast_calibration
from railora.revenue_scenario_more import inspection_plan as inspection_plan
from railora.revenue_scenario_more import operator_history as operator_history
from railora.revenue_scenario_more import policy_comparison as policy_comparison
from railora.revenue_scenario_more import quota_sizing as quota_sizing
from railora.store import Store

SCENARIO_LOADS_BP = (2000, 4000, 6000, 8000, 9500)


def catalogue_scenario(
    store: Store,
    catalogue_code: str,
    *,
    origin: str,
    destination: str,
    travel_date: str,
    purchase_date: str,
    capacity: int,
) -> values.Report:
    """Expected revenue from one entry as the train fills.

    Method: each load point seats that share of capacity and
    prices those seats through the live managed quote, rules
    and bounds included. The peak is the load with highest
    expected revenue, which need not be the fullest train.

    The managed quote is taken at each scenario load, and the
    seats that load implies are priced at that quote, so the
    desk sees where a rule set stops earning: a fuller train at
    a surcharge can earn less than a quieter train the discount
    filled, and the peak load is named either way.
    """
    seats = _bounded(capacity, "capacity", 1, 100000)
    entry = revenue.get_entry(store, catalogue_code)
    rows: list[values.Report] = []
    for load_bp in SCENARIO_LOADS_BP:
        leg = (origin, destination, travel_date, purchase_date)
        quote = _entry_quote(store, entry, leg, load_bp=load_bp, departure_hour=8)
        sold = seats * load_bp // 10000
        price = int(str(quote["price_cents"]))
        rows.append(
            {
                "load_bp": load_bp,
                "seats_sold": sold,
                "price_cents": price,
                "expected_cents": sold * price,
                "rules_fired": quote["rules_fired"],
            }
        )
    peak = max(rows, key=lambda row: int(str(row["expected_cents"])))
    return {
        "catalogue": entry.code,
        "capacity": seats,
        "loads": rows,
        "peak_load_bp": peak["load_bp"],
        "peak_expected_cents": peak["expected_cents"],
        "partial": entry.status != "active",
    }


def refund_scenario(
    store: Store, policy_code: str, *, amount_cents: int, hours: list[int]
) -> values.Report:
    """A policy's retained curve at stated notice hours.

    Method: every hour is quoted through the policy itself in
    descending notice order, so the curve is the sold promise
    sampled, never a restatement that could drift from it.

    Each hour is quoted through the policy itself, so the curve
    is the promise passengers were sold, not a restatement of it.
    The steepest retained step between neighbouring hours is
    named: that cliff is where complaints and chargebacks live.
    """
    if not hours:
        raise ValidationError("state at least one notice hour", code="scenario_hours")
    curve: list[values.Report] = []
    for hour in sorted(hours, reverse=True):
        quote = revenue.refund_quote(
            store, policy_code, amount_cents=amount_cents, hours_before=hour
        )
        curve.append(
            {
                "hours_before": hour,
                "refund_share_bp": quote["refund_bp"],
                "refund_cents": quote["refund_cents"],
                "retained_cents": quote["retained_cents"],
                "fee_cents": quote["exchange_fee_cents"],
            }
        )
    steps = [
        abs(int(str(b["retained_cents"])) - int(str(a["retained_cents"])))
        for a, b in itertools.pairwise(curve)
    ]
    return {
        "policy": policy_code.strip().upper(),
        "curve": curve,
        "steepest_retained_step_cents": max(steps, default=0),
        "partial": False,
    }


def quota_scenario(
    store: Store, reference: str, *, demand_seats: int, fare_cents: int
) -> values.Report:
    """What a quota cap does to stated demand at a stated fare.

    Demand above the cap is spill: passengers the entry cannot
    sell to, who may buy dearer or not travel. The scenario
    prices the capped sales and names the spill beside them, so
    raising a cap is argued from both figures.
    """
    quota = quotas.get_quota(store, reference)
    demand = _bounded(demand_seats, "demand_seats", 0, 100000)
    fare = _bounded(fare_cents, "fare_cents", 0, 10**9)
    sellable = min(demand, quota.remaining) if quota.status == "open" else 0
    spill = demand - sellable
    return {
        "quota": quota.reference,
        "catalogue": quota.catalogue_code,
        "quota_status": quota.status,
        "remaining": quota.remaining,
        "demand_seats": demand,
        "sellable_seats": sellable,
        "spill_seats": spill,
        **money_fields(capped_revenue=sellable * fare, spill_at_fare=spill * fare),
        "partial": spill > 0 or quota.status != "open",
    }


def corporate_scenario(
    store: Store, account_code: str, *, extra_cents: int
) -> values.Report:
    """An account after one more stated charge, before raising it.

    Headroom is judged against the account limit, and the
    verdict names whether the charge would be allowed at all;
    suspended accounts refuse regardless of headroom.
    """
    account = corporate.get_account(store, account_code)
    extra = _bounded(extra_cents, "extra_cents", 0, 10**9)
    exposure_after = account.exposure_cents + extra
    headroom_after = account.credit_limit_cents - exposure_after
    return {
        "account": account.code,
        "account_status": account.status,
        **money_fields(
            exposure_now=account.exposure_cents,
            extra_charge=extra,
            exposure_after=exposure_after,
            headroom_after=headroom_after,
        ),
        "utilisation_after_bp": (
            exposure_after * 10000 // account.credit_limit_cents
            if account.credit_limit_cents
            else None
        ),
        "fits": headroom_after >= 0 and account.status == "active",
        "partial": headroom_after < 0 or account.status != "active",
    }


def allocation_scenario(
    store: Store, *, total_cents: int, shift_bp: int, on_date: str
) -> values.Report:
    """Network-wide shares with a stated shift to the largest holder.

    The shift moves basis points from every other operator in
    proportion to their share onto the largest, then splits the
    stated total both ways. Counterparties argue from the delta
    column, which sums to zero by construction.
    """
    total = _bounded(total_cents, "total_cents", 0, 10**12)
    shift = _bounded(shift_bp, "shift_bp", -5000, 5000)
    day = values.parse_date(on_date, field="on")
    live = [
        agreement
        for agreement in allocation.list_agreements(store, status="active")
        if agreement.network_wide
        and agreement.valid_from <= day.isoformat() <= agreement.valid_to
    ]
    shares = [(a.operator_code, a.share_bp) for a in live]
    covering = sum(share for _code, share in shares)
    if covering != 10000 or len(shares) < 2:
        return {
            "on": day.isoformat(),
            "covering_share_bp": covering,
            "operators": len(shares),
            "lines": [],
            "partial": True,
        }
    largest = max(shares, key=lambda pair: pair[1])[0]
    others_total = 10000 - dict(shares)[largest]
    shifted: list[tuple[str, int]] = []
    moved = 0
    for code, share in shares:
        if code == largest:
            continue
        take = shift * share // others_total if others_total else 0
        shifted.append((code, share - take))
        moved += take
    shifted.append((largest, dict(shares)[largest] + moved))
    before = {
        code: amount for code, _s, amount in allocation.split_cents(total, shares)
    }
    after = {
        code: amount for code, _s, amount in allocation.split_cents(total, shifted)
    }
    lines = [
        {
            "operator_code": code,
            "share_before_bp": dict(shares)[code],
            "share_after_bp": dict(shifted)[code],
            "amount_before_cents": before[code],
            "amount_after_cents": after[code],
            "delta_cents": after[code] - before[code],
        }
        for code, _share in shares
    ]
    return {
        "on": day.isoformat(),
        "shift_bp": shift,
        "largest_operator": largest,
        "lines": lines,
        "delta_total_cents": sum(int(str(line["delta_cents"])) for line in lines),
        "partial": False,
    }


def forecast_scenario(store: Store, reference: str, *, growth_bp: int) -> values.Report:
    """A forecast restated at stated growth, judged the same way.

    Growth scales expected tickets and money together; the
    scenario keeps the claimed confidence beside the restated
    expectation so optimism has to argue with its own claim.
    """
    forecast = allocation.get_forecast(store, reference)
    growth = _bounded(growth_bp, "growth_bp", -9000, 30000)
    tickets_after = revenue.adjusted_cents(forecast.expected_tickets, growth)
    cents_after = revenue.adjusted_cents(forecast.expected_cents, growth)
    return {
        "forecast": forecast.reference,
        "basis": forecast.basis,
        "growth_bp": growth,
        "expected_tickets_before": forecast.expected_tickets,
        "expected_tickets_after": tickets_after,
        **money_fields(
            expected_before=forecast.expected_cents, expected_after=cents_after
        ),
        "confidence_bp": forecast.confidence_bp,
        "partial": forecast.status != "published",
    }


def evasion_scenario(
    store: Store, reference: str, *, inspection_uplift_bp: int, recovery_bp: int
) -> values.Report:
    """What more inspection recovers from one survey's leakage.

    The uplift is the share of evaded fares extra inspection
    would catch; recovery is the share of caught fares actually
    collected. Both are stated by the caller -- the survey only
    prices the leakage they act on.
    """
    survey = allocation.get_survey(store, reference)
    uplift = _bounded(inspection_uplift_bp, "inspection_uplift_bp", 0, 10000)
    recovery = _bounded(recovery_bp, "recovery_bp", 0, 10000)
    caught = revenue.share_cents(survey.estimated_loss_cents, uplift)
    recovered = revenue.share_cents(caught, recovery)
    return {
        "survey": survey.reference,
        "survey_status": survey.status,
        "invalid_rate_bp": survey.invalid_rate_bp,
        **money_fields(
            estimated_loss=survey.estimated_loss_cents,
            caught=caught,
            recovered=recovered,
            remaining_loss=survey.estimated_loss_cents - recovered,
        ),
        "recovered_cents": recovered,
        "partial": survey.status != "accepted",
    }


def rule_board(store: Store) -> values.Report:
    """Pricing rules by kind and status, with adjustment spread.

    A rule set nobody can summarise is a rule set nobody approved
    as a whole: kinds, live counts and the deepest discount and
    steepest surcharge per kind are stated together.
    """
    rules = pricing.list_rules(store)
    kinds: dict[str, values.Report] = {}
    for kind in pricing.RULE_KINDS:
        mine = [rule for rule in rules if rule.kind == kind]
        live = [rule for rule in mine if rule.status == "active"]
        kinds[kind] = {
            "rules": len(mine),
            "active": len(live),
            "deepest_discount_bp": min((r.adjustment_bp for r in live), default=None),
            "steepest_surcharge_bp": max((r.adjustment_bp for r in live), default=None),
            "catalogues": len({rule.catalogue_code for rule in live}),
        }
    draft = sum(1 for rule in rules if rule.status == "draft")
    return {
        "kinds": kinds,
        "rules": len(rules),
        "active_rules": sum(1 for rule in rules if rule.status == "active"),
        "draft_rules": draft,
        "partial": draft > 0,
    }


@values.dated_report
def channel_board(store: Store, *, day: date) -> values.Report:
    """Live catalogue entries by channel, discount depth beside.

    Uncovered channels name where passengers buy unmanaged
    fares today. Average discount is live-entry arithmetic,
    not sales-weighted; yield boards carry the money view.
    """
    entries = [
        entry
        for entry in revenue.list_entries(store, status="active")
        if entry.valid_from <= day.isoformat() <= entry.valid_to
    ]
    channels: dict[str, values.Report] = {}
    for channel in revenue.CHANNELS:
        mine = [entry for entry in entries if entry.channel == channel]
        channels[channel] = {
            "live_entries": len(mine),
            "average_discount_bp": (
                sum(entry.discount_bp for entry in mine) // len(mine) if mine else None
            ),
            "with_refund_policy": sum(1 for e in mine if e.refund_policy_code),
        }
    uncovered = [c for c, row in channels.items() if not row["live_entries"]]
    return {
        "on": day.isoformat(),
        "channels": channels,
        "live_entries": len(entries),
        "uncovered_channels": uncovered,
        "partial": bool(uncovered),
    }


def concentration_board(store: Store) -> values.Report:
    """Corporate exposure concentration across accounts.

    One account holding most of the exposure is a credit decision
    whether anyone took it or not; shares and the largest holder
    are named, with suspended exposure separated.
    """
    accounts = corporate.list_accounts(store)
    exposed = [a for a in accounts if a.exposure_cents > 0]
    total = sum(a.exposure_cents for a in exposed)
    rows = [
        {
            "account": account.code,
            "status": account.status,
            "exposure_cents": account.exposure_cents,
            "share_bp": account.exposure_cents * 10000 // total if total else None,
        }
        for account in sorted(exposed, key=lambda a: -a.exposure_cents)
    ]
    suspended = sum(a.exposure_cents for a in exposed if a.status == "suspended")
    return {
        "accounts": len(accounts),
        "exposed_accounts": len(exposed),
        **money_fields(total_exposure=total, suspended_exposure=suspended),
        "largest": rows[0] if rows else None,
        "rows": rows,
        "partial": suspended > 0,
    }

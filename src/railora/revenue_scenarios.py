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
from datetime import date, timedelta

from railora import records, revenue, values
from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_pricing as pricing
from railora import revenue_quotas as quotas
from railora.errors import ValidationError
from railora.store import Store

MAX_ELASTICITY_BP = 30000
SCENARIO_LOADS_BP = (2000, 4000, 6000, 8000, 9500)


def _bounded(value: int, field: str, low: int, high: int) -> int:
    return values.int_range(value, field, low, high)


def _entry_quote(
    store: Store,
    entry: revenue.CatalogueEntry,
    leg: tuple[str, str, str, str],
    **extra: object,
) -> values.Report:
    """Managed quote for an entry on its own channel and class scope.

    Channel and travel class come from the entry itself, so a
    scenario prices the offer passengers on that channel meet,
    not an idealised version of it.
    """
    origin, destination, travel_date, purchase_date = leg
    return pricing.managed_quote(
        store,
        pricing.QuoteRequest(
            catalogue_code=entry.code,
            origin=origin,
            destination=destination,
            travel_date=travel_date,
            purchase_date=purchase_date,
            travel_class="first" if entry.travel_class == "first" else "standard",
            channel=entry.channel if entry.channel != "all" else "online",
            **extra,  # type: ignore[arg-type]
        ),
    )


def elasticity_scenario(
    *,
    price_cents: int,
    tickets: int,
    price_change_bp: int,
    elasticity_bp: int,
) -> values.Report:
    """One fare change judged against stated demand elasticity.

    Method: demand movement is price movement times elasticity,
    signed against the fare; volume is floored at zero because a
    railway cannot sell negative tickets however elastic the
    market is claimed to be. Revenue compares priced volume at
    both fares in exact cents, so rounding never decides the
    verdict on its own.

    ``elasticity_bp`` is demand movement per price movement:
    10000 means a 10% rise loses 10% of demand. Revenue after is
    priced tickets at the new fare, rounded the way money is;
    the verdict names whether the change earns or costs.
    """
    fare = _bounded(price_cents, "price_cents", 1, 10**9)
    volume = _bounded(tickets, "tickets", 0, 10**7)
    change = _bounded(price_change_bp, "price_change_bp", -9000, 30000)
    elasticity = _bounded(elasticity_bp, "elasticity_bp", 0, MAX_ELASTICITY_BP)
    demand_bp = -(change * elasticity // 10000)
    new_fare = revenue.adjusted_cents(fare, change)
    new_volume = max(
        volume + revenue.share_cents(volume, demand_bp)
        if demand_bp >= 0
        else volume - revenue.share_cents(volume, -demand_bp),
        0,
    )
    before = fare * volume
    after = new_fare * new_volume
    return {
        "price_change_bp": change,
        "elasticity_bp": elasticity,
        "demand_change_bp": demand_bp,
        "tickets_before": volume,
        "tickets_after": new_volume,
        **records.money_presentation(
            fare_before=fare,
            fare_after=new_fare,
            revenue_before=before,
            revenue_after=after,
            revenue_delta=after - before,
        ),
        "revenue_delta_cents": after - before,
        "verdict": "earns" if after > before else "costs" if after < before else "neutral",
        "partial": after < before,
    }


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
        **records.money_presentation(capped_revenue=sellable * fare, spill_at_fare=spill * fare),
        "partial": spill > 0 or quota.status != "open",
    }


def corporate_scenario(store: Store, account_code: str, *, extra_cents: int) -> values.Report:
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
        **records.money_presentation(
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
        if agreement.network_wide and agreement.valid_from <= day.isoformat() <= agreement.valid_to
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
    before = {code: amount for code, _s, amount in allocation.split_cents(total, shares)}
    after = {code: amount for code, _s, amount in allocation.split_cents(total, shifted)}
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
        **records.money_presentation(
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
        **records.money_presentation(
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
        **records.money_presentation(total_exposure=total, suspended_exposure=suspended),
        "largest": rows[0] if rows else None,
        "rows": rows,
        "partial": suspended > 0,
    }


def breakeven_elasticity(*, price_change_bp: int) -> values.Report:
    """The elasticity at which a fare change stops earning.

    Demand must fall by the share that exactly cancels the fare
    movement: for a rise of ``c`` basis points, volume may drop
    ``10000*c/(10000+c)`` before revenue turns. Stating that
    threshold beside an elasticity estimate turns an argument
    about taste into an argument about one number.
    """
    change = _bounded(price_change_bp, "price_change_bp", -9000, 30000)
    if change == 0:
        return {
            "price_change_bp": 0,
            "breakeven_demand_bp": 0,
            "breakeven_elasticity_bp": None,
            "reading": "no fare movement, nothing to break even against",
            "partial": False,
        }
    demand_bp = (
        -(10000 * change // (10000 + change))
        if change > 0
        else (-10000 * change // (10000 + change))
    )
    elasticity = abs(demand_bp) * 10000 // abs(change)
    direction = "rise" if change > 0 else "discount"
    return {
        "price_change_bp": change,
        "breakeven_demand_bp": demand_bp,
        "breakeven_elasticity_bp": elasticity,
        "reading": (
            f"a {abs(change)}bp {direction} earns while demand answers "
            f"below {elasticity}bp of elasticity"
        ),
        "partial": False,
    }


def discount_scenario(
    store: Store,
    catalogue_code: str,
    *,
    extra_discount_bp: int,
    base_tickets: int,
    fare_cents: int,
    elasticity_bp: int,
) -> values.Report:
    """Deepening one entry's discount, judged on stated elasticity.

    The entry's current discount is stated beside the deepened
    one, because a further 1000bp off an already discounted fare
    is a different promise from 1000bp off the leg price, and
    the floor the quote engine enforces still bounds the result.
    """
    entry = revenue.get_entry(store, catalogue_code)
    extra = _bounded(extra_discount_bp, "extra_discount_bp", 0, 9000)
    result = elasticity_scenario(
        price_cents=_bounded(fare_cents, "fare_cents", 1, 10**9),
        tickets=base_tickets,
        price_change_bp=-extra,
        elasticity_bp=elasticity_bp,
    )
    result.update(
        catalogue=entry.code,
        discount_before_bp=entry.discount_bp,
        discount_after_bp=min(entry.discount_bp + extra, revenue.MAX_DISCOUNT_BP),
        entry_status=entry.status,
    )
    result["partial"] = bool(result["partial"]) or entry.status != "active"
    return result


def quota_sizing(
    store: Store, reference: str, *, forecast_demand: int, target_utilisation_bp: int
) -> values.Report:
    """The cap a forecast demand implies at a target utilisation.

    Sizing a quota from the demand it is meant to ration: seats
    are forecast demand scaled so the cap would fill to the
    target share, never below what has already sold, because a
    cap under sold seats is a refusal waiting for its first
    passenger.
    """
    quota = quotas.get_quota(store, reference)
    demand = _bounded(forecast_demand, "forecast_demand", 0, 100000)
    target = _bounded(target_utilisation_bp, "target_utilisation_bp", 1000, 10000)
    implied = demand * 10000 // target if demand else 0
    recommended = max(implied, quota.sold)
    return {
        "quota": quota.reference,
        "catalogue": quota.catalogue_code,
        "current_seats": quota.quota_seats,
        "sold": quota.sold,
        "forecast_demand": demand,
        "target_utilisation_bp": target,
        "recommended_seats": recommended,
        "change_seats": recommended - quota.quota_seats,
        "partial": recommended != quota.quota_seats,
    }


def corporate_limit_scenario(store: Store, account_code: str, *, cover_days: int) -> values.Report:
    """A credit limit sized from the account's own charge history.

    Average daily charging over the account's live charges,
    scaled to the cover the desk wants between invoice runs,
    beside the limit as stated. An account with no charges yet
    has no history to size from and says so.
    """
    account = corporate.get_account(store, account_code)
    cover = _bounded(cover_days, "cover_days", 1, 365)
    charges = [
        charge
        for charge in corporate.list_charges(store, account_code=account.code)
        if charge.status != "void"
    ]
    if not charges:
        return {
            "account": account.code,
            "charges_seen": 0,
            "cover_days": cover,
            "recommended_limit_cents": None,
            "partial": True,
        }
    first = min(charge.charged_on for charge in charges)
    last = max(charge.charged_on for charge in charges)
    span_days = max((values.parse_date(last) - values.parse_date(first)).days + 1, 1)
    total = sum(charge.amount_cents for charge in charges)
    daily = total // span_days
    recommended = daily * cover
    return {
        "account": account.code,
        "charges_seen": len(charges),
        "history_from": first,
        "history_to": last,
        "cover_days": cover,
        **records.money_presentation(
            charged_total=total,
            average_daily=daily,
            current_limit=account.credit_limit_cents,
            recommended_limit=recommended,
        ),
        "recommended_limit_cents": recommended,
        "partial": recommended > account.credit_limit_cents,
    }


def allocation_preview(store: Store, *, period_from: str, period_to: str) -> values.Report:
    """A run's split previewed without freezing anything.

    The same agreements and retained revenue a run would freeze,
    answered as a preview so the desk can see the settlement
    before a second person is asked to approve it. Shares that
    do not sum to the whole answer partial with the shortfall.
    """
    first, last = values.year_range_text(period_from, period_to)
    agreements = [
        agreement
        for agreement in allocation.list_agreements(store, status="active")
        if agreement.network_wide and agreement.covers_period(first, last)
    ]
    covering = sum(a.share_bp for a in agreements)
    total = allocation.retained_revenue_cents(store, first, last)
    lines: list[values.Report] = []
    if covering == 10000:
        shares = [(a.operator_code, a.share_bp) for a in agreements]
        lines = [
            {"operator_code": code, "share_bp": share, "amount_cents": amount}
            for code, share, amount in allocation.split_cents(total, shares)
        ]
    return {
        **values.range_fields(first, last),
        "covering_share_bp": covering,
        "operators": len(agreements),
        **records.money_presentation(retained_total=total),
        "lines": lines,
        "partial": covering != 10000,
    }


def inspection_plan(
    store: Store, *, period_from: str, period_to: str, target_rate_bp: int
) -> values.Report:
    """Inspection effort implied by a target invalid rate.

    Accepted surveys in the period price the leakage; the plan
    states how many of the checked tickets would have to be
    valid for the rate to meet target, and the fares that
    improvement is worth at the surveyed average.
    """
    first, last = values.year_range_text(period_from, period_to)
    target = _bounded(target_rate_bp, "target_rate_bp", 0, 10000)
    surveys = [
        survey
        for survey in allocation.list_surveys(store, status="accepted")
        if first <= survey.surveyed_on <= last
    ]
    checked = sum(s.checked_count for s in surveys)
    invalid = sum(s.invalid_count for s in surveys)
    loss = sum(s.estimated_loss_cents for s in surveys)
    allowed_invalid = checked * target // 10000
    excess = max(invalid - allowed_invalid, 0)
    average_fare = loss // invalid if invalid else 0
    return {
        **values.range_fields(first, last),
        "surveys": len(surveys),
        "checked": checked,
        "invalid": invalid,
        "invalid_rate_bp": invalid * 10000 // checked if checked else None,
        "target_rate_bp": target,
        "excess_invalid": excess,
        **records.money_presentation(estimated_loss=loss, improvement_value=excess * average_fare),
        "partial": excess > 0 or not surveys,
    }


def fare_calendar(
    store: Store,
    catalogue_code: str,
    leg: tuple[str, str, str],
    *,
    notice_days: list[int],
) -> values.Report:
    """One entry priced by notice: what waiting costs the passenger.

    Each notice is bought that many days before travel through
    the managed quote, so advance rules and the entry window
    judge every rung. Notices outside the window refuse the
    whole calendar with the eligibility reasons, rather than
    silently dropping the rung the passenger asked about.
    """
    if not notice_days:
        raise ValidationError("state at least one notice", code="scenario_notice")
    origin, destination, travel_date = leg
    travel_day = values.parse_date(travel_date, field="travel_date")
    entry = revenue.get_entry(store, catalogue_code)
    rungs: list[values.Report] = []
    for notice in sorted(set(notice_days), reverse=True):
        checked = _bounded(notice, "notice_days", 0, 365)
        purchase_day = travel_day - timedelta(days=checked)
        dated_leg = (origin, destination, travel_day.isoformat(), purchase_day.isoformat())
        quote = _entry_quote(store, entry, dated_leg, departure_hour=8)
        rungs.append(
            {
                "notice_days": checked,
                "purchase_date": purchase_day.isoformat(),
                "price_cents": quote["price_cents"],
                "rules_fired": quote["rules_fired"],
            }
        )
    prices = [int(str(rung["price_cents"])) for rung in rungs]
    return {
        "catalogue": entry.code,
        "travel_date": travel_day.isoformat(),
        "rungs": rungs,
        "cheapest_notice_days": rungs[prices.index(min(prices))]["notice_days"],
        "waiting_cost_cents": prices[-1] - prices[0] if len(prices) > 1 else 0,
        "partial": entry.status != "active",
    }


def entry_comparison(
    store: Store,
    codes: tuple[str, str],
    leg: tuple[str, str, str, str],
) -> values.Report:
    """Two entries on one leg, priced the same day for the same trip.

    Discount, channel, advance window and refund policy differ
    between entries; the comparison states each beside the
    managed price so the cheaper offer's conditions are visible
    before the passenger chooses it.
    """
    rows: list[values.Report] = []
    origin, destination, travel_date, purchase_date = leg
    for code in codes:
        entry = revenue.get_entry(store, code)
        quote = _entry_quote(store, entry, (origin, destination, travel_date, purchase_date))
        rows.append(
            {
                "catalogue": entry.code,
                "channel": entry.channel,
                "discount_bp": entry.discount_bp,
                "advance_window_days": [entry.advance_min_days, entry.advance_max_days],
                "refund_policy": entry.refund_policy_code,
                "price_cents": quote["price_cents"],
            }
        )
    cheaper = min(rows, key=lambda row: int(str(row["price_cents"])))
    dearer = max(rows, key=lambda row: int(str(row["price_cents"])))
    return {
        "entries": rows,
        "cheaper": cheaper["catalogue"],
        "saving_cents": int(str(dearer["price_cents"])) - int(str(cheaper["price_cents"])),
        "partial": False,
    }


def policy_comparison(
    store: Store, first_code: str, second_code: str, *, amount_cents: int, hours: int
) -> values.Report:
    """Two refund policies at one notice, retained money compared.

    Refund and retained shares per policy at the same notice
    hour, so generosity is priced before a policy replaces
    another on the catalogue.
    """
    rows = []
    for code in (first_code, second_code):
        quote = revenue.refund_quote(store, code, amount_cents=amount_cents, hours_before=hours)
        rows.append(
            {
                "policy": quote["policy"],
                **{
                    presented: quote[source]
                    for presented, source in (
                        ("refund_share_bp", "refund_bp"),
                        ("refund_cents", "refund_cents"),
                        ("retained_cents", "retained_cents"),
                        ("fee_cents", "exchange_fee_cents"),
                    )
                },
            }
        )
    generous = max(rows, key=lambda row: int(str(row["refund_cents"])))
    return {
        "hours_before": hours,
        "policies": rows,
        "more_generous": generous["policy"],
        "refund_difference_cents": abs(
            int(str(rows[0]["refund_cents"])) - int(str(rows[1]["refund_cents"]))
        ),
        "partial": False,
    }


def operator_history(store: Store, operator_code: str) -> values.Report:
    """One operator's agreements and settled allocation over time.

    Counterparties ask what they were paid and under which
    shares; agreements in date order beside settled lines from
    every run answer from the frozen registers, not from memory.
    """
    operator = allocation.get_operator(store, operator_code)
    agreements = allocation.list_agreements(store, operator_code=operator.code)
    settled_lines: list[values.Report] = []
    for run in allocation.list_runs(store, status="settled"):
        detail = allocation.run_detail(store, run.reference)
        for line in values.report_rows(detail["lines"]):
            if line["operator_code"] == operator.code:
                settled_lines.append(
                    {
                        "run": run.reference,
                        "period_from": run.period_from,
                        "period_to": run.period_to,
                        "share_bp": line["share_bp"],
                        "amount_cents": line["amount_cents"],
                    }
                )
    return {
        "operator": operator.code,
        "operator_status": operator.status,
        "agreements": [agreement.to_dict() for agreement in agreements],
        "settled_lines": settled_lines,
        **records.money_presentation(
            allocated_total=operator.allocated_cents,
            settled_total=sum(int(str(line["amount_cents"])) for line in settled_lines),
        ),
        "partial": operator.status != "active",
    }


def forecast_calibration(store: Store) -> values.Report:
    """Published forecasts judged together: is confidence honest?

    Each published forecast's accuracy is set beside the
    confidence it claimed. A desk that claims ninety and lands
    seventy is not unlucky, it is miscalibrated, and the mean
    gap states by how much.
    """
    rows: list[values.Report] = []
    for forecast in allocation.list_forecasts(store, status="published"):
        view = allocation.forecast_view(store, forecast.reference)
        accuracy = view["accuracy_bp"]
        rows.append(
            {
                "forecast": forecast.reference,
                "basis": forecast.basis,
                "confidence_bp": forecast.confidence_bp,
                "accuracy_bp": accuracy,
                "gap_bp": (
                    forecast.confidence_bp - int(str(accuracy)) if accuracy is not None else None
                ),
            }
        )
    gaps = [int(str(row["gap_bp"])) for row in rows if row["gap_bp"] is not None]
    return {
        "published_forecasts": len(rows),
        "forecasts": rows,
        "mean_gap_bp": sum(gaps) // len(gaps) if gaps else None,
        "miscalibrated": [
            row["forecast"]
            for row in rows
            if row["gap_bp"] is not None and int(str(row["gap_bp"])) > 1000
        ],
        "partial": any(
            row["gap_bp"] is not None and int(str(row["gap_bp"])) > 1000 for row in rows
        ),
    }

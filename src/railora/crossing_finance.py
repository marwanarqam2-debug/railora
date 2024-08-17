"""Crossing finance: proposals discounted, closures compensated.

Payback alone flatters slow projects: a bridge that returns its
cost in year twenty is not the same proposition as barriers that
return theirs in year six, even at the same benefit-cost ratio.
This module discounts proposal benefits at a stated rate over a
stated horizon, ranks the live portfolio by net present value per
cent spent, and prices the road side of a closure -- diversion
minutes multiplied by vehicles and a stated value of time -- so
the compensation conversation starts from arithmetic both sides
can check. Every figure is derived from stated inputs in cents;
the discount rate and value of time are parameters with defaults
named in the answer, never hidden constants.
"""

from __future__ import annotations

from railora import crossing_proposals as proposal_register
from railora import crossings, values
from railora.crossing_proposals import CrossingProposal
from railora.store import Store

DEFAULT_DISCOUNT_PERCENT = 4
DEFAULT_VALUE_OF_TIME_CENTS_PER_HOUR = 1500


def net_present_value_cents(
    cost_cents: int,
    annual_benefit_cents: int,
    *,
    rate_percent: int = DEFAULT_DISCOUNT_PERCENT,
    horizon_years: int = 30,
) -> int:
    """Discounted benefits over the horizon, less the stated cost."""
    rate = values.int_range(rate_percent, "discount_percent", 0, 50) / 100
    years = values.int_range(horizon_years, "horizon_years", 1, 100)
    if rate == 0:
        discounted = annual_benefit_cents * years
    else:
        annuity = (1 - (1 + rate) ** -years) / rate
        discounted = round(annual_benefit_cents * annuity)
    return discounted - cost_cents


def discounted_payback_years(
    cost_cents: int,
    annual_benefit_cents: int,
    *,
    rate_percent: int = DEFAULT_DISCOUNT_PERCENT,
    horizon_years: int = 60,
) -> float | None:
    """Year discounted benefits repay the cost, or None beyond horizon."""
    if annual_benefit_cents <= 0:
        return None
    if cost_cents <= 0:
        return 0.0
    rate = values.int_range(rate_percent, "discount_percent", 0, 50) / 100
    cumulative = 0.0
    for year in range(1, horizon_years + 1):
        cumulative += annual_benefit_cents / (1 + rate) ** year
        if cumulative >= cost_cents:
            previous = cumulative - annual_benefit_cents / (1 + rate) ** year
            fraction = (cost_cents - previous) / (cumulative - previous)
            return round(year - 1 + fraction, 2)
    return None


def _discounted_value(
    proposal: CrossingProposal, discount_percent: int, horizon_years: int
) -> int:
    return net_present_value_cents(
        proposal.cost_cents,
        proposal.annual_benefit_cents,
        rate_percent=discount_percent,
        horizon_years=horizon_years,
    )


def portfolio_ranking(
    store: Store,
    *,
    discount_percent: int = DEFAULT_DISCOUNT_PERCENT,
    horizon_years: int = 30,
) -> values.Report:
    """Live proposals ranked by net present value per cent spent.

    Ranking by value per cent, rather than raw value, is what a
    fixed budget asks: the portfolio that removes the most risk
    for the money available, with the raw figures beside the rank
    so a large bridge is not hidden by a cheap fence.
    """
    ranked: list[values.Report] = []
    for proposal in proposal_register.list_proposals(store):
        if proposal.status not in ("proposed", "approved"):
            continue
        npv = _discounted_value(proposal, discount_percent, horizon_years)
        ranked.append(
            {
                "reference": proposal.reference,
                "crossing": proposal.crossing_code,
                "kind": proposal.kind,
                "title": proposal.title,
                "status": proposal.status,
                "cost_cents": proposal.cost_cents,
                "annual_benefit_cents": proposal.annual_benefit_cents,
                "net_present_value_cents": npv,
                "npv_per_cent": (
                    round(npv / proposal.cost_cents, 4) if proposal.cost_cents else None
                ),
                "discounted_payback_years": discounted_payback_years(
                    proposal.cost_cents,
                    proposal.annual_benefit_cents,
                    rate_percent=discount_percent,
                ),
                "worth_funding": npv > 0,
            }
        )
    ranked.sort(
        key=lambda entry: (
            entry["npv_per_cent"] is None,
            -float(str(entry["npv_per_cent"] or 0)),
            str(entry["reference"]),
        )
    )
    return {
        "discount_percent": discount_percent,
        "horizon_years": horizon_years,
        "portfolio": ranked,
        "live_proposals": len(ranked),
        "worth_funding": sum(1 for e in ranked if e["worth_funding"]),
        "total_cost_cents": sum(int(str(e["cost_cents"])) for e in ranked),
        "total_npv_cents": sum(int(str(e["net_present_value_cents"])) for e in ranked),
    }


def closure_compensation_estimate(
    store: Store,
    crossing_code: str,
    *,
    diversion_minutes: int,
    value_of_time_cents_per_hour: int = DEFAULT_VALUE_OF_TIME_CENTS_PER_HOUR,
    years: int = 10,
) -> values.Report:
    """Road-user cost of closing a crossing, stated inputs throughout.

    Every vehicle a day drives the diversion for the stated
    minutes; multiplied by a value of time and a horizon, that is
    the sum a closure proposal must beat with its safety and
    maintenance benefits before it deserves approval. The crossing's
    own traffic count is the input, so a quiet farm crossing and a
    busy town crossing price their closures very differently.
    """
    closure_subject = crossings.get_crossing(store, crossing_code)
    minutes = values.int_range(diversion_minutes, "diversion_minutes", 0, 600)
    hourly = values.int_range(
        value_of_time_cents_per_hour, "value_of_time_cents_per_hour", 0, 100000
    )
    horizon = values.int_range(years, "years", 1, 100)
    daily_vehicle_minutes = closure_subject.road_vehicles_per_day * minutes
    annual_cents = round(daily_vehicle_minutes * 365 * hourly / 60)
    return {
        "crossing": closure_subject.code,
        "road_vehicles_per_day": closure_subject.road_vehicles_per_day,
        "diversion_minutes": minutes,
        "value_of_time_cents_per_hour": hourly,
        "daily_vehicle_minutes": daily_vehicle_minutes,
        "annual_cost_cents": annual_cents,
        "annual_cost": values.format_money(annual_cents),
        "horizon_years": horizon,
        "horizon_cost_cents": annual_cents * horizon,
        "horizon_cost": values.format_money(annual_cents * horizon),
    }


def proposal_finance_detail(
    store: Store,
    reference: str,
    *,
    discount_percent: int = DEFAULT_DISCOUNT_PERCENT,
    horizon_years: int = 30,
) -> values.Report:
    """One proposal with discounted figures beside the simple ones."""
    proposal = proposal_register.get_proposal(store, reference)
    npv = _discounted_value(proposal, discount_percent, horizon_years)
    return {
        "proposal": proposal.to_dict(),
        "discount_percent": discount_percent,
        "horizon_years": horizon_years,
        "net_present_value_cents": npv,
        "net_present_value": values.format_money(npv),
        "discounted_payback_years": discounted_payback_years(
            proposal.cost_cents,
            proposal.annual_benefit_cents,
            rate_percent=discount_percent,
        ),
        "simple_payback_years": proposal.payback_years,
        "worth_funding": npv > 0,
    }

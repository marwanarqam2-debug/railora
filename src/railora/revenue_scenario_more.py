"""Revenue scenarios, second shelf: sizing, comparison, calibration.

Break-even elasticity, discount deepening, quota and credit
sizing, allocation preview, inspection planning, fare calendar,
entry and policy comparison, operator history and forecast
calibration -- stated changes priced against live registers,
writing nothing.
"""

from __future__ import annotations

from datetime import timedelta

from railora import revenue, values
from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_quotas as quotas
from railora.errors import ValidationError
from railora.records import money_fields
from railora.revenue_scenario_base import _bounded, _entry_quote, elasticity_scenario
from railora.store import Store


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


def corporate_limit_scenario(
    store: Store, account_code: str, *, cover_days: int
) -> values.Report:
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
        **money_fields(
            charged_total=total,
            average_daily=daily,
            current_limit=account.credit_limit_cents,
            recommended_limit=recommended,
        ),
        "recommended_limit_cents": recommended,
        "partial": recommended > account.credit_limit_cents,
    }


def allocation_preview(
    store: Store, *, period_from: str, period_to: str
) -> values.Report:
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
        **money_fields(retained_total=total),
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
        **money_fields(estimated_loss=loss, improvement_value=excess * average_fare),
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
        dated_leg = (
            origin,
            destination,
            travel_day.isoformat(),
            purchase_day.isoformat(),
        )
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
        quote = _entry_quote(
            store, entry, (origin, destination, travel_date, purchase_date)
        )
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
        "saving_cents": int(str(dearer["price_cents"]))
        - int(str(cheaper["price_cents"])),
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
        quote = revenue.refund_quote(
            store, code, amount_cents=amount_cents, hours_before=hours
        )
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
        **money_fields(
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
                    forecast.confidence_bp - int(str(accuracy))
                    if accuracy is not None
                    else None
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

"""Revenue boards: the managed money, judged in one place each.

Every board reads the registers live -- catalogue entries, pricing
rules, quotas, corporate charges, allocation agreements, forecasts,
evasion surveys -- beside the ticket, inventory and inspection
registers they manage, so a board can never disagree with the rows
it summarises. ``partial`` means the board found work: an entry
expiring with no successor, a quota nearly full, a corporate charge
ageing past its terms, shares that do not sum to the whole, a
forecast missing its confidence, evasion leaking faster than
penalties recover it.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import (
    records,
    revenue,
    values,
)
from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_pricing as pricing
from railora import revenue_quotas as quotas
from railora.records import money_fields
from railora.store import Store


@values.dated_report
def catalogue_board(store: Store, *, day: date) -> values.Report:
    """The catalogue as it stands: live offers, expiry, gaps.

    Expiry is judged thirty days ahead from the stated day, live
    entries are active rows regardless of window, and gaps name
    live entries with no pricing rules or no refund policy --
    offers selling without management or promise.
    """
    entries = revenue.list_entries(store)
    horizon = (day + timedelta(days=30)).isoformat()
    expiring = [
        entry
        for entry in entries
        if entry.status == "active" and day.isoformat() <= entry.valid_to <= horizon
    ]
    live = [entry for entry in entries if entry.status == "active"]
    return {
        "entries": len(entries),
        "by_status": records.tally(entries, "status"),
        "by_channel": records.tally(live, "channel"),
        "live_entries": [entry.to_dict() for entry in live],
        "expiring_30d": [entry.code for entry in expiring],
        "live_without_rules": [entry.code for entry in live if not entry.active_rules],
        "live_without_policy": [
            entry.code for entry in live if not entry.refund_policy_code
        ],
        "average_discount_bp": (
            sum(entry.discount_bp for entry in live) // len(live) if live else None
        ),
        "policies_by_status": records.tally(revenue.list_policies(store), "status"),
        "rules_by_kind": records.tally(
            pricing.list_rules(store, status="active"), "kind"
        ),
        "partial": bool(expiring),
    }


@values.range_report
def yield_board(store: Store, first: date, last: date) -> values.Report:
    """Retained revenue, average fare and mix over a period.

    Revenue is the retained judgement allocation and forecasts
    share, broken by fare and class so the desk can see which
    products earn and which merely sell.
    """
    retained = allocation.retained_revenue_cents(
        store, first.isoformat(), last.isoformat()
    )
    tickets = allocation.ticket_count(store, first.isoformat(), last.isoformat())
    by_fare = records.dict_rows(
        store,
        "SELECT f.code AS fare, COUNT(*) AS tickets, "
        "COALESCE(SUM(t.price_cents + t.class_change_cents), 0) AS gross_cents, "
        "COALESCE(SUM(t.refund_cents), 0) AS refund_cents, "
        "COALESCE(SUM(t.exchange_fee_cents), 0) AS exchange_fee_cents "
        "FROM tickets t JOIN fare_products f ON f.id = t.fare_id "
        "JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date BETWEEN ? AND ? GROUP BY f.code ORDER BY f.code",
        (first.isoformat(), last.isoformat()),
    )
    for row in by_fare:
        row.update(
            money_fields(
                gross=int(str(row["gross_cents"])),
                refunds=int(str(row["refund_cents"])),
            )
        )
    by_class = records.dict_rows(
        store,
        "SELECT t.travel_class AS class, COUNT(*) AS tickets, "
        "COALESCE(SUM(t.price_cents + t.class_change_cents), 0) AS gross_cents "
        "FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date BETWEEN ? AND ? AND t.status IN ('sold', 'used') "
        "GROUP BY t.travel_class ORDER BY t.travel_class",
        (first.isoformat(), last.isoformat()),
    )
    refunded = store.scalar_int(
        "SELECT COUNT(*) AS n FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE s.service_date BETWEEN ? AND ? AND t.status = 'refunded'",
        (first.isoformat(), last.isoformat()),
        "n",
    )
    return {
        **money_fields(retained=retained),
        "tickets": tickets,
        "refunded_tickets": refunded,
        "average_fare_cents": retained // tickets if tickets else None,
        "by_fare": by_fare,
        "by_class": by_class,
        "partial": tickets == 0,
    }


@values.dated_report
def refund_exposure(store: Store, *, day: date) -> values.Report:
    """Money that could walk back out: sold tickets still to travel.

    Exposure is the net paid value of sold tickets on future
    services, split by whether their fare refunds at all, beside
    the catalogue policies that would govern managed entries. It
    is the ceiling a disruption day could claim, stated before
    the disruption.
    """
    rows = records.dict_rows(
        store,
        "SELECT f.refundable AS refundable, COUNT(*) AS tickets, "
        "COALESCE(SUM(t.price_cents + t.class_change_cents), 0) AS value_cents "
        "FROM tickets t JOIN fare_products f ON f.id = t.fare_id "
        "JOIN services s ON s.id = t.service_id "
        "WHERE t.status = 'sold' AND s.service_date >= ? GROUP BY f.refundable",
        (day.isoformat(),),
    )
    refundable_value = sum(
        int(str(row["value_cents"])) for row in rows if int(str(row["refundable"]))
    )
    non_refundable_value = sum(
        int(str(row["value_cents"])) for row in rows if not int(str(row["refundable"]))
    )
    return {
        "future_sold_tickets": sum(int(str(row["tickets"])) for row in rows),
        **money_fields(
            refundable_exposure=refundable_value,
            non_refundable_value=non_refundable_value,
            total_exposure=refundable_value + non_refundable_value,
        ),
        "active_policies": len(revenue.list_policies(store, status="active")),
        "partial": refundable_value > 0,
    }


@values.dated_report
def quota_board(store: Store, *, _day: date) -> values.Report:
    """Advance quotas by fullness: exhausted and nearly-full first.

    Sold derives from live tickets on each entry fare, service
    and class, so refunds reopen quota seats immediately.
    Nearly-full means utilisation at or above eighty percent
    with seats remaining; exhausted means none remain.
    """
    open_quotas = quotas.list_quotas(store, status="open")
    ranked = sorted(
        open_quotas,
        key=lambda quota: (-(quota.utilisation_bp or 0), quota.reference),
    )
    return {
        "open_quotas": len(open_quotas),
        "closed_quotas": len(quotas.list_quotas(store, status="closed")),
        "exhausted": [quota.reference for quota in open_quotas if quota.exhausted],
        "nearly_full": [
            quota.reference
            for quota in open_quotas
            if not quota.exhausted and (quota.utilisation_bp or 0) >= 8000
        ],
        "quota_seats": sum(quota.quota_seats for quota in open_quotas),
        "quota_sold": sum(quota.sold for quota in open_quotas),
        "quotas": [quota.to_dict() for quota in ranked],
        "partial": any(quota.exhausted for quota in open_quotas),
    }


@values.dated_report
def corporate_board(store: Store, *, day: date) -> values.Report:
    """Corporate exposure, headroom and ageing across accounts.

    Exposure sums pending and invoiced charges; ageing counts
    pending charges older than each account's terms on the
    stated day. Over-limit accounts are named, not averaged.
    """
    accounts = corporate.list_accounts(store)
    overdue = 0
    for account in accounts:
        statement = corporate.account_statement(
            store, account.code, on_date=day.isoformat()
        )
        overdue += int(str(statement["overdue_pending"]))
    return {
        "accounts": len(accounts),
        "by_status": records.tally(accounts, "status"),
        **money_fields(
            exposure=sum(account.exposure_cents for account in accounts),
            pending=sum(account.pending_cents for account in accounts),
            headroom=sum(account.headroom_cents for account in accounts),
        ),
        "over_limit": [
            account.code for account in accounts if account.headroom_cents < 0
        ],
        "suspended_with_exposure": [
            account.code
            for account in accounts
            if account.status == "suspended" and account.exposure_cents
        ],
        "overdue_pending_charges": overdue,
        "accounts_detail": [account.to_dict() for account in accounts],
        "partial": bool(overdue),
    }


@values.dated_report
def allocation_board(store: Store, *, day: date) -> values.Report:
    """Shares covering today, runs by state, money settled so far.

    Covering share sums network-wide agreements whose validity
    includes the stated day. Settlement requires the whole
    10000 basis points; shortfall answers partial with figure.
    """
    agreements = allocation.list_agreements(store, status="active")
    covering = [
        agreement
        for agreement in agreements
        if agreement.network_wide
        and agreement.valid_from <= day.isoformat() <= agreement.valid_to
    ]
    share_total = sum(agreement.share_bp for agreement in covering)
    runs = allocation.list_runs(store)
    return {
        "operators": len(allocation.list_operators(store)),
        "active_agreements": len(agreements),
        "covering_today": [agreement.reference for agreement in covering],
        "covering_share_bp": share_total,
        "shares_complete": share_total == 10000,
        "leg_agreements": sum(1 for a in agreements if not a.network_wide),
        "runs_by_status": records.tally(runs, "status"),
        **money_fields(
            settled=sum(run.total_cents for run in runs if run.status == "settled"),
            approved_unsettled=sum(
                run.total_cents for run in runs if run.status == "approved"
            ),
        ),
        "unbalanced_runs": [run.reference for run in runs if not run.balanced],
        "partial": share_total != 10000,
    }


@values.dated_report
def forecast_board(store: Store, *, _day: date) -> values.Report:
    """Published forecasts judged against retained actuals.

    Accuracy folds absolute variance against expectation;
    confidence missed names forecasts landing below their
    claimed confidence, by reference for follow-up.
    """
    published = allocation.list_forecasts(store, status="published")
    views = [
        allocation.forecast_view(store, forecast.reference) for forecast in published
    ]
    accuracies = [
        int(str(view["accuracy_bp"]))
        for view in views
        if view["accuracy_bp"] is not None
    ]
    return {
        "published_forecasts": len(published),
        "draft_forecasts": len(allocation.list_forecasts(store, status="draft")),
        "forecasts": views,
        "mean_accuracy_bp": (
            sum(accuracies) // len(accuracies) if accuracies else None
        ),
        "confidence_missed": [
            str(view["reference"]) for view in views if not view["confidence_met"]
        ],
        "partial": any(not view["confidence_met"] for view in views),
    }


@values.range_report
def evasion_board(store: Store, first: date, last: date) -> values.Report:
    """Estimated leakage beside observed checks and penalty recovery.

    Accepted surveys price the invalid rate; the inspection
    register counts what conductors actually found in the period;
    penalty notices state what was recovered. Leakage estimated
    far above recovery is the case for more inspection shifts,
    stated with all three figures so it can be argued with.
    """
    surveys = [
        survey
        for survey in allocation.list_surveys(store, status="accepted")
        if first.isoformat() <= survey.surveyed_on <= last.isoformat()
    ]
    checked = sum(survey.checked_count for survey in surveys)
    invalid = sum(survey.invalid_count for survey in surveys)
    sample_loss = sum(survey.estimated_loss_cents for survey in surveys)
    inspections = records.dict_rows(
        store,
        "SELECT result, COUNT(*) AS n FROM ticket_inspections "
        "WHERE checked_on BETWEEN ? AND ? GROUP BY result",
        (first.isoformat(), last.isoformat()),
    )
    observed_checked = sum(int(str(row["n"])) for row in inspections)
    observed_invalid = sum(
        int(str(row["n"])) for row in inspections if row["result"] != "valid"
    )
    penalties = records.dict_rows(
        store,
        "SELECT status, COUNT(*) AS n, "
        "COALESCE(SUM(amount_cents + late_fee_cents), 0) AS value_cents "
        "FROM penalty_notices WHERE issued_on BETWEEN ? AND ? GROUP BY status",
        (first.isoformat(), last.isoformat()),
    )
    recovered = sum(
        int(str(row["value_cents"])) for row in penalties if row["status"] == "paid"
    )
    outstanding = sum(
        int(str(row["value_cents"]))
        for row in penalties
        if row["status"] in ("issued", "appealed", "upheld")
    )
    retained = allocation.retained_revenue_cents(
        store, first.isoformat(), last.isoformat()
    )
    invalid_rate_bp = invalid * 10000 // checked if checked else None
    estimated_leakage = (
        retained * invalid // max(checked - invalid, 1) if checked and invalid else 0
    )
    return {
        "accepted_surveys": len(surveys),
        "survey_checked": checked,
        "survey_invalid": invalid,
        "invalid_rate_bp": invalid_rate_bp,
        **money_fields(
            sample_loss=sample_loss,
            estimated_leakage=estimated_leakage,
            penalty_recovered=recovered,
            penalty_outstanding=outstanding,
            retained_revenue=retained,
        ),
        "observed_checked": observed_checked,
        "observed_invalid": observed_invalid,
        "observed_invalid_rate_bp": (
            observed_invalid * 10000 // observed_checked if observed_checked else None
        ),
        "penalties_by_status": {
            str(row["status"]): int(str(row["n"])) for row in penalties
        },
        "recovery_bp_of_leakage": (
            recovered * 10000 // estimated_leakage if estimated_leakage else None
        ),
        "partial": estimated_leakage > recovered,
    }


@values.range_report
def revenue_mix(store: Store, first: date, last: date) -> values.Report:
    """Where the period's money came from, stream by stream.

    Tickets retained, season passes, freight consignments, paid
    penalties and corporate charges invoiced -- one mix table so a
    revenue conversation starts from the whole railway, not the
    stream whoever is speaking happens to own.
    """
    streams = {
        "tickets_retained": allocation.retained_revenue_cents(
            store, first.isoformat(), last.isoformat()
        ),
        "season_passes": store.scalar_int(
            "SELECT COALESCE(SUM(price_cents - COALESCE(refund_cents, 0)), 0) AS total "
            "FROM season_passes WHERE valid_from BETWEEN ? AND ?",
            (first.isoformat(), last.isoformat()),
            "total",
        ),
        "freight": store.scalar_int(
            "SELECT COALESCE(SUM(c.price_cents), 0) AS total FROM consignments c "
            "JOIN services s ON s.id = c.service_id "
            "WHERE s.service_date BETWEEN ? AND ? AND c.status <> 'cancelled'",
            (first.isoformat(), last.isoformat()),
            "total",
        ),
        "penalties_paid": store.scalar_int(
            "SELECT COALESCE(SUM(amount_cents + late_fee_cents), 0) AS total "
            "FROM penalty_notices WHERE status = 'paid' AND issued_on BETWEEN ? AND ?",
            (first.isoformat(), last.isoformat()),
            "total",
        ),
        "corporate_invoiced": store.scalar_int(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM corporate_charges "
            "WHERE status IN ('invoiced', 'paid') AND charged_on BETWEEN ? AND ?",
            (first.isoformat(), last.isoformat()),
            "total",
        ),
    }
    total = sum(streams.values())
    return {
        "streams": [
            {
                "stream": name,
                **money_fields(amount=amount),
                "share_bp": amount * 10000 // total if total else None,
            }
            for name, amount in sorted(streams.items(), key=lambda item: -item[1])
        ],
        **money_fields(total=total),
        "partial": total == 0,
    }

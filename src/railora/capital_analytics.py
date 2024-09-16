"""Capital analytics: digest, trend, export and snapshot.

The digest gathers the period into one attention list -- unassessed
candidates, approved renewals without funding, target years already
passed -- beside the age profile, derived candidates, deferred
risk and funding gap the boards state in full. The trend chunks
the window into months. Registers export as CSV or a
contract-validated JSON snapshot; the contract itself lives in
:mod:`railora.capital_contract`.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import asset_reports, capital, capital_contract, records, register_export, values
from railora import capital_candidates as candidates
from railora import capital_delivery as delivery
from railora import capital_funding as funding
from railora import capital_lifecycle as lifecycle
from railora import capital_reports as reports
from railora import capital_scoring as scoring
from railora.store import Store


@values.dated_report
def digest(store: Store, from_date: str, to_date: str, *, day: date) -> values.Report:
    """The period's whole capital story with an attention list."""
    profile = reports.age_profile(store, on_date=day.isoformat())
    derived = reports.derived_candidates(store, on_date=day.isoformat())
    deferred = reports.deferred_risk(store, on_date=day.isoformat())
    funding_view = reports.funding_board(store, on_date=day.isoformat())
    spend = reports.spend_report(store, from_date, to_date)
    renewal = asset_reports.renewal_plan(store, on_date=day.isoformat())
    live = [
        candidate
        for candidate in candidates.list_candidates(store)
        if candidate.status in candidates.LIVE_STATUSES
    ]
    attention: list[values.Report] = []
    for candidate in live:
        if candidate.latest_verdict is None:
            attention.append(
                {
                    "kind": "unassessed_candidate",
                    **candidate.identity_fields(),
                }
            )
        if candidate.status == "approved" and not candidate.allocated_cents:
            attention.append(
                {
                    "kind": "approved_unfunded",
                    **candidate.identity_fields(),
                    "estimated_cost_cents": candidate.estimated_cost_cents,
                }
            )
        if candidate.target_year < day.year:
            attention.append(
                {
                    "kind": "target_year_passed",
                    **candidate.identity_fields(),
                    "target_year": candidate.target_year,
                }
            )
    return {
        **values.range_fields(from_date, to_date),
        "programmes": len(capital.list_programmes(store)),
        "live_candidates": len(live),
        "candidates_by_status": records.tally(candidates.list_candidates(store), "status"),
        "past_life_assets": profile["past_life_assets"],
        "derived_candidates": derived["candidate_count"],
        "deferred_risk_points": deferred["total_risk_points"],
        "funding_gap_cents": funding_view["funding_gap_cents"],
        "spend_cents": spend["spend_cents"],
        "renewal_horizon_cost_cents": renewal["horizon_renewal_cost_cents"],
        "attention": attention,
        "attention_count": len(attention),
        "partial": bool(attention) or bool(derived["partial"]),
    }


@values.range_report
def trend(store: Store, first: date, last: date) -> values.Report:
    """Monthly chunks: assessments, deferrals, allocations, spend."""
    months: list[values.Report] = []
    cursor = first.replace(day=1)
    while cursor <= last:
        month_end = (
            cursor.replace(year=cursor.year + 1, month=1) - timedelta(days=1)
            if cursor.month == 12
            else cursor.replace(month=cursor.month + 1) - timedelta(days=1)
        )
        low, high = cursor.isoformat(), month_end.isoformat()
        assessed = [
            row for row in scoring.list_assessments(store) if low <= row.assessed_on <= high
        ]
        deferred = [
            row for row in candidates.list_deferrals(store) if low <= row.deferred_on <= high
        ]
        spent = [
            row
            for row in delivery.list_spend(store)
            if low <= row.spent_on <= high and row.status != "reversed"
        ]
        months.append(
            {
                "month": low[:7],
                "assessments": len(assessed),
                "fund_verdicts": sum(1 for row in assessed if row.verdict == "fund"),
                "deferrals": len(deferred),
                "risk_points_accepted": sum(row.risk_points for row in deferred),
                "spend_cents": sum(row.amount_cents for row in spent),
            }
        )
        cursor = month_end + timedelta(days=1)
    return {
        "months": months,
        "total_spend_cents": sum(int(str(m["spend_cents"])) for m in months),
        "total_risk_points_accepted": sum(int(str(m["risk_points_accepted"])) for m in months),
        "partial": any(int(str(m["deferrals"])) for m in months),
    }


@values.dated_report
def forecast(store: Store, programme_code: str, *, day: date) -> values.Report:
    """Year-end spend forecast for a programme from its burn rate.

    Approved spend so far this year, divided by the fraction of
    the year elapsed, projects where the programme lands against
    the year's allocatable budget net of contingency. The
    projection is deliberately naive -- straight-line burn, no
    seasonality -- and says so: it is an early-warning line for
    the conversation, not a promise. Months of headroom left
    states how long the remaining allocatable money lasts at
    the current monthly rate.
    """
    programme = capital.get_programme(store, programme_code)
    year = capital.get_year(store, programme.code, day.year)
    programme_candidates = {
        candidate.reference
        for candidate in candidates.list_candidates(store, programme_code=programme.code)
    }
    spent_ytd = sum(
        row.amount_cents
        for row in delivery.list_spend(store, status="approved")
        if row.candidate_reference in programme_candidates
        and row.spent_on.startswith(f"{day.year}-")
        and row.spent_on <= day.isoformat()
    )
    elapsed_days = (day - day.replace(month=1, day=1)).days + 1
    year_days = 366 if day.year % 4 == 0 and (day.year % 100 != 0 or day.year % 400 == 0) else 365
    projected = spent_ytd * year_days // elapsed_days if spent_ytd else 0
    monthly_burn = spent_ytd * 30 // elapsed_days if spent_ytd else 0
    remaining = year.allocatable_cents - spent_ytd
    headroom_months = remaining * 10 // monthly_burn if monthly_burn and remaining > 0 else None
    return {
        "programme_code": programme.code,
        "year": day.year,
        "elapsed_days": elapsed_days,
        "year_days": year_days,
        "basis": "straight-line burn rate, no seasonality",
        **records.money_presentation(
            spent_ytd=spent_ytd,
            projected_year_end=projected,
            allocatable=year.allocatable_cents,
            projected_variance=year.allocatable_cents - projected,
            monthly_burn=monthly_burn,
            remaining_allocatable=remaining,
        ),
        "headroom_months_tenths": headroom_months,
        "overspend_projected": projected > year.allocatable_cents,
        "partial": spent_ytd == 0,
    }


def _rows(loader: object, store: Store) -> list[values.Report]:
    return [row.to_dict() for row in loader(store)]  # type: ignore[operator]


REGISTERS: register_export.RegisterTable = {
    "programmes": (
        ("code", "name", "starts_year", "ends_year", "discount_rate_bp", "status", "budget_cents"),
        lambda store: _rows(capital.list_programmes, store),
    ),
    "programme_years": (
        (
            "programme_code",
            "year",
            "budget_cents",
            "contingency_bp",
            "status",
            "allocated_cents",
            "funded_cents",
            "headroom_cents",
        ),
        lambda store: _rows(capital.list_years, store),
    ),
    "funding_tranches": (
        (
            "reference",
            "programme_code",
            "year",
            "source",
            "amount_cents",
            "status",
            "expires_on",
            "allocated_cents",
        ),
        lambda store: _rows(funding.list_tranches, store),
    ),
    "renewal_candidates": (
        (
            "reference",
            "asset_code",
            "programme_code",
            "title",
            "reason",
            "estimated_cost_cents",
            "annual_benefit_cents",
            "target_year",
            "status",
            "allocated_cents",
            "spent_cents",
            "latest_verdict",
        ),
        lambda store: _rows(candidates.list_candidates, store),
    ),
    "candidate_assessments": (
        (
            "reference",
            "candidate_reference",
            "assessed_on",
            "total_points",
            "benefit_cost_tenths",
            "verdict",
        ),
        lambda store: _rows(scoring.list_assessments, store),
    ),
    "capital_allocations": (
        (
            "reference",
            "candidate_reference",
            "tranche_reference",
            "programme_code",
            "year",
            "amount_cents",
            "status",
        ),
        lambda store: _rows(delivery.list_allocations, store),
    ),
    "renewal_possession_links": (
        (
            "reference",
            "candidate_reference",
            "possession_id",
            "possession_date",
            "section",
            "status",
        ),
        lambda store: _rows(delivery.list_links, store),
    ),
    "renewal_deferrals": (
        (
            "reference",
            "candidate_reference",
            "deferred_on",
            "from_year",
            "to_year",
            "risk_points",
            "approved_by",
        ),
        lambda store: _rows(candidates.list_deferrals, store),
    ),
    "lifecycle_profiles": (
        (
            "asset_code",
            "maintenance_cents_per_year",
            "inspection_cents_per_year",
            "failure_cents_per_year",
            "annual_cost_cents",
        ),
        lambda store: _rows(lifecycle.list_profiles, store),
    ),
    "capital_spend": (
        (
            "reference",
            "candidate_reference",
            "spent_on",
            "kind",
            "amount_cents",
            "invoice_ref",
            "status",
        ),
        lambda store: _rows(delivery.list_spend, store),
    ),
}


def export_csv(store: Store, kind: str) -> str:
    """One capital register as CSV text."""
    return register_export.export_csv(store, REGISTERS, kind)


def snapshot(store: Store) -> values.Report:
    """Every capital register as one contract-validated snapshot."""
    gathered = register_export.snapshot(store, "railora-capital", REGISTERS)
    verdict = capital_contract.validate_snapshot(gathered)
    gathered["contract_valid"] = verdict["valid"]
    gathered["contract_violations"] = verdict["violations"]
    gathered["partial"] = not verdict["valid"]
    return gathered


def contract_check(store: Store) -> values.Report:
    """The live snapshot judged against its data contract."""
    gathered = register_export.snapshot(store, "railora-capital", REGISTERS)
    return capital_contract.validate_snapshot(gathered)

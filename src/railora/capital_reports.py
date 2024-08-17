"""Capital reporting: age profiles, derived candidates, boards.

The age profile reads the whole estate at once -- infrastructure
assets by kind with life consumed and condition, structures with
their open defects, feeder stations and electrical sections by
condition, signals by age -- because a capital programme argues
from the estate, not from one register. Derived candidates are
the renewals the evidence already asks for: assets past life, in
poor or critical condition, inspection-overdue or carrying open
critical work, with no live candidate yet, each with the reason
the evidence states and the points it would score. Nothing is
proposed automatically; a planner proposes, the report only
refuses to let the evidence go unread.

Deferred risk sums what slipping renewals accepted, the funding
board sets budgets against confirmed money and allocations, and
the digest gathers the period into one attention list. Registers
export as CSV or a contract-validated JSON snapshot through the
shared machinery and :mod:`railora.capital_contract`.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import (
    assets,
    capital,
    records,
    values,
)
from railora import capital_candidates as candidates
from railora import capital_delivery as delivery
from railora import capital_funding as funding
from railora import capital_lifecycle as lifecycle
from railora import capital_scoring as scoring
from railora.capital_ranking import ranking as ranking
from railora.capital_ranking import renewal_wave as renewal_wave
from railora.records import money_fields
from railora.store import Store


def _age_years_tenths(base: date, on_day: date) -> int:
    return max(0, (on_day - base).days * 10 // 365)


@values.dated_report
def age_profile(store: Store, *, day: date) -> values.Report:
    """The estate's age and condition, register by register."""
    live = assets.list_assets(store, status="active")
    by_kind: dict[str, list[assets.Asset]] = {}
    for asset in live:
        by_kind.setdefault(asset.kind, []).append(asset)
    kind_rows: list[values.Report] = []
    for kind in assets.ASSET_KINDS:
        group = by_kind.get(kind, [])
        if not group:
            continue
        past_life = [a for a in group if a.life_expires_on < day]
        expiring = [
            a for a in group if day <= a.life_expires_on <= day + timedelta(days=1825)
        ]
        kind_rows.append(
            {
                "kind": kind,
                "assets": len(group),
                "mean_age_years": values.mean_or_none(
                    sum(_age_years_tenths(a.life_base_on, day) for a in group),
                    len(group) * 10,
                ),
                "past_life": len(past_life),
                "expiring_5y": len(expiring),
                "poor_or_critical": sum(
                    1 for a in group if a.condition_grade in ("poor", "critical")
                ),
                "inspection_overdue": sum(
                    1 for a in group if a.next_inspection_due_on < day
                ),
                "renewal_cost_cents": sum(a.renewal_cost_cents for a in past_life),
                "expiring_cost_cents": sum(a.renewal_cost_cents for a in expiring),
            }
        )
    structures = records.dict_rows(
        store,
        "SELECT kind, condition_grade, COUNT(*) AS structures, "
        "(SELECT COUNT(*) FROM structure_defects d JOIN structures s2 "
        "ON s2.code = d.structure_code WHERE s2.kind = structures.kind "
        "AND s2.condition_grade = structures.condition_grade "
        "AND d.status <> 'closed' AND d.grade >= 4) AS serious_defects "
        "FROM structures WHERE status = 'active' "
        "GROUP BY kind, condition_grade ORDER BY kind, condition_grade",
        (),
    )
    power = records.dict_rows(
        store,
        "SELECT 'feeder_station' AS register, condition_grade, COUNT(*) AS assets "
        "FROM feeder_stations WHERE status = 'active' GROUP BY condition_grade "
        "UNION ALL SELECT 'electrical_section', condition_grade, COUNT(*) "
        "FROM electrical_sections WHERE status <> 'retired' GROUP BY condition_grade "
        "ORDER BY register, condition_grade",
        (),
    )
    signals = records.dict_rows(
        store,
        "SELECT kind, COUNT(*) AS signals, MIN(installed_on) AS oldest_installed_on, "
        "SUM(CASE WHEN last_inspected_on IS NULL THEN 1 ELSE 0 END) "
        "AS never_inspected FROM signals WHERE status = 'active' "
        "GROUP BY kind ORDER BY kind",
        (),
    )
    past_cost = sum(int(str(row["renewal_cost_cents"])) for row in kind_rows)
    return {
        "assets": len(live),
        "by_kind": kind_rows,
        "past_life_assets": sum(int(str(row["past_life"])) for row in kind_rows),
        **money_fields(past_life_renewal_cost=past_cost),
        "structures": structures,
        "power": power,
        "signals": signals,
        "partial": past_cost > 0,
    }


def _derived_reason(asset: assets.Asset, day: date, critical_orders: int) -> str | None:
    if asset.life_expires_on < day:
        return "life_expired"
    if asset.condition_grade in ("poor", "critical"):
        return "condition"
    if critical_orders:
        return "defect"
    if asset.next_inspection_due_on < day:
        return "inspection"
    return None


@values.dated_report
def derived_candidates(
    store: Store, *, day: date, horizon_years: int = 5
) -> values.Report:
    """Renewals the evidence asks for, none yet proposed, worst first."""
    horizon = values.int_range(horizon_years, "horizon_years", 0, 50)
    live_codes = {
        candidate.asset_code
        for candidate in candidates.list_candidates(store)
        if candidate.status in candidates.LIVE_STATUSES
    }
    critical = {
        str(row["asset_code"]): int(str(row["n"]))
        for row in records.dict_rows(
            store,
            "SELECT asset_code, COUNT(*) AS n FROM asset_work_orders "
            "WHERE status IN ('open', 'planned') AND severity = 'critical' "
            "GROUP BY asset_code",
            (),
        )
    }
    rows: list[values.Report] = []
    for asset in assets.list_assets(store, status="active"):
        if asset.code in live_codes:
            continue
        reason = _derived_reason(asset, day, critical.get(asset.code, 0))
        expiring = day <= asset.life_expires_on <= day + timedelta(days=365 * horizon)
        if reason is None and not expiring:
            continue
        evidence_points = scoring.evidence_points(store, asset, day)
        rows.append(
            {
                "asset_code": asset.code,
                "asset_kind": asset.kind,
                "condition_grade": asset.condition_grade,
                "reason": reason or "life_expired",
                "life_expires_on": asset.life_expires_on.isoformat(),
                "remaining_life_days": (asset.life_expires_on - day).days,
                "next_inspection_due_on": asset.next_inspection_due_on.isoformat(),
                "open_work_orders": asset.open_work_orders,
                "critical_work_orders": critical.get(asset.code, 0),
                "estimated_cost_cents": asset.renewal_cost_cents,
                "estimated_cost": values.format_money(asset.renewal_cost_cents),
                "evidence_points": evidence_points,
                "suggested_target_year": max(day.year, asset.life_expires_on.year),
            }
        )
    rows.sort(key=lambda row: -int(str(row["evidence_points"])))
    total = sum(int(str(row["estimated_cost_cents"])) for row in rows)
    return {
        "horizon_years": horizon,
        "candidate_count": len(rows),
        **money_fields(estimated_cost=total),
        "candidates": rows,
        "partial": bool(rows),
    }


@values.dated_report
def deferred_risk(store: Store, *, day: date) -> values.Report:
    """What slipped renewals accepted: risk points, years, money."""
    deferrals = candidates.list_deferrals(store)
    deferred = candidates.list_candidates(store, status="deferred")
    rows: list[values.Report] = []
    for candidate in deferred:
        own = [d for d in deferrals if d.candidate_reference == candidate.reference]
        asset = assets.get_asset(store, candidate.asset_code)
        rows.append(
            {
                **candidate.identity_fields(),
                "condition_grade": asset.condition_grade,
                "target_year": candidate.target_year,
                "years_slipped": sum(d.to_year - d.from_year for d in own),
                "deferrals": len(own),
                "risk_points": sum(d.risk_points for d in own),
                "estimated_cost_cents": candidate.estimated_cost_cents,
                "past_life": asset.life_expires_on < day,
                "latest_verdict": candidate.latest_verdict,
            }
        )
    rows.sort(key=lambda row: -int(str(row["risk_points"])))
    total_risk = sum(int(str(row["risk_points"])) for row in rows)
    total_cost = sum(int(str(row["estimated_cost_cents"])) for row in rows)
    return {
        "deferred_candidates": len(rows),
        "total_risk_points": total_risk,
        **money_fields(deferred_cost=total_cost),
        "candidates": rows,
        "partial": bool(rows),
    }


@values.dated_report
def funding_board(store: Store, *, day: date) -> values.Report:
    """Budgets against confirmed money and allocations, every year."""
    years = capital.list_years(store)
    rows = [year.to_dict() for year in years]
    expiring = [
        tranche.to_dict()
        for tranche in funding.list_tranches(store)
        if tranche.status in ("pledged", "confirmed")
        and tranche.expires_on is not None
        and day.isoformat()
        <= tranche.expires_on
        <= (day + timedelta(days=365)).isoformat()
    ]
    budget = sum(year.budget_cents for year in years)
    allocated = sum(year.allocated_cents for year in years)
    funded = sum(year.funded_cents for year in years)
    return {
        "years": rows,
        **money_fields(
            budget=budget,
            allocated=allocated,
            funded=funded,
            funding_gap=allocated - funded,
        ),
        "over_allocated_years": [
            f"{year.programme_code}/{year.year}"
            for year in years
            if year.headroom_cents < 0
        ],
        "tranches_expiring_365d": expiring,
        "partial": funded < allocated or any(year.headroom_cents < 0 for year in years),
    }


@values.range_report
def spend_report(store: Store, first: str, last: str) -> values.Report:
    """Spend in a window by kind, with candidate overruns named."""
    rows = [
        spend
        for spend in delivery.list_spend(store)
        if first <= spend.spent_on <= last and spend.status != "reversed"
    ]
    by_kind: dict[str, int] = {}
    for spend in rows:
        by_kind[spend.kind] = by_kind.get(spend.kind, 0) + spend.amount_cents
    overruns = [
        {
            **candidate.identity_fields(),
            "estimated_cost_cents": candidate.estimated_cost_cents,
            "spent_cents": candidate.spent_cents,
            "overrun_cents": candidate.spent_cents - candidate.estimated_cost_cents,
        }
        for candidate in candidates.list_candidates(store)
        if candidate.spent_cents > candidate.estimated_cost_cents
    ]
    total = sum(spend.amount_cents for spend in rows)
    return {
        "entries": len(rows),
        **money_fields(spend=total),
        "by_kind_cents": by_kind,
        "approved_cents": sum(
            spend.amount_cents for spend in rows if spend.status == "approved"
        ),
        "overruns": overruns,
        "partial": bool(overruns),
    }


def whole_life_board(
    store: Store, *, discount_rate_bp: int = capital.DEFAULT_DISCOUNT_RATE_BP
) -> values.Report:
    """Profiled assets ranked by what renewing saves over standing still."""
    rows = [
        lifecycle.whole_life_cost(
            store, profile.asset_code, discount_rate_bp=discount_rate_bp
        )
        for profile in lifecycle.list_profiles(store)
    ]
    rows.sort(key=lambda row: -int(str(row["saving_cents"])))
    return {
        "discount_rate_bp": discount_rate_bp,
        "profiled_assets": len(rows),
        "renew_cheaper": sum(1 for row in rows if row["cheaper"] == "renew"),
        "assets": rows,
        "partial": any(row["cheaper"] == "renew" for row in rows),
    }


def funding_walk(
    store: Store, programme_code: str, headroom: dict[int, int]
) -> tuple[list[values.Report], int, dict[int, int]]:
    """Walk approved candidates in score order against year money.

    The one walk behind the funding plan and every scaled
    scenario: each candidate draws its funding gap from its
    target year's remaining headroom, a candidate the year cannot
    cover is named short with the exact shortfall, and later
    candidates queue behind it in score order. Returns the rows,
    the total shortfall and the headroom left per year.
    """
    approved = [
        candidate
        for candidate in candidates.list_candidates(
            store, programme_code=programme_code
        )
        if candidate.status == "approved"
    ]
    approved.sort(
        key=lambda candidate: (
            -(candidate.latest_total_points or 0),
            candidate.target_year,
            candidate.reference,
        )
    )
    remaining = dict(headroom)
    walk_rows: list[values.Report] = []
    shortfall_total = 0
    for candidate in approved:
        gap = candidate.estimated_cost_cents - candidate.allocated_cents
        available = remaining.get(candidate.target_year, 0)
        covered = min(gap, max(available, 0))
        shortfall = gap - covered
        shortfall_total += shortfall
        remaining[candidate.target_year] = available - covered
        walk_rows.append(
            {
                **candidate.identity_fields(),
                "title": candidate.title,
                "target_year": candidate.target_year,
                "total_points": candidate.latest_total_points,
                "funded": shortfall == 0,
                **money_fields(
                    funding_gap=gap,
                    covered=covered,
                    shortfall=shortfall,
                ),
            }
        )
    return walk_rows, shortfall_total, remaining


@values.dated_report
def funding_plan(store: Store, programme_code: str, *, _day: date) -> values.Report:
    """Approved candidates against the money each target year holds.

    Ranking says who deserves funding first; the plan says whether
    the years they target can pay. Approved candidates are walked
    in score order, each drawing its funding gap from its target
    year's remaining allocatable headroom. A candidate the year
    cannot cover is named short with the exact shortfall, and
    later candidates for the same year queue behind it -- the
    plan never quietly reorders the round to make the sums fit.
    """
    programme = capital.get_programme(store, programme_code)
    headroom = {
        year.year: year.headroom_cents
        for year in capital.list_years(store, programme_code=programme.code)
    }
    walked, shortfall_total, remaining = funding_walk(store, programme.code, headroom)
    rows = [
        {
            **{
                k: v
                for k, v in row.items()
                if k not in ("funded", "covered", "covered_cents")
            },
            "funded_in_plan": row["funded"],
            "covered_by_year": row["covered"],
            "covered_by_year_cents": row["covered_cents"],
        }
        for row in walked
    ]
    year_rows = [
        {
            "year": year,
            **money_fields(remaining_headroom=left),
        }
        for year, left in sorted(remaining.items())
    ]
    return {
        "programme_code": programme.code,
        "programme_status": programme.status,
        "approved_candidates": len(rows),
        "funded_in_plan": sum(1 for row in rows if row["funded_in_plan"]),
        **money_fields(total_shortfall=shortfall_total),
        "candidates": rows,
        "years": year_rows,
        "partial": shortfall_total > 0,
    }


@values.dated_report
def readiness_board(store: Store, *, _day: date) -> values.Report:
    """How ready each live candidate is to deliver, check by check.

    A candidate is ready when five things hold together: it has
    been assessed, the verdict is not defer, it is approved, its
    estimate is fully allocated, and a confirmed possession
    gives it access. The board names the checks each candidate
    still fails -- unassessed, defer verdict, unapproved,
    funding gap, no access -- so the next action per candidate
    is read off the board instead of reconstructed from five
    registers. Deferred candidates are judged too: deferral
    moves the year, it does not make the candidate ready.
    """
    confirmed_access = {
        link.candidate_reference
        for link in delivery.list_links(store, status="confirmed")
    }
    board_rows: list[values.Report] = []
    for candidate in candidates.list_candidates(store):
        if candidate.status not in candidates.LIVE_STATUSES:
            continue
        checks = {
            "assessed": candidate.latest_verdict is not None,
            "verdict_not_defer": candidate.latest_verdict not in (None, "defer"),
            "approved": candidate.status == "approved",
            "fully_allocated": candidate.allocated_cents
            >= candidate.estimated_cost_cents,
            "access_confirmed": candidate.reference in confirmed_access,
        }
        failed = [name for name, holds in checks.items() if not holds]
        board_rows.append(
            {
                **candidate.identity_fields(),
                "title": candidate.title,
                "status": candidate.status,
                "target_year": candidate.target_year,
                "checks": checks,
                "failed_checks": failed,
                "ready": not failed,
                "readiness_percent": (len(checks) - len(failed)) * 100 // len(checks),
            }
        )
    board_rows.sort(
        key=lambda row: (
            -int(str(row["readiness_percent"])),
            int(str(row["target_year"])),
            str(row["candidate"]),
        )
    )
    return {
        "live_candidates": len(board_rows),
        "ready_candidates": sum(1 for row in board_rows if row["ready"]),
        "candidates": board_rows,
        "partial": any(not row["ready"] for row in board_rows),
    }

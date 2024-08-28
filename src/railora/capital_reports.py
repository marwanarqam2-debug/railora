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
from railora.store import Store


def _age_years_tenths(base: date, on_day: date) -> int:
    return max(0, (on_day - base).days * 10 // 365)


def age_profile(store: Store, *, on_date: str) -> values.Report:
    """The estate's age and condition, register by register."""
    day = values.on_day(on_date)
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
        expiring = [a for a in group if day <= a.life_expires_on <= day + timedelta(days=1825)]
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
                "inspection_overdue": sum(1 for a in group if a.next_inspection_due_on < day),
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
        "on_date": day.isoformat(),
        "assets": len(live),
        "by_kind": kind_rows,
        "past_life_assets": sum(int(str(row["past_life"])) for row in kind_rows),
        "past_life_renewal_cost_cents": past_cost,
        "past_life_renewal_cost": values.format_money(past_cost),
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


def derived_candidates(store: Store, *, on_date: str, horizon_years: int = 5) -> values.Report:
    """Renewals the evidence asks for, none yet proposed, worst first."""
    day = values.on_day(on_date)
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
        evidence_points = (
            candidates.CONDITION_POINTS[asset.condition_grade]
            + scoring.age_points(asset, day)
            + scoring.defect_points(store, asset, day)
        )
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
        "on_date": day.isoformat(),
        "horizon_years": horizon,
        "candidate_count": len(rows),
        "estimated_cost_cents": total,
        "estimated_cost": values.format_money(total),
        "candidates": rows,
        "partial": bool(rows),
    }


def deferred_risk(store: Store, *, on_date: str) -> values.Report:
    """What slipped renewals accepted: risk points, years, money."""
    day = values.on_day(on_date)
    deferrals = candidates.list_deferrals(store)
    deferred = candidates.list_candidates(store, status="deferred")
    rows: list[values.Report] = []
    for candidate in deferred:
        own = [d for d in deferrals if d.candidate_reference == candidate.reference]
        asset = assets.get_asset(store, candidate.asset_code)
        rows.append(
            {
                "candidate": candidate.reference,
                "asset_code": candidate.asset_code,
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
        "on_date": day.isoformat(),
        "deferred_candidates": len(rows),
        "total_risk_points": total_risk,
        "deferred_cost_cents": total_cost,
        "deferred_cost": values.format_money(total_cost),
        "candidates": rows,
        "partial": bool(rows),
    }


def funding_board(store: Store, *, on_date: str) -> values.Report:
    """Budgets against confirmed money and allocations, every year."""
    day = values.on_day(on_date)
    years = capital.list_years(store)
    rows = [year.to_dict() for year in years]
    expiring = [
        tranche.to_dict()
        for tranche in funding.list_tranches(store)
        if tranche.status in ("pledged", "confirmed")
        and tranche.expires_on is not None
        and day.isoformat() <= tranche.expires_on <= (day + timedelta(days=365)).isoformat()
    ]
    budget = sum(year.budget_cents for year in years)
    allocated = sum(year.allocated_cents for year in years)
    funded = sum(year.funded_cents for year in years)
    return {
        "on_date": day.isoformat(),
        "years": rows,
        "budget_cents": budget,
        "budget": values.format_money(budget),
        "allocated_cents": allocated,
        "allocated": values.format_money(allocated),
        "funded_cents": funded,
        "funded": values.format_money(funded),
        "funding_gap_cents": allocated - funded,
        "funding_gap": values.format_money(allocated - funded),
        "over_allocated_years": [
            f"{year.programme_code}/{year.year}" for year in years if year.headroom_cents < 0
        ],
        "tranches_expiring_365d": expiring,
        "partial": funded < allocated or any(year.headroom_cents < 0 for year in years),
    }


def spend_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Spend in a window by kind, with candidate overruns named."""
    first, last = values.year_range_text(from_date, to_date)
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
            "candidate": candidate.reference,
            "asset_code": candidate.asset_code,
            "estimated_cost_cents": candidate.estimated_cost_cents,
            "spent_cents": candidate.spent_cents,
            "overrun_cents": candidate.spent_cents - candidate.estimated_cost_cents,
        }
        for candidate in candidates.list_candidates(store)
        if candidate.spent_cents > candidate.estimated_cost_cents
    ]
    total = sum(spend.amount_cents for spend in rows)
    return {
        **values.range_fields(first, last),
        "entries": len(rows),
        "spend_cents": total,
        "spend": values.format_money(total),
        "by_kind_cents": by_kind,
        "approved_cents": sum(spend.amount_cents for spend in rows if spend.status == "approved"),
        "overruns": overruns,
        "partial": bool(overruns),
    }


def whole_life_board(
    store: Store, *, discount_rate_bp: int = capital.DEFAULT_DISCOUNT_RATE_BP
) -> values.Report:
    """Profiled assets ranked by what renewing saves over standing still."""
    rows = [
        lifecycle.whole_life_cost(store, profile.asset_code, discount_rate_bp=discount_rate_bp)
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

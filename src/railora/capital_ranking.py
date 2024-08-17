"""Capital ranking and renewal wave: who first, and when due.

Split from :mod:`railora.capital_reports` at the seam between
estate boards and funding-round judgement; names are re-exported
from capital_reports so existing callers keep one import.
"""

from __future__ import annotations

from datetime import date

from railora import assets, values
from railora import capital_candidates as candidates
from railora import capital_scoring as scoring
from railora.records import money_fields
from railora.store import Store


@values.dated_report
def ranking(
    store: Store, *, programme_code: str | None = None, day: date
) -> values.Report:
    """Live candidates ranked for a funding round, best score first.

    Assessed candidates rank by their frozen total; unassessed
    ones sink below them ordered by live evidence points, so a
    round sees both who wins and who has not been scored yet.
    The funding gap beside each name is what the round must find.
    """
    live = [
        candidate
        for candidate in candidates.list_candidates(
            store, programme_code=programme_code
        )
        if candidate.status in candidates.LIVE_STATUSES
    ]
    rows: list[values.Report] = []
    for candidate in live:
        asset = assets.get_asset(store, candidate.asset_code)
        evidence = scoring.evidence_points(store, asset, day)
        rows.append(
            {
                **candidate.identity_fields(),
                "title": candidate.title,
                "status": candidate.status,
                "target_year": candidate.target_year,
                "total_points": candidate.latest_total_points,
                "verdict": candidate.latest_verdict,
                "evidence_points": evidence,
                **money_fields(
                    estimated_cost=candidate.estimated_cost_cents,
                    allocated=candidate.allocated_cents,
                    funding_gap=(
                        candidate.estimated_cost_cents - candidate.allocated_cents
                    ),
                ),
            }
        )
    rows.sort(
        key=lambda row: (
            row["total_points"] is None,
            -int(str(row["total_points"] or 0)),
            -int(str(row["evidence_points"])),
            str(row["candidate"]),
        )
    )
    for position, row in enumerate(rows, 1):
        row["rank"] = position
    gap = sum(int(str(row["funding_gap_cents"])) for row in rows)
    return {
        "programme_code": programme_code,
        "live_candidates": len(rows),
        "unassessed": sum(1 for row in rows if row["total_points"] is None),
        **money_fields(total_funding_gap=gap),
        "candidates": rows,
        "partial": any(row["total_points"] is None for row in rows),
    }


@values.dated_report
def renewal_wave(store: Store, *, day: date, horizon_years: int = 10) -> values.Report:
    """When the estate falls due, year by year, and what is uncovered.

    Every live asset lands in the year its expected life expires
    (assets already past life gather in the first bucket, marked
    overdue). Beside each year's renewal bill sits how much of it
    a live candidate already covers, so a programme can see the
    wave coming and the part of it nobody has proposed yet. The
    peak year is the one the funding conversation starts from.
    """
    horizon = values.int_range(horizon_years, "horizon_years", 1, 31)
    covered_assets = {
        candidate.asset_code
        for candidate in candidates.list_candidates(store)
        if candidate.status in candidates.LIVE_STATUSES
    }
    buckets: dict[int, list[assets.Asset]] = {}
    beyond = 0
    for asset in assets.list_assets(store, status="active"):
        expiry_year = asset.life_expires_on.year
        if expiry_year > day.year + horizon:
            beyond += 1
            continue
        buckets.setdefault(max(expiry_year, day.year), []).append(asset)
    rows: list[values.Report] = []
    for year in sorted(buckets):
        group = buckets[year]
        bill = sum(asset.renewal_cost_cents for asset in group)
        covered = sum(
            asset.renewal_cost_cents for asset in group if asset.code in covered_assets
        )
        rows.append(
            {
                "year": year,
                "overdue": year == day.year
                and any(asset.life_expires_on < day for asset in group),
                "assets": len(group),
                "poor_or_critical": sum(
                    1
                    for asset in group
                    if asset.condition_grade in ("poor", "critical")
                ),
                "with_live_candidate": sum(
                    1 for asset in group if asset.code in covered_assets
                ),
                **money_fields(
                    renewal_bill=bill,
                    covered=covered,
                    uncovered=bill - covered,
                ),
            }
        )
    peak = max(rows, key=lambda row: int(str(row["renewal_bill_cents"])), default=None)
    total_bill = sum(int(str(row["renewal_bill_cents"])) for row in rows)
    total_uncovered = sum(int(str(row["uncovered_cents"])) for row in rows)
    return {
        "horizon_years": horizon,
        "years": rows,
        "peak_year": peak["year"] if peak else None,
        "assets_beyond_horizon": beyond,
        **money_fields(total_bill=total_bill, total_uncovered=total_uncovered),
        "partial": total_uncovered > 0,
    }

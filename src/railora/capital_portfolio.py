"""Capital portfolio judgement: bundles, concentration, scenarios.

Ranking judges candidates one by one and the funding plan walks
them against year money; neither asks how the live portfolio
behaves as a whole. This module does. Bundling finds renewals
that share a section and a target year, where one possession can
give access to several jobs and the access cost is paid once.
Concentration measures how much of the live money sits in one
candidate, one reason or one year, because a portfolio whose
largest job is half its value fails differently from a spread
one. The scenario walk reruns the funding plan with every year
budget scaled, so a planner can state what a ten percent cut
actually defers instead of arguing from totals.

Every figure derives from the live registers at read time.
Nothing here writes: bundling is advice a planner may act on by
linking possessions, and a scenario is a question, not a budget.
"""

from __future__ import annotations

from datetime import date

from railora import assets, capital, values
from railora import capital_candidates as candidates
from railora import capital_delivery as delivery
from railora import capital_reports as reports
from railora.records import money_fields
from railora.store import Store

# Sharing one possession across bundled renewals saves the access,
# isolation and supervision slice of every job after the first.
# Eight percent of the smaller estimates is the stated planning
# allowance; it is advice in the report, never money allocated.
BUNDLE_SAVING_BP = 800
# A candidate carrying at least this share of live money makes
# the portfolio concentrated enough to name in the report.
CONCENTRATION_SHARE_BP = 2500
# Scenario budgets may scale from nothing to double; beyond that
# the question stops being a scenario and becomes a new programme.
MAX_SCENARIO_SCALE_BP = 20000


def _live(store: Store) -> list[candidates.Candidate]:
    return [
        candidate
        for candidate in candidates.list_candidates(store)
        if candidate.status in candidates.LIVE_STATUSES
    ]


def _section_of(store: Store, candidate: candidates.Candidate) -> str | None:
    return assets.get_asset(store, candidate.asset_code).section


@values.dated_report
def bundle_board(store: Store, *, _day: date) -> values.Report:
    """Renewals that could share one possession, section by section.

    Live candidates group by the section their asset sits on and
    the year they target. A group of two or more is a bundle:
    one possession closing that section in that year gives every
    job in it access, so the access slice of each estimate after
    the largest is money the railway need not spend twice. The
    saving is stated at the bundle allowance and never allocated;
    candidates whose asset has no section, and lone candidates,
    are counted unbundled so the board accounts for every live
    renewal exactly once.
    """
    groups: dict[tuple[str, int], list[candidates.Candidate]] = {}
    unbundled: list[candidates.Candidate] = []
    for candidate in _live(store):
        section = _section_of(store, candidate)
        if section is None:
            unbundled.append(candidate)
        else:
            groups.setdefault((section, candidate.target_year), []).append(candidate)
    bundle_rows: list[values.Report] = []
    saving_total = 0
    bundled_count = 0
    for (section, year), members in sorted(groups.items()):
        group = sorted(members, key=lambda candidate: candidate.asset_code)
        if len(group) < 2:
            unbundled.extend(group)
            continue
        estimates = sorted(
            (candidate.estimated_cost_cents for candidate in group), reverse=True
        )
        smaller = sum(estimates[1:])
        saving = (smaller * BUNDLE_SAVING_BP + 5000) // 10000
        saving_total += saving
        bundled_count += len(group)
        bundle_rows.append(
            {
                "section": section,
                "target_year": year,
                "candidates": [candidate.reference for candidate in group],
                "asset_codes": [candidate.asset_code for candidate in group],
                "approved": sum(
                    1 for candidate in group if candidate.status == "approved"
                ),
                **money_fields(
                    combined_estimate=sum(estimates),
                    shared_access_saving=saving,
                    bundled_cost=sum(estimates) - saving,
                ),
            }
        )
    bundle_rows.sort(key=lambda row: -int(str(row["shared_access_saving_cents"])))
    return {
        "live_candidates": bundled_count + len(unbundled),
        "bundles": bundle_rows,
        "bundled_candidates": bundled_count,
        "unbundled_candidates": len(unbundled),
        "saving_allowance_bp": BUNDLE_SAVING_BP,
        **money_fields(total_saving=saving_total),
        "partial": bool(unbundled),
    }


def _share_bp(part: int, whole: int) -> int:
    return (part * 10000 + whole // 2) // whole if whole else 0


def _concentration_rows(
    live: list[candidates.Candidate], key: str
) -> list[values.Report]:
    total = sum(candidate.estimated_cost_cents for candidate in live)
    grouped: dict[str, list[candidates.Candidate]] = {}
    for candidate in live:
        grouped.setdefault(str(getattr(candidate, key)), []).append(candidate)
    rows: list[values.Report] = []
    for name, group in grouped.items():
        money = sum(candidate.estimated_cost_cents for candidate in group)
        rows.append(
            {
                key: name,
                "candidates": len(group),
                "share_bp": _share_bp(money, total),
                **money_fields(estimate=money),
            }
        )
    rows.sort(key=lambda row: -int(str(row["share_bp"])))
    return rows


@values.dated_report
def concentration_board(store: Store, *, _day: date) -> values.Report:
    """How much live money one candidate, reason or year carries.

    Shares are basis points of the live estimate total. The
    Herfindahl figure sums squared candidate shares on the usual
    0-to-10000 scale, so a portfolio of equals scores low and a
    single dominant renewal scores near the top. The board is
    partial when the largest candidate alone reaches the stated
    concentration share: that job slipping or overrunning is a
    portfolio event, not a candidate event, and the report says
    so in those words.
    """
    live = _live(store)
    total = sum(candidate.estimated_cost_cents for candidate in live)
    largest = max(
        live, key=lambda candidate: candidate.estimated_cost_cents, default=None
    )
    largest_share = _share_bp(largest.estimated_cost_cents, total) if largest else 0
    herfindahl = (
        sum(_share_bp(candidate.estimated_cost_cents, total) ** 2 for candidate in live)
        // 10000
        if total
        else 0
    )
    return {
        "live_candidates": len(live),
        **money_fields(live_estimate=total),
        "largest_candidate": largest.reference if largest else None,
        "largest_asset": largest.asset_code if largest else None,
        "largest_share_bp": largest_share,
        "concentration_share_bp": CONCENTRATION_SHARE_BP,
        "herfindahl": herfindahl,
        "by_reason": _concentration_rows(live, "reason"),
        "by_target_year": _concentration_rows(live, "target_year"),
        "by_status": _concentration_rows(live, "status"),
        "partial": largest_share >= CONCENTRATION_SHARE_BP,
    }


@values.dated_report
def scenario_plan(
    store: Store, programme_code: str, *, _day: date, scale_bp: int = 10000
) -> values.Report:
    """The funding plan rerun with every year budget scaled.

    Each programme year's allocatable money -- budget net of
    contingency, less what is already allocated -- scales by the
    stated basis points, and approved candidates walk in score
    order exactly as the funding plan walks them. The answer
    names who the scaled money still funds and who it defers,
    with the shortfall each deferred candidate carries, so a cut
    is argued candidate by candidate. Scaling writes nothing;
    the budgets on the register are untouched however the
    scenario answers.
    """
    scale = values.int_range(scale_bp, "scale_bp", 0, MAX_SCENARIO_SCALE_BP)
    programme = capital.get_programme(store, programme_code)
    headroom = {
        year.year: (year.headroom_cents * scale + 5000) // 10000
        if year.headroom_cents > 0
        else year.headroom_cents
        for year in capital.list_years(store, programme_code=programme.code)
    }
    walked, shortfall_total, _remaining = reports.funding_walk(
        store, programme.code, headroom
    )
    rows = [
        {
            **{
                k: v
                for k, v in row.items()
                if k not in ("funded", "covered", "covered_cents")
            },
            "funded_in_scenario": row["funded"],
            "covered_by_scenario": row["covered"],
            "covered_by_scenario_cents": row["covered_cents"],
        }
        for row in walked
    ]
    return {
        "programme": programme.code,
        "scale_bp": scale,
        "approved_candidates": len(rows),
        "funded_in_scenario": sum(1 for row in rows if row["funded_in_scenario"]),
        "deferred_by_scenario": sum(1 for row in rows if not row["funded_in_scenario"]),
        **money_fields(total_shortfall=shortfall_total),
        "candidates": rows,
        "partial": shortfall_total > 0,
    }


@values.dated_report
def access_board(store: Store, *, _day: date) -> values.Report:
    """Possession access across the live portfolio, year by year.

    Readiness judges access candidate by candidate; this board
    judges whether the access exists at the scale the target
    years demand. Each target year counts its live candidates,
    how many hold a confirmed possession link, how many hold
    only a planned one and how many hold none, beside the money
    still waiting for access. A year where approved money has no
    confirmed access is partial in the plain sense: the plan
    spends money the railway has not yet made room to spend.
    """
    confirmed = {
        link.candidate_reference
        for link in delivery.list_links(store, status="confirmed")
    }
    planned = {
        link.candidate_reference
        for link in delivery.list_links(store, status="planned")
    }
    by_year: dict[int, list[candidates.Candidate]] = {}
    for candidate in _live(store):
        by_year.setdefault(candidate.target_year, []).append(candidate)
    rows: list[values.Report] = []
    waiting_total = 0
    for year in sorted(by_year):
        group = by_year[year]
        with_access = [c for c in group if c.reference in confirmed]
        planned_only = [
            c for c in group if c.reference in planned and c.reference not in confirmed
        ]
        without = [
            c
            for c in group
            if c.reference not in confirmed and c.reference not in planned
        ]
        waiting = sum(
            candidate.estimated_cost_cents
            for candidate in group
            if candidate.status == "approved" and candidate.reference not in confirmed
        )
        waiting_total += waiting
        rows.append(
            {
                "target_year": year,
                "live_candidates": len(group),
                "access_confirmed": len(with_access),
                "access_planned_only": len(planned_only),
                "access_missing": len(without),
                "access_percent": len(with_access) * 100 // len(group),
                **money_fields(approved_waiting_for_access=waiting),
            }
        )
    return {
        "years": rows,
        **money_fields(approved_waiting_for_access=waiting_total),
        "partial": waiting_total > 0,
    }

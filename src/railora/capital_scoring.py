"""Candidate scoring: evidence points, verdicts and assessments.

Scoring is evidence, not opinion. An assessment reads the asset's
condition grade, the share of its expected life already consumed
and its open work orders and overdue inspection, sets them beside
the candidate's own judged points and its benefit-cost ratio
discounted at the programme rate, and freezes the total with a
verdict -- fund, consider or defer. Assessments are append-only,
so a later rescore never rewrites what a funding round saw.
Candidates themselves live in :mod:`railora.capital_candidates`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import assets, capital, records, values
from railora import capital_candidates as candidates
from railora.errors import StateError
from railora.records import insert_register, store_filter
from railora.store import Store


def age_points(asset: assets.Asset, on_day: date) -> int:
    """Share of expected life consumed, 0-100; past life is 100."""
    total_days = (asset.life_expires_on - asset.life_base_on).days
    if total_days <= 0:
        return 100
    consumed = (on_day - asset.life_base_on).days
    return max(0, min(100, consumed * 100 // total_days))


def defect_points(store: Store, asset: assets.Asset, on_day: date) -> int:
    """Open work orders and an overdue inspection, capped at 100."""
    rows = store.fetchall(
        "SELECT severity, COUNT(*) AS n FROM asset_work_orders "
        "WHERE asset_code = ? AND status IN ('open', 'planned') GROUP BY severity",
        (asset.code,),
    )
    points = sum(
        values.severity_weight(str(row["severity"])) * 10 * int(row["n"])
        for row in rows
    )
    if asset.next_inspection_due_on < on_day:
        points += 25
    return min(100, points)


def evidence_points(store: Store, asset: assets.Asset, on_day: date) -> int:
    """Condition, age and defect evidence for one asset, 0-300.

    The three evidence lines every score, derived candidate and
    ranking reads, stated once so the three answers cannot drift.
    """
    return (
        candidates.CONDITION_POINTS[asset.condition_grade]
        + age_points(asset, on_day)
        + defect_points(store, asset, on_day)
    )


def score_candidate(
    store: Store, candidate: candidates.Candidate, on_day: date
) -> values.Report:
    """A candidate's score from live evidence, nothing stored.

    Condition, age and defect evidence earn up to 100 each, the
    candidate's judged points up to 300, and the discounted
    benefit-cost ratio up to 100 -- a ratio of 2.0 or better earns
    the whole hundred. The verdict bands are stated in the
    standards so a funding round argues about inputs, not bands.
    """
    asset = assets.get_asset(store, candidate.asset_code)
    rate = (
        capital.get_programme(store, candidate.programme_code).discount_rate_bp
        if candidate.programme_code
        else capital.DEFAULT_DISCOUNT_RATE_BP
    )
    horizon = max(1, asset.expected_life_years)
    discounted_benefit = capital.annuity_present_value_cents(
        candidate.annual_benefit_cents, horizon, rate
    )
    ratio_tenths = capital.benefit_cost_tenths(
        discounted_benefit, candidate.estimated_cost_cents
    )
    condition = candidates.CONDITION_POINTS[asset.condition_grade]
    age = age_points(asset, on_day)
    defects = defect_points(store, asset, on_day)
    benefit_points = min(100, ratio_tenths * 5)
    total = condition + age + defects + candidate.judged_points + benefit_points
    verdict = (
        "fund"
        if total >= candidates.FUND_THRESHOLD
        else "consider"
        if total >= candidates.CONSIDER_THRESHOLD
        else "defer"
    )
    return {
        "candidate": candidate.reference,
        "asset_code": candidate.asset_code,
        "assessed_on": on_day.isoformat(),
        "condition_points": condition,
        "age_points": age,
        "defect_points": defects,
        "judged_points": candidate.judged_points,
        "benefit_points": benefit_points,
        "benefit_cost_tenths": ratio_tenths,
        "discounted_benefit_cents": discounted_benefit,
        "discount_rate_bp": rate,
        "appraisal_years": horizon,
        "total_points": total,
        "max_total_points": candidates.MAX_TOTAL_POINTS,
        "verdict": verdict,
        "partial": verdict == "defer",
    }


@dataclass(frozen=True)
class Assessment(records.ReferencedRecord):
    id: int
    reference: str
    candidate_reference: str
    assessed_on: str
    condition_points: int
    age_points: int
    defect_points: int
    benefit_cost_tenths: int
    total_points: int
    verdict: str
    note: str
    assessed_by: str


_ASSESSMENT_SELECT = (
    "SELECT s.id, s.reference, c.reference AS candidate_reference, s.assessed_on, "
    "s.condition_points, s.age_points, s.defect_points, s.benefit_cost_tenths, "
    "s.total_points, s.verdict, s.note, s.assessed_by "
    "FROM candidate_assessments s JOIN renewal_candidates c ON c.id = s.candidate_id "
)
_assessment_from_row = records.row_factory(Assessment)


_candidate_filter = candidates.candidate_id_or_none


list_assessments = records.list_factory(
    _ASSESSMENT_SELECT,
    _assessment_from_row,
    "s.assessed_on DESC, s.id DESC",
    (
        store_filter("candidate_reference", "s.candidate_id", _candidate_filter),
        records.choice_filter(
            "verdict", "s.verdict", candidates.VERDICTS, field="verdict"
        ),
    ),
)


def assess_candidate(
    store: Store,
    actor: str | None,
    reference: str,
    on_date: str,
    *,
    note: str = "",
) -> Assessment:
    """Freeze a candidate's score on a day, append-only."""
    day = values.on_day(on_date)
    stated_note = values.note_text(note)
    with store.mutation(actor) as who:
        candidate = candidates.get_candidate(store, reference)
        if candidate.status not in candidates.LIVE_STATUSES:
            raise StateError(
                f"candidate {candidate.reference} is {candidate.status} and cannot be assessed",
                code="candidate_settled",
            )
        score = score_candidate(store, candidate, day)
        minted = records.new_reference(store, "candidate_assessments", "CAS")
        insert_register(
            store,
            who,
            "candidate_assessments",
            (
                "capital.candidate_assess",
                "renewal_candidate",
                candidate.reference,
                f"{score['total_points']} points, verdict {score['verdict']}",
            ),
            reference=minted,
            candidate_id=candidate.id,
            assessed_on=day.isoformat(),
            condition_points=score["condition_points"],
            age_points=score["age_points"],
            defect_points=score["defect_points"],
            benefit_cost_tenths=score["benefit_cost_tenths"],
            total_points=score["total_points"],
            verdict=score["verdict"],
            note=stated_note,
            stamp=("assessed_by", "created_at"),
        )
    rows = list_assessments(store, candidate_reference=reference)
    return rows[0]


def candidate_detail(store: Store, reference: str, *, on_date: str) -> values.Report:
    """One candidate whole: asset, score, funding, access, spend."""
    candidate = candidates.get_candidate(store, reference)
    day = values.on_day(on_date)
    asset = assets.get_asset(store, candidate.asset_code)
    return {
        **candidate.to_dict(),
        "asset": asset.dated_dict(day),
        "score": score_candidate(store, candidate, day),
        "assessments": [
            row.to_dict()
            for row in list_assessments(store, candidate_reference=candidate.reference)
        ],
        "deferrals": [
            row.to_dict()
            for row in candidates.list_deferrals(
                store, candidate_reference=candidate.reference
            )
        ],
        "allocations": records.dict_rows(
            store,
            "SELECT a.reference, t.reference AS tranche_reference, a.programme_code, "
            "a.year, a.amount_cents, a.status FROM capital_allocations a "
            "JOIN funding_tranches t ON t.id = a.tranche_id "
            "WHERE a.candidate_id = ? ORDER BY a.year, a.reference",
            (candidate.id,),
        ),
        "possession_links": records.dict_rows(
            store,
            "SELECT l.reference, l.possession_id, p.possession_date, p.status AS "
            "possession_status, l.status FROM renewal_possession_links l "
            "JOIN possessions p ON p.id = l.possession_id "
            "WHERE l.candidate_id = ? ORDER BY p.possession_date, l.reference",
            (candidate.id,),
        ),
        "spend": records.dict_rows(
            store,
            "SELECT reference, spent_on, kind, amount_cents, invoice_ref, status "
            "FROM capital_spend WHERE candidate_id = ? ORDER BY spent_on, reference",
            (candidate.id,),
        ),
    }

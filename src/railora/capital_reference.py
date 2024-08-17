"""Capital planning handbook, glossary and standards.

Planners, engineers and finance share words -- programme year,
contingency, tranche, benefit-cost ratio, deferred risk,
whole-life cost -- that must mean one thing when a renewal is
argued over. Each handbook topic states the working method, each
glossary term is pinned to the meaning the code enforces, and
each standard is read back from the domain constants themselves,
so guidance and refusal stay aligned.
"""

from __future__ import annotations

import railora.capital as capital
import railora.capital_candidates as candidates
import railora.capital_delivery as delivery
import railora.capital_funding as funding
import railora.capital_portfolio as portfolio
import railora.reference_table as reference_table
import railora.values as values
from railora.capital_glossary import GLOSSARY as GLOSSARY
from railora.capital_handbook import HANDBOOK as HANDBOOK


def _standards() -> dict[str, values.Report]:
    """Capital limits read back from the domain constants."""
    return {
        "programme_statuses": {
            "standard": "programme lifecycle",
            "value": ", ".join(capital.PROGRAMME_STATUSES),
            "unit": "codes",
            "note": "approval and closure take a second person",
        },
        "default_discount_rate": {
            "standard": "default discount rate",
            "value": capital.DEFAULT_DISCOUNT_RATE_BP,
            "unit": "basis points",
            "note": "a programme may state its own rate",
        },
        "default_contingency": {
            "standard": "default year contingency",
            "value": capital.DEFAULT_CONTINGENCY_BP,
            "unit": "basis points of budget",
            "note": "held back from allocation",
        },
        "tranche_sources": {
            "standard": "funding sources",
            "value": ", ".join(funding.TRANCHE_SOURCES),
            "unit": "codes",
            "note": "only confirmed tranches allocate",
        },
        "candidate_reasons": {
            "standard": "candidate reasons",
            "value": ", ".join(candidates.CANDIDATE_REASONS),
            "unit": "codes",
            "note": "one live candidate per asset",
        },
        "condition_points": {
            "standard": "condition evidence points",
            "value": ", ".join(
                f"{grade} {points}"
                for grade, points in candidates.CONDITION_POINTS.items()
            ),
            "unit": "points",
            "note": "age and defect evidence earn 100 each beside them",
        },
        "verdict_bands": {
            "standard": "assessment verdict bands",
            "value": f"fund {candidates.FUND_THRESHOLD}+, "
            f"consider {candidates.CONSIDER_THRESHOLD}+, "
            f"of {candidates.MAX_TOTAL_POINTS}",
            "unit": "points",
            "note": "approval refuses a defer verdict",
        },
        "candidate_statuses": {
            "standard": "candidate lifecycle",
            "value": ", ".join(candidates.CANDIDATE_STATUSES),
            "unit": "codes",
            "note": "one live candidate per asset",
        },
        "live_statuses": {
            "standard": "live candidate statuses",
            "value": ", ".join(candidates.LIVE_STATUSES),
            "unit": "codes",
            "note": "ranking, readiness and the wave judge these",
        },
        "tranche_statuses": {
            "standard": "tranche lifecycle",
            "value": ", ".join(funding.TRANCHE_STATUSES),
            "unit": "codes",
            "note": "confirmation is a second person",
        },
        "allocation_statuses": {
            "standard": "allocation lifecycle",
            "value": ", ".join(delivery.ALLOCATION_STATUSES),
            "unit": "codes",
            "note": "release returns money to every envelope",
        },
        "link_statuses": {
            "standard": "possession link lifecycle",
            "value": ", ".join(delivery.LINK_STATUSES),
            "unit": "codes",
            "note": "readiness counts confirmed access only",
        },
        "readiness_checks": {
            "standard": "delivery readiness checks",
            "value": "assessed, verdict_not_defer, approved, fully_allocated, access_confirmed",
            "unit": "checks",
            "note": "all five hold together or the candidate is not ready",
        },
        "wave_horizon": {
            "standard": "renewal wave horizon",
            "value": "1-31 years, default 10",
            "unit": "years",
            "note": "past-life assets gather overdue in the first bucket",
        },
        "forecast_basis": {
            "standard": "spend forecast basis",
            "value": "straight-line burn rate, no seasonality",
            "unit": "basis",
            "note": "an early-warning line, not a promise",
        },
        "bundle_saving": {
            "standard": "shared-access saving allowance",
            "value": portfolio.BUNDLE_SAVING_BP,
            "unit": "basis points of smaller estimates",
            "note": "advice in the bundle board, never allocated money",
        },
        "concentration_share": {
            "standard": "concentration share",
            "value": portfolio.CONCENTRATION_SHARE_BP,
            "unit": "basis points of live money",
            "note": "a largest candidate at this share makes the board partial",
        },
        "scenario_scale": {
            "standard": "scenario budget scale",
            "value": f"0-{portfolio.MAX_SCENARIO_SCALE_BP}",
            "unit": "basis points of year headroom",
            "note": "10000 is the funding plan itself; scaling writes nothing",
        },
        "handbook_topics": {
            "standard": "capital handbook topics",
            "value": len(HANDBOOK),
            "unit": "topics",
            "note": "guidance served from the same constants the domain enforces",
        },
        "glossary_terms": {
            "standard": "capital glossary terms",
            "value": len(GLOSSARY),
            "unit": "terms",
            "note": "each term pinned to the meaning the code enforces",
        },
        "spend_kinds": {
            "standard": "spend kinds",
            "value": ", ".join(delivery.SPEND_KINDS),
            "unit": "codes",
            "note": "approval is a second person; reversal keeps the row",
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())

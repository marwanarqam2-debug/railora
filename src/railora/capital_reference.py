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
import railora.reference_table as reference_table
import railora.values as values

HANDBOOK: dict[str, values.Report] = {
    "opening_a_programme": {
        "title": "Opening a capital programme",
        "guidance": (
            "A programme is a named span of years appraised at one "
            "discount rate. Budget every year first -- each with "
            "its contingency held back in basis points -- then a "
            "second person approves the programme active. A year "
            "allocates only against its budget net of contingency, "
            "so the safety margin cannot be spent by accident."
        ),
        "command": (
            'capital programme-create CP27 --name "Renewals 2027-2031" '
            "--from-year 2027 --to-year 2031 --discount-bp 350"
        ),
    },
    "funding_a_year": {
        "title": "Funding a programme year",
        "guidance": (
            "Money arrives as tranches pledged against a year from "
            "a grant, a loan, operating surplus or reserve. Only a "
            "tranche confirmed by a second person funds "
            "allocations; a tranche holding live allocations can "
            "neither expire nor cancel until they are released."
        ),
        "command": (
            "capital tranche-pledge CP27 --year 2027 --source grant "
            "--amount 4000000.00 --expires 2027-12-31"
        ),
    },
    "proposing_a_candidate": {
        "title": "Proposing a renewal candidate",
        "guidance": (
            "One live candidate per asset, raised for a stated "
            "reason with an estimated cost, an annual benefit and "
            "safety, reliability and capacity points. An unstated "
            "estimate falls back to the asset register's renewal "
            "cost and an unstated target year to the year its "
            "expected life expires. The derived-candidates report "
            "names the renewals the evidence already asks for."
        ),
        "command": (
            "capital candidate-propose RAIL-ALP-BRK --programme CP27 "
            '--title "Renew up line rail" --reason life_expired '
            "--benefit 180000.00 --safety-points 60"
        ),
    },
    "scoring_a_candidate": {
        "title": "Scoring a candidate from evidence",
        "guidance": (
            "An assessment reads condition, life consumed and "
            "open work orders from the asset registers, sets them "
            "beside the judged points and the benefit-cost ratio "
            "discounted at the programme rate, and freezes the "
            "total with a fund, consider or defer verdict. "
            "Assessments are append-only; approval takes a second "
            "person and a verdict that is not defer."
        ),
        "command": "capital candidate-assess REN0123ABCD --on 2022-12-24",
    },
    "allocating_money": {
        "title": "Allocating money to an approved renewal",
        "guidance": (
            "Three envelopes judge every allocation at once: the "
            "tranche cannot fund past its amount, the year cannot "
            "allocate past its budget net of contingency, and the "
            "candidate cannot gather past its estimate. The "
            "refusal names the envelope that binds. Releasing an "
            "allocation returns the money to all three."
        ),
        "command": "capital allocate REN0123ABCD FTR0123ABCD --amount 900000.00",
    },
    "giving_access": {
        "title": "Giving a renewal its possession",
        "guidance": (
            "An approved renewal links the possessions that give "
            "it the line. Where the asset sits on a section, the "
            "possession must close that section; a cancelled "
            "possession gives no access. Links confirm and "
            "complete as the work is planned and done."
        ),
        "command": "capital link-possession REN0123ABCD 42",
    },
    "deferring_a_renewal": {
        "title": "Deferring a renewal and accepting its risk",
        "guidance": (
            "Deferring moves the target year later only with the "
            "risk points accepted stated and a second person "
            "approving. The deferred-risk report sums what "
            "slipped renewals accepted -- points, years and "
            "money -- so a quiet slip is never a free one."
        ),
        "command": (
            "capital candidate-defer REN0123ABCD --to-year 2029 "
            "--on 2022-12-24 --risk-points 45 "
            '--reason "grant reprofiled"'
        ),
    },
    "spending_and_completing": {
        "title": "Spending against a candidate and completing it",
        "guidance": (
            "Spend charges actual money against an approved "
            "candidate by kind, approved by a second person and "
            "reversible without erasing the row; overruns past "
            "the estimate are shown, not refused. Completion "
            "renews the asset itself in the same transaction, so "
            "register and programme never disagree."
        ),
        "command": (
            "capital spend-record REN0123ABCD --on 2027-03-01 "
            "--kind materials --amount 250000.00 --invoice INV-991"
        ),
    },
    "whole_life_cost": {
        "title": "Whole-life cost: renew or stand still",
        "guidance": (
            "A lifecycle profile states what keeping an asset "
            "costs each year -- maintenance, inspection, expected "
            "failure -- beside residual and disposal figures. "
            "The judgement discounts renewing now against "
            "standing still, where the failure line doubles in "
            "poor condition and trebles in critical."
        ),
        "command": "capital whole-life RAIL-ALP-BRK",
    },
    "the_snapshot_contract": {
        "title": "The snapshot data contract",
        "guidance": (
            "The capital snapshot is data other people build on, "
            "so its shape is a contract: every register names its "
            "fields and JSON types, the snapshot is validated "
            "before it leaves, and the same contract renders as "
            "JSON Schema for consumers validating on their side."
        ),
        "command": "capital contract-check",
    },
}

GLOSSARY: dict[str, values.Report] = {
    "capital_programme": {
        "term": "capital programme",
        "definition": (
            "A named span of years, appraised at one discount "
            "rate, inside which renewals are budgeted, funded "
            "and delivered."
        ),
    },
    "programme_year": {
        "term": "programme year",
        "definition": (
            "One year of a programme with its own budget and "
            "contingency; allocations judge against the budget "
            "net of contingency."
        ),
    },
    "contingency": {
        "term": "contingency",
        "definition": (
            "The slice of a year budget, stated in basis points, "
            "held back from allocation as the year's safety margin."
        ),
    },
    "funding_tranche": {
        "term": "funding tranche",
        "definition": (
            "Money pledged against one programme year from one "
            "source; only a confirmed tranche funds allocations."
        ),
    },
    "renewal_candidate": {
        "term": "renewal candidate",
        "definition": (
            "One proposed renewal of one asset, with estimated "
            "cost, annual benefit, judged points and a target year."
        ),
    },
    "benefit_cost_ratio": {
        "term": "benefit-cost ratio",
        "definition": (
            "Discounted benefit over estimated cost, stated in "
            "exact tenths; 20 tenths is a ratio of 2.0."
        ),
    },
    "assessment": {
        "term": "candidate assessment",
        "definition": (
            "A frozen score on a day: condition, age and defect "
            "evidence beside judged points and benefit-cost, "
            "with a fund, consider or defer verdict."
        ),
    },
    "allocation": {
        "term": "capital allocation",
        "definition": (
            "Confirmed tranche money tied to an approved "
            "candidate, judged against tranche, year and "
            "estimate envelopes at once."
        ),
    },
    "deferred_risk": {
        "term": "deferred risk",
        "definition": (
            "The risk points accepted when a renewal's target "
            "year moves later, approved by a second person and "
            "summed across every slipped candidate."
        ),
    },
    "whole_life_cost": {
        "term": "whole-life cost",
        "definition": (
            "Renewal estimate plus discounted annual keeping "
            "costs, less residual, plus disposal -- judged "
            "against standing still at condition-grown failure cost."
        ),
    },
    "age_profile": {
        "term": "age profile",
        "definition": (
            "The estate by register and kind: life consumed, "
            "past-life and expiring counts, condition and the "
            "renewal money each band carries."
        ),
    },
    "derived_candidate": {
        "term": "derived candidate",
        "definition": (
            "A renewal the evidence already asks for -- past "
            "life, poor condition, critical work, overdue "
            "inspection -- with no live candidate yet proposed."
        ),
    },
    "discount_rate": {
        "term": "discount rate",
        "definition": (
            "The programme's appraisal rate in basis points; "
            "future benefit and cost are discounted to today "
            "at exactly this rate."
        ),
    },
    "data_contract": {
        "term": "snapshot data contract",
        "definition": (
            "The declared fields and JSON types of every "
            "capital register in the snapshot, validated before "
            "export and published as JSON Schema."
        ),
    },
}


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
                f"{grade} {points}" for grade, points in candidates.CONDITION_POINTS.items()
            ),
            "unit": "points",
            "note": "age and defect evidence earn 100 each beside them",
        },
        "verdict_bands": {
            "standard": "assessment verdict bands",
            "value": (
                f"fund {candidates.FUND_THRESHOLD}+, "
                f"consider {candidates.CONSIDER_THRESHOLD}+, "
                f"of {candidates.MAX_TOTAL_POINTS}"
            ),
            "unit": "points",
            "note": "approval refuses a defer verdict",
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

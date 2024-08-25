"""Capital planning glossary: terms as the code enforces them.

Split from :mod:`railora.capital_reference` beside the handbook;
each term is pinned to the meaning refusals and boards use.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

GLOSSARY: dict[str, values.Report] = reference_table.glossary_table(
    {
        "capital_programme": (
            "capital programme",
            (
                "A named span of years, appraised at one discount rate, inside which "
                "renewals are budgeted, funded and delivered."
            ),
        ),
        "programme_year": (
            "programme year",
            (
                "One year of a programme with its own budget and contingency; allocations "
                "judge against the budget net of contingency."
            ),
        ),
        "contingency": (
            "contingency",
            (
                "The slice of a year budget, stated in basis points, held back from "
                "allocation as the year's safety margin."
            ),
        ),
        "funding_tranche": (
            "funding tranche",
            (
                "Money pledged against one programme year from one source; only a "
                "confirmed tranche funds allocations."
            ),
        ),
        "renewal_candidate": (
            "renewal candidate",
            (
                "One proposed renewal of one asset, with estimated cost, annual benefit, "
                "judged points and a target year."
            ),
        ),
        "benefit_cost_ratio": (
            "benefit-cost ratio",
            (
                "Discounted benefit over estimated cost, stated in exact tenths; 20 "
                "tenths is a ratio of 2.0."
            ),
        ),
        "assessment": (
            "candidate assessment",
            (
                "A frozen score on a day: condition, age and defect evidence beside "
                "judged points and benefit-cost, with a fund, consider or defer verdict."
            ),
        ),
        "allocation": (
            "capital allocation",
            (
                "Confirmed tranche money tied to an approved candidate, judged against "
                "tranche, year and estimate envelopes at once."
            ),
        ),
        "deferred_risk": (
            "deferred risk",
            (
                "The risk points accepted when a renewal's target year moves later, "
                "approved by a second person and summed across every slipped candidate."
            ),
        ),
        "whole_life_cost": (
            "whole-life cost",
            (
                "Renewal estimate plus discounted annual keeping costs, less residual, "
                "plus disposal -- judged against standing still at condition-grown "
                "failure cost."
            ),
        ),
        "age_profile": (
            "age profile",
            (
                "The estate by register and kind: life consumed, past-life and expiring "
                "counts, condition and the renewal money each band carries."
            ),
        ),
        "derived_candidate": (
            "derived candidate",
            (
                "A renewal the evidence already asks for -- past life, poor condition, "
                "critical work, overdue inspection -- with no live candidate yet "
                "proposed."
            ),
        ),
        "discount_rate": (
            "discount rate",
            (
                "The programme's appraisal rate in basis points; future benefit and cost "
                "are discounted to today at exactly this rate."
            ),
        ),
        "renewal_wave": (
            "renewal wave",
            (
                "Live assets bucketed by life-expiry year, each year's renewal bill split "
                "between money a live candidate covers and money still uncovered."
            ),
        ),
        "reprofiling": (
            "reprofiling",
            (
                "Moving budget between two planned years of one programme without "
                "changing its total, refused where the giving year has allocated the "
                "money."
            ),
        ),
        "funding_gap": (
            "funding gap",
            (
                "A candidate's estimated cost less its live allocations: the money a "
                "funding round must still find for that renewal."
            ),
        ),
        "renewal_bundle": (
            "renewal bundle",
            (
                "Live candidates sharing a section and a target year, deliverable "
                "under one possession with the access slice of the smaller "
                "estimates saved."
            ),
        ),
        "concentration": (
            "portfolio concentration",
            (
                "The share of live estimate money carried by one candidate, "
                "reason or year, stated in basis points beside a Herfindahl "
                "figure over candidate shares."
            ),
        ),
        "budget_scenario": (
            "budget scenario",
            (
                "The funding plan rerun with every year budget scaled by stated "
                "basis points, naming who the scaled money funds and who it "
                "defers, writing nothing."
            ),
        ),
        "access_board": (
            "access board",
            (
                "Possession access by target year: confirmed, planned-only and "
                "missing links beside the approved money waiting for confirmed "
                "access."
            ),
        ),
        "readiness": (
            "delivery readiness",
            (
                "Five checks holding together -- assessed, verdict not defer, "
                "approved, fully allocated, access confirmed -- before a "
                "candidate counts as ready to deliver."
            ),
        ),
        "funding_plan": (
            "funding plan",
            (
                "Approved candidates walked in score order against each "
                "target year's remaining headroom, shortfalls named exactly "
                "and never reordered away."
            ),
        ),
        "burn_rate": (
            "burn rate",
            (
                "Approved spend divided by the fraction of the year elapsed, "
                "projected straight-line to year end as an early-warning "
                "line, not a promise."
            ),
        ),
        "herfindahl": (
            "Herfindahl figure",
            (
                "Squared candidate shares of live money summed on a 0-to-"
                "10000 scale; a spread portfolio scores low, a dominant "
                "renewal near the top."
            ),
        ),
        "tranche_source": (
            "tranche source",
            (
                "Where tranche money comes from -- grant, loan, operating "
                "surplus or reserve -- stated because expiry, repayment "
                "and flexibility argue differently per source."
            ),
        ),
        "candidate_reason": (
            "candidate reason",
            (
                "Why a renewal is proposed -- life expired, condition, "
                "defect, inspection, obsolescence or safety -- stated at "
                "proposal and judged against the evidence at scoring."
            ),
        ),
        "partial_answer": (
            "partial answer",
            (
                "A complete answer about an incomplete plan -- uncovered "
                "money, a shortfall, a failed readiness check -- reported "
                "with partial exit status and the missing piece named."
            ),
        ),
        "audit_trail": (
            "audit trail",
            (
                "One row per capital act, written in the same transaction "
                "under its actor; boards write nothing, so only acts "
                "appear when money is argued about later."
            ),
        ),
        "second_person": (
            "second person",
            (
                "Approval, confirmation, deferral and spend approval by "
                "someone other than the recorded creator, judged against "
                "the register rather than memory."
            ),
        ),
        "envelope": (
            "allocation envelope",
            (
                "One of three limits judged at once on every allocation: "
                "tranche money, year headroom net of contingency, and "
                "the candidate estimate."
            ),
        ),
        "allocatable": (
            "allocatable money",
            (
                "A year budget net of its contingency: the only slice "
                "allocations may tie to candidates, so the safety margin "
                "cannot be spent by accident."
            ),
        ),
        "headroom": (
            "year headroom",
            (
                "Allocatable money less live allocations in a programme "
                "year; the funding plan and scenarios walk candidates "
                "against exactly this figure."
            ),
        ),
        "snapshot": (
            "capital snapshot",
            (
                "Every capital register as one contract-validated "
                "document, exported for other systems and judged by "
                "the contract check before it leaves."
            ),
        ),
        "past_life": (
            "past life",
            (
                "An asset whose expected life, counted from installation "
                "or last renewal, has already expired; its renewal cost "
                "is the age profile's headline money."
            ),
        ),
        "live_candidate": (
            "live candidate",
            (
                "A proposed, approved or deferred candidate: the statuses "
                "ranking, readiness, bundles and the wave judge, one per "
                "asset at a time."
            ),
        ),
        "evidence_points": (
            "evidence points",
            (
                "Condition, age and defect points read from the asset "
                "registers at scoring, beside judged points and "
                "benefit-cost, frozen into the assessment total."
            ),
        ),
        "verdict": (
            "assessment verdict",
            (
                "Fund, consider or defer, from the frozen total against "
                "published bands; approval refuses a defer verdict "
                "outright."
            ),
        ),
        "append_only": (
            "append-only",
            (
                "Assessments, deferrals and spend reversals keep their "
                "rows; correction is a new row, so history replays from "
                "the register alone."
            ),
        ),
        "possession_link": (
            "possession link",
            (
                "An approved candidate tied to a possession on its own "
                "section; confirmed links are the access readiness "
                "counts, planned links are visible intent."
            ),
        ),
        "target_year": (
            "target year",
            (
                "The programme year a candidate aims to deliver in; "
                "deferral moves it later with risk stated, and the "
                "funding plan walks money by this year."
            ),
        ),
        "payback": (
            "payback",
            (
                "Years of annual benefit needed to repay the renewal "
                "estimate, stated in tenths beside the benefit-cost "
                "ratio at scoring."
            ),
        ),
        "overrun": (
            "overrun",
            (
                "Approved spend past the candidate estimate, shown by "
                "the spend report rather than refused, because actual "
                "money is a fact the plan must absorb."
            ),
        ),
        "variance": (
            "variance",
            (
                "Estimate against actual, allocation against envelope, "
                "forecast against allocatable: the difference stated "
                "beside both figures, never merged away."
            ),
        ),
        "digest": (
            "capital digest",
            (
                "One period's whole capital story with an attention "
                "list: unassessed candidates, approved renewals "
                "without funding, target years already passed."
            ),
        ),
        "standard": (
            "capital standard",
            (
                "An enforced limit read back from the domain constant "
                "that enforces it, with value, unit and reason in the "
                "words a refusal uses."
            ),
        ),
        "trend": (
            "capital trend",
            (
                "Monthly assessments, deferrals, risk accepted, "
                "allocations and spend over a window, so a quarter "
                "reads as a pattern."
            ),
        ),
        "handbook": (
            "capital handbook",
            (
                "Working method per topic, served whole, by topic or "
                "by search, with the command that acts on it stated "
                "beside the guidance."
            ),
        ),
        "data_contract": (
            "snapshot data contract",
            (
                "The declared fields and JSON types of every capital register in the "
                "snapshot, validated before export and published as JSON Schema."
            ),
        ),
    }
)

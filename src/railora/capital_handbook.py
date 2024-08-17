"""Capital planning handbook: working method per topic.

Split from :mod:`railora.capital_reference` at the seam between
guidance text and the standards read back from domain constants;
the reference module serves this table whole, by topic or by search.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values
from railora.capital_handbook_more import MORE_TOPICS

_BASE: dict[str, values.Report] = reference_table.handbook_table(
    {
        "opening_a_programme": (
            "Opening a capital programme",
            (
                "A programme is a named span of years appraised at one discount rate. "
                "Budget every year first -- each with its contingency held back in basis "
                "points -- then a second person approves the programme active. A year "
                "allocates only against its budget net of contingency, so the safety "
                "margin cannot be spent by accident."
            ),
            (
                'capital programme-create CP27 --name "Renewals 2027-2031" --from-year '
                "2027 --to-year 2031 --discount-bp 350"
            ),
        ),
        "funding_a_year": (
            "Funding a programme year",
            (
                "Money arrives as tranches pledged against a year from a grant, a loan, "
                "operating surplus or reserve. Only a tranche confirmed by a second "
                "person funds allocations; a tranche holding live allocations can neither "
                "expire nor cancel until they are released."
            ),
            (
                "capital tranche-pledge CP27 --year 2027 --source grant --amount "
                "4000000.00 --expires 2027-12-31"
            ),
        ),
        "proposing_a_candidate": (
            "Proposing a renewal candidate",
            (
                "One live candidate per asset, raised for a stated reason with an "
                "estimated cost, an annual benefit and safety, reliability and capacity "
                "points. An unstated estimate falls back to the asset register's renewal "
                "cost and an unstated target year to the year its expected life expires. "
                "The derived-candidates report names the renewals the evidence already "
                "asks for."
            ),
            (
                'capital candidate-propose RAIL-ALP-BRK --programme CP27 --title "Renew '
                'up line rail" --reason life_expired --benefit 180000.00 --safety-points '
                "60"
            ),
        ),
        "scoring_a_candidate": (
            "Scoring a candidate from evidence",
            (
                "An assessment reads condition, life consumed and open work orders from "
                "the asset registers, sets them beside the judged points and the benefit- "
                "cost ratio discounted at the programme rate, and freezes the total with "
                "a fund, consider or defer verdict. Assessments are append-only; approval "
                "takes a second person and a verdict that is not defer."
            ),
            "capital candidate-assess REN0123ABCD --on 2022-12-24",
        ),
        "allocating_money": (
            "Allocating money to an approved renewal",
            (
                "Three envelopes judge every allocation at once: the tranche cannot fund "
                "past its amount, the year cannot allocate past its budget net of "
                "contingency, and the candidate cannot gather past its estimate. The "
                "refusal names the envelope that binds. Releasing an allocation returns "
                "the money to all three."
            ),
            "capital allocate REN0123ABCD FTR0123ABCD --amount 900000.00",
        ),
        "giving_access": (
            "Giving a renewal its possession",
            (
                "An approved renewal links the possessions that give it the line. Where "
                "the asset sits on a section, the possession must close that section; a "
                "cancelled possession gives no access. Links confirm and complete as the "
                "work is planned and done."
            ),
            "capital link-possession REN0123ABCD 42",
        ),
        "deferring_a_renewal": (
            "Deferring a renewal and accepting its risk",
            (
                "Deferring moves the target year later only with the risk points accepted "
                "stated and a second person approving. The deferred-risk report sums what "
                "slipped renewals accepted -- points, years and money -- so a quiet slip "
                "is never a free one."
            ),
            (
                "capital candidate-defer REN0123ABCD --to-year 2029 --on 2022-12-24 "
                '--risk-points 45 --reason "grant reprofiled"'
            ),
        ),
        "spending_and_completing": (
            "Spending against a candidate and completing it",
            (
                "Spend charges actual money against an approved candidate by kind, "
                "approved by a second person and reversible without erasing the row; "
                "overruns past the estimate are shown, not refused. Completion renews the "
                "asset itself in the same transaction, so register and programme never "
                "disagree."
            ),
            (
                "capital spend-record REN0123ABCD --on 2027-03-01 --kind materials "
                "--amount 250000.00 --invoice INV-991"
            ),
        ),
        "whole_life_cost": (
            "Whole-life cost: renew or stand still",
            (
                "A lifecycle profile states what keeping an asset costs each year -- "
                "maintenance, inspection, expected failure -- beside residual and "
                "disposal figures. The judgement discounts renewing now against standing "
                "still, where the failure line doubles in poor condition and trebles in "
                "critical."
            ),
            "capital whole-life RAIL-ALP-BRK",
        ),
        "reading_the_wave": (
            "Reading the renewal wave",
            (
                "The wave buckets every live asset into the year its expected life "
                "expires, past-life assets gathering overdue in the first bucket. Each "
                "year shows its renewal bill beside the part a live candidate already "
                "covers; the peak year is where the funding conversation starts, and "
                "uncovered money is work nobody has proposed yet."
            ),
            "capital wave --on 2022-12-24",
        ),
        "reprofiling_a_programme": (
            "Reprofiling a programme",
            (
                "When a renewal slips, reprofile moves budget from its year to the year "
                "it slipped to, leaving the programme total unchanged. Both years must "
                "still be planned, and the giving year cannot give away money already "
                "allocated against it; state the reason so the audit row explains the new "
                "shape."
            ),
            "capital reprofile CP27 --from-year 2027 --to-year 2028 --amount 100000",
        ),
        "ranking_a_funding_round": (
            "Ranking a funding round",
            (
                "A funding round ranks live candidates by their frozen assessment total, "
                "unassessed candidates sinking below assessed ones in live-evidence "
                "order. The funding gap beside each name -- estimate less allocations -- "
                "is what the round must find before the candidate can be delivered."
            ),
            "capital ranking --on 2022-12-24 --programme CP27",
        ),
        "bundling_renewals": (
            "Bundling renewals under one possession",
            (
                "Renewals sharing a section and a target year can share the possession "
                "that gives them the line, so the access, isolation and supervision "
                "slice of every estimate after the largest is money the railway need "
                "not spend twice. The bundle board groups live candidates that way "
                "and states the saving at the published allowance; it is advice for "
                "linking possessions, never money allocated, and candidates with no "
                "section or no partner are counted unbundled so every live renewal "
                "is accounted for exactly once."
            ),
            "capital bundles --on 2022-12-24",
        ),
        "reading_concentration": (
            "Reading portfolio concentration",
            (
                "Concentration asks how much of the live money one candidate, one "
                "reason or one target year carries, in basis points of the live "
                "estimate total. The Herfindahl figure sums squared candidate "
                "shares, so a spread portfolio scores low and a single dominant "
                "renewal scores near the top of the scale. When the largest "
                "candidate alone reaches the stated concentration share, that job "
                "slipping or overrunning is a portfolio event rather than a "
                "candidate event, and the board answers partial in those words."
            ),
            "capital concentration --on 2022-12-24",
        ),
        "running_a_scenario": (
            "Running a budget scenario",
            (
                "A scenario reruns the funding plan with every programme year "
                "budget scaled by the stated basis points -- nine thousand for a "
                "ten percent cut, twelve thousand for a fifth more money. "
                "Approved candidates walk in score order exactly as the plan "
                "walks them, and the answer names who the scaled money still "
                "funds and who it defers, with the shortfall each deferred "
                "candidate carries. Scaling writes nothing: the budgets on the "
                "register are untouched however the scenario answers, so the "
                "question can be asked in the meeting without moving money."
            ),
            "capital scenario CP27 --on 2022-12-24 --scale-bp 9000",
        ),
        "access_at_scale": (
            "Possession access at portfolio scale",
            (
                "Readiness judges access candidate by candidate; the access board "
                "judges whether confirmed possessions exist at the scale each "
                "target year demands. Every year counts its live candidates with "
                "confirmed access, planned-only access and no access at all, "
                "beside the approved money still waiting for a confirmed link. "
                "Approved money with no confirmed access is a plan spending "
                "money the railway has not yet made room to spend, and the "
                "board stays partial until the links confirm."
            ),
            "capital access --on 2022-12-24",
        ),
        "judging_a_funding_round": (
            "Judging a funding round in the room",
            (
                "Argue a round from four boards in order. Ranking states who "
                "deserves money first by frozen assessment total, unassessed "
                "candidates sinking below assessed ones. The funding plan walks "
                "that order against each target year's remaining headroom and "
                "names shortfalls exactly, never quietly reordering the round "
                "to make the sums fit. Readiness then asks whether funded work "
                "can be delivered -- assessed, verdict not defer, approved, "
                "fully allocated, access confirmed -- naming the failed check "
                "per candidate. The access board closes the loop at scale, "
                "beside the approved money still waiting for a possession."
            ),
            "capital funding-plan CP27 --on 2022-12-24",
        ),
        "forecasting_spend": (
            "Forecasting year-end spend",
            (
                "The forecast divides approved spend so far this year by the "
                "fraction of the year elapsed and projects where the programme "
                "lands against the year's allocatable budget net of "
                "contingency. It is deliberately naive -- straight-line burn, "
                "no seasonality -- and says so in its basis, because an "
                "early-warning line argued as a promise misleads the room. "
                "Months of headroom left states how long the remaining "
                "allocatable money lasts at the current monthly rate, which "
                "is the figure a planner acts on first."
            ),
            "capital forecast CP27 --on 2027-06-30",
        ),
        "sensitivity_of_a_verdict": (
            "Sensitivity of a whole-life verdict",
            (
                "A renew-or-stand-still verdict at one discount rate can be "
                "an artefact of the rate. Sensitivity reruns the judgement "
                "across stated rates -- undiscounted, half the programme "
                "rate, the rate itself and double it by default -- and names "
                "whether the cheaper answer flips. A verdict stable across "
                "the rates is argued as settled; a verdict that flips is "
                "argued as marginal, with the rate at which it turns stated "
                "in the rows rather than discovered in committee."
            ),
            "capital sensitivity RAIL-ALP-BRK",
        ),
        "reviewing_deferred_risk": (
            "Reviewing deferred risk",
            (
                "Deferral moves a target year later only with the risk points "
                "accepted stated and a second person approving, so slipped "
                "renewals accumulate a visible price. The deferred-risk "
                "board sums points, years slipped and money across every "
                "deferred candidate, beside the candidates whose target "
                "year has already passed. Review it whenever a year is "
                "balanced by slipping work: the saving in that year is the "
                "risk accepted in the next, and the board keeps the two "
                "figures in the same conversation."
            ),
            "capital deferred-risk --on 2022-12-24",
        ),
        "closing_a_programme": (
            "Closing a capital programme",
            (
                "Closure is a second person's act and refuses while live "
                "candidates remain, because a closed programme with open "
                "renewals would strand their funding history. Complete, "
                "cancel or reject every live candidate first, release "
                "allocations that will never spend, and let expired "
                "tranches expire; then close, and the programme's years, "
                "tranches and spend stay readable as the record of what "
                "the money did. A closed programme refuses new candidates "
                "and reprofiling alike."
            ),
            "capital programme-close CP27 --on 2032-01-15",
        ),
        "expiring_tranches": (
            "Expiring and cancelling tranches",
            (
                "A pledged tranche that will not arrive should expire or "
                "cancel before a funding round counts it. Either act "
                "refuses while live allocations hold the money, so release "
                "allocations first and watch the funding gap reopen on "
                "the candidates that held them. Confirmed money expiring "
                "inside ninety days is a health warning, not a surprise: "
                "the board names it while there is still time to draw, "
                "reprofile or replace it."
            ),
            "capital tranche-expire FTR0123ABCD",
        ),
        "completing_a_renewal": (
            "Completing a renewal",
            (
                "Completion is the act the whole programme exists for, and "
                "it renews the asset in the same transaction: life "
                "restarts from the completion date, condition resets, and "
                "the register and the programme cannot disagree about "
                "whether the renewal happened. Spend approved against the "
                "candidate stays as its cost history, overruns included; "
                "possession links complete as the access is given back. "
                "A completed candidate leaves every live board at once, "
                "which is how the wave's covered money becomes estate."
            ),
            "capital candidate-complete REN0123ABCD --on 2027-03-02",
        ),
    }
)
HANDBOOK = reference_table.merge_shelves(
    _BASE, reference_table.handbook_table(MORE_TOPICS)
)

"""Capital handbook, second half: portfolio and contract topics.

Split from :mod:`railora.capital_handbook` so each guidance
module stays readable; the handbook merges both topic tables.
"""

from __future__ import annotations

MORE_TOPICS: dict[str, tuple[str, str, str]] = {
    "from_evidence_to_funded": (
        "From evidence to a funded renewal",
        (
            "Derived candidates name the asset from evidence; a planner "
            "proposes it against a programme and target year; scoring "
            "freezes condition, age, defect and benefit-cost into a "
            "verdict; approval takes a second person; allocation ties "
            "confirmed tranche money inside three envelopes at once; a "
            "possession link gives it the line on its own section; "
            "spend charges actual money by kind; completion renews the "
            "asset in the same transaction. Every step is audited and "
            "every refusal names its rule, so the argument in the room "
            "and the record afterwards are the same numbers."
        ),
        "capital derived --on 2022-12-24",
    ),
    "health_warnings": (
        "Reading capital health warnings",
        (
            "Warnings are counts with names, each pointing at a board "
            "that explains it: unassessed candidates nobody has scored, "
            "deferred renewals carrying accepted risk, approved "
            "renewals without funding, target years already passed, "
            "pledged tranches expiring inside ninety days, unapproved "
            "spend waiting for a second person, and assets past life "
            "asking the question the domain exists to answer. A warning "
            "clearing is not the goal; a warning understood, owned and "
            "shrinking for a stated reason is."
        ),
        "capital digest --from 2022-01-01 --to 2022-12-31 --on 2022-12-24",
    ),
    "tranche_sources": (
        "Choosing a tranche source",
        (
            "Grant money is cheapest and least flexible, loan money "
            "arrives with repayment the programme does not model, "
            "operating surplus competes with the year that earned it, "
            "and reserve money is the railway's own patience. The "
            "source is stated on the tranche because a funding round "
            "argues differently about money that expires, money that "
            "must be repaid and money that was already ours. "
            "Confirmation by a second person is the moment pledged "
            "money becomes money allocations may tie to candidates."
        ),
        "capital tranches --programme CP27 --status confirmed",
    ),
    "candidate_reasons": (
        "Stating a candidate reason",
        (
            "Life expired, condition, defect, inspection, "
            "obsolescence and safety are different arguments wearing "
            "the same estimate. The reason is stated at proposal "
            "because scoring reads evidence the reason predicts: a "
            "safety candidate with no safety points, or a condition "
            "candidate on a good asset, is a proposal arguing against "
            "itself. Derived candidates state the reason the evidence "
            "gives, so a planner adopting one inherits an argument "
            "that already matches the register."
        ),
        "capital candidates --programme CP27 --reason life_expired",
    ),
    "partial_answers": (
        "Reading partial answers",
        (
            "Boards answer partial when the picture needs action, not "
            "when the code is unsure: a wave with uncovered money, a "
            "ranking with unassessed candidates, a plan with a "
            "shortfall, readiness with a failed check, concentration "
            "with a dominant candidate, access with approved money "
            "waiting, a forecast with no spend yet. Each is a complete "
            "answer about an incomplete plan, and the exit status "
            "says so. Treat partial as information: the payload names "
            "what is missing and prompts the next act."
        ),
        "capital readiness --on 2022-12-24",
    ),
    "audit_trail": (
        "The capital audit trail",
        (
            "Every capital act -- programme approval, tranche "
            "confirmation, assessment, candidate approval, allocation, "
            "possession link, spend approval, deferral, reprofiling, "
            "completion -- writes its audit row in the same "
            "transaction as the change, under the actor who did it. "
            "Second-person rules are judged against the recorded "
            "creator, not against memory. Boards write nothing, so "
            "asking a harder question never appears in the trail; "
            "only acts do, which is what makes the trail worth "
            "reading when money is argued about later."
        ),
        "capital snapshot",
    ),
    "second_person_rules": (
        "Second-person rules",
        (
            "Programme approval, tranche confirmation, candidate "
            "approval, deferral and spend approval each take a second "
            "person, judged against the recorded creator. The rule is "
            "not distrust; it is what makes an approval evidence "
            "rather than assertion when the money is argued about a "
            "year later. Refusals name the segregation rule, and the "
            "audit trail shows both actors, so a round can see who "
            "proposed, who judged and who approved without asking "
            "anyone to remember."
        ),
        "capital candidate-approve REN0123ABCD",
    ),
    "exporting_registers": (
        "Exporting capital registers",
        (
            "One register as CSV serves a spreadsheet; the whole "
            "snapshot serves another system. Both read the same "
            "registers the boards read, in contract shape, so an "
            "exported figure can be traced to a candidate, tranche, "
            "allocation or link that somebody stated. Export before "
            "a funding round to freeze the argument's inputs, and "
            "after it to record what the round decided; the "
            "contract check judges the live snapshot either way, "
            "naming violations by register, row and field."
        ),
        "capital export renewal_candidates",
    ),
    "programme_years": (
        "Programme years and contingency",
        (
            "A year budget is not spendable money until contingency "
            "is held back in basis points; allocations judge against "
            "the allocatable remainder, so the safety margin cannot "
            "be spent by accident. Freezing a year makes it a promise "
            "other people planned against, closing ends it, and "
            "reprofiling moves budget only between planned years. "
            "Restating a budget below money already allocated "
            "refuses, naming the commitments it would strand."
        ),
        "capital years --programme CP27",
    ),
    "spend_kinds": (
        "Charging spend by kind",
        (
            "Design, materials, labour, possession and other are "
            "different cost stories wearing one total. Charging by "
            "kind keeps an overrun legible: materials over estimate "
            "is a price argument, possession over estimate is an "
            "access argument, labour over estimate is a productivity "
            "argument. Approval is a second person, reversal keeps "
            "the row, and the spend report sums by kind beside the "
            "candidates whose estimate the actual money passed."
        ),
        "capital spend-report --from 2027-01-01 --to 2027-12-31",
    ),
    "age_profiles": (
        "Reading the age profile",
        (
            "The age profile reads the whole estate at once: assets by "
            "kind with life consumed and condition, structures with "
            "open defects, feeder stations and electrical sections by "
            "condition, signals by age and inspection. Past-life money "
            "is the headline, expiring money is the warning, and "
            "poor-or-critical counts say whether age or condition "
            "drives the next programme. A programme argued from one "
            "register misses the renewals the other registers are "
            "already asking for."
        ),
        "capital age-profile --on 2022-12-24",
    ),
    "derived_candidates": (
        "Derived candidates and planner judgement",
        (
            "Derived candidates are renewals the evidence already "
            "asks for: past life, poor or critical condition, open "
            "critical work, overdue inspection, expiry inside the "
            "horizon. Nothing is proposed automatically, because "
            "benefit and judged points are a planner's statement, "
            "not a register's. The report's job is narrower and "
            "harder to argue with: refuse to let the evidence go "
            "unread, with the reason and evidence points stated "
            "per asset."
        ),
        "capital derived --on 2022-12-24 --horizon-years 5",
    ),
    "assessments_are_append_only": (
        "Assessments are append-only",
        (
            "Reassessing a candidate freezes a new score beside the "
            "old one; it never rewrites history. Condition improves, "
            "defects close, benefit is restated, and the assessment "
            "trail shows what the round believed when it approved "
            "money. Approval judges the latest verdict, ranking "
            "judges the latest total, and an auditor can replay "
            "every earlier judgement from the register alone."
        ),
        "capital assessments --candidate REN0123ABCD",
    ),
    "possession_links": (
        "Possession links and access",
        (
            "A renewal without access is a budget line, not a plan. "
            "Links tie approved candidates to possessions on their "
            "own section, confirm as access firms up and complete "
            "as work is done. A cancelled possession gives no "
            "access and refuses at link time, not on the night. "
            "Readiness counts confirmed access only, so planned "
            "access is visible without being mistaken for room "
            "to spend."
        ),
        "capital links --status confirmed",
    ),
    "discounting": (
        "Discounting benefit and cost",
        (
            "Future benefit and keeping cost are discounted at the "
            "programme rate, in basis points, over the asset's "
            "expected life. The rate is stated on the programme "
            "because it is a policy choice, not a measurement: a "
            "higher rate favours standing still, a lower rate "
            "favours renewing now. Sensitivity reruns the verdict "
            "across rates so the choice is argued, not hidden "
            "inside a single number."
        ),
        "capital whole-life RAIL-ALP-BRK --discount-bp 350",
    ),
    "estimates_and_actuals": (
        "Estimates, allocations and actuals",
        (
            "The estimate is what a renewal was argued at, the "
            "allocation is money tied to it, and spend is what it "
            "actually cost. Keeping the three separate is what "
            "makes variance legible: allocated past estimate "
            "refuses, spent past estimate shows as an overrun, "
            "and releasing an allocation returns money to tranche, "
            "year and candidate envelopes at once. A single "
            "merged figure would hide which argument changed."
        ),
        "capital spend-report --from 2027-01-01 --to 2027-12-31",
    ),
    "trend_and_digest": (
        "Trend and digest",
        (
            "Trend chunks a window into months -- assessments, "
            "deferrals, risk accepted, allocations, spend -- so a "
            "quarter reads as a pattern instead of three decisions. "
            "Digest gathers one period into an attention list beside "
            "the boards in full. Read trend for direction and digest "
            "for what needs a decision now; neither writes anything, "
            "and both trace back to registers somebody stated."
        ),
        "capital trend --from 2022-01-01 --to 2022-12-31",
    ),
    "standards_and_limits": (
        "Standards and enforced limits",
        (
            "Standards read the enforced constants back out of the "
            "domain: verdict bands, condition points, contingency "
            "and discount defaults, bundle saving, concentration "
            "share, scenario scale. Published and enforced numbers "
            "cannot drift because they are the same numbers. When "
            "a refusal cites a limit, the standard of that name "
            "states its value, unit and reason in the same words."
        ),
        "capital standards --standard verdict_bands",
    ),
    "glossary_and_standards": (
        "Glossary and standards",
        (
            "Words shared by planners, engineers and finance must "
            "mean one thing when a renewal is argued over. The "
            "glossary pins each term to the meaning the code "
            "enforces; standards read limits back from the "
            "constants that enforce them. Search either by word "
            "when a refusal cites a term or limit nobody in the "
            "room can define the same way twice."
        ),
        "capital glossary --search contingency",
    ),
    "the_snapshot_contract": (
        "The snapshot data contract",
        (
            "The capital snapshot is data other people build on, so its shape is a "
            "contract: every register names its fields and JSON types, the snapshot "
            "is validated before it leaves, and the same contract renders as JSON "
            "Schema for consumers validating on their side."
        ),
        "capital contract-check",
    ),
}

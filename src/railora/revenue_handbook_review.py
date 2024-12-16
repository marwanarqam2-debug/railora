"""Revenue handbook, review shelf: the quarterly commercial review.

Yield against forecast, catalogue health, rule spread, corporate
credit, allocation settlement, evasion recovery and member value
read together once a quarter, so each register is judged beside
the money it was meant to move.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

REVIEW_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "quarterly_yield_review": (
            "Reviewing yield for the quarter",
            (
                "Retained revenue per ticket and per available "
                "seat, read against the forecasts published "
                "before the quarter began. A yield gain bought "
                "by losing passengers shows in ticket counts "
                "beside it, so the two figures travel together "
                "into every commercial conversation."
            ),
            "revenue yield --from 2027-01-01 --to 2027-03-31",
        ),
        "quarterly_catalogue_review": (
            "Reviewing catalogue health",
            (
                "Live entries by channel, expiring offers without "
                "successors, entries selling with no pricing "
                "rules or no refund policy. The catalogue board "
                "turns a quarter of small neglects into one "
                "named list, each item with its remedy."
            ),
            "revenue catalogue-board --on 2027-04-01",
        ),
        "quarterly_rule_review": (
            "Reviewing the pricing rule set",
            (
                "Rules by kind, deepest discount and steepest "
                "surcharge, draft rules nobody activated. A set "
                "approved piecemeal is reviewed whole once a "
                "quarter, because passengers meet the compound "
                "effect, not the individual intentions."
            ),
            "revenue rule-board",
        ),
        "quarterly_credit_review": (
            "Reviewing corporate credit",
            (
                "Exposure, ageing against terms, concentration "
                "in the largest account and limits fitted from "
                "actual charging. Credit granted by habit is "
                "replaced by credit argued from history, with "
                "suspended exposure named separately."
            ),
            "revenue corporate-board --on 2027-04-01",
        ),
        "quarterly_settlement_review": (
            "Reviewing allocation settlement",
            (
                "Runs built, approved and settled dated through "
                "the quarter, shares covering today, money paid "
                "per operator from frozen lines. Counterparties "
                "attend with the same figures, because preview "
                "and history showed them all along."
            ),
            "revenue allocation-board --on 2027-04-01",
        ),
        "quarterly_evasion_review": (
            "Reviewing evasion and recovery",
            (
                "Accepted survey rates, estimated leakage and "
                "penalty recovery read as three figures, never "
                "one. Inspection effort for the next quarter is "
                "planned to a target rate priced at the surveyed "
                "average fare, not by anecdote."
            ),
            "revenue inspection-plan --from 2027-01-01 --to 2027-03-31 --target-rate-bp 250",
        ),
        "quarterly_member_review": (
            "Reviewing member value",
            (
                "Tiers, points liability, expiring balances and "
                "live loyalty rules sized to their rewarded "
                "audience. A rule nobody can use and members "
                "nobody rewards are both named, so the offer "
                "estate stays pointed at real travellers."
            ),
            "revenue member-board --on 2027-04-01",
        ),
        "quarterly_mix_review": (
            "Reviewing revenue mix",
            (
                "Tickets, passes, freight, penalties and "
                "corporate charges as shares of one period. "
                "Mix moving toward penalties is enforcement "
                "income replacing fare income, and the review "
                "says so plainly before it becomes a habit."
            ),
            "revenue mix --from 2027-01-01 --to 2027-03-31",
        ),
    }
)

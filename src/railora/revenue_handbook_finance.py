"""Revenue handbook, finance shelf: handing money figures over.

What finance and allocation counterparties receive, how each
figure is derived from the registers, and which refusals protect
the handover -- contract validation, frozen lines, dated
settlement, and exposure stated before it becomes debt.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

FINANCE_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "handing_over_the_snapshot": (
            "Handing over the revenue snapshot",
            (
                "Contract-check first, snapshot second, send third. "
                "The schema travels with the data so consumers "
                "validate on their side against the same contract."
            ),
            "revenue snapshot",
        ),
        "explaining_retained_revenue": (
            "Explaining retained revenue to finance",
            (
                "Sold and used tickets at price plus class change and "
                "exchange fees; refunded tickets at what the policy "
                "kept. Gross sales are stated nowhere in settlement."
            ),
            "revenue yield --from 2027-01-01 --to 2027-01-31",
        ),
        "explaining_refund_exposure": (
            "Explaining refund exposure",
            (
                "Future tickets and refundable money under their "
                "policies: a liability ceiling for the close, "
                "released as travel dates pass."
            ),
            "revenue refund-exposure --on 2027-02-01",
        ),
        "explaining_corporate_receivables": (
            "Explaining corporate receivables",
            (
                "Pending charges age against terms; invoiced charges "
                "follow freight invoices; paid follows the invoice. "
                "Exposure and headroom state credit honestly."
            ),
            "revenue corporate-board --on 2027-02-01",
        ),
        "explaining_allocation_settlement": (
            "Explaining allocation settlement",
            (
                "Preview, build, approve by second person, settle "
                "dated. Frozen lines sum exactly to retained revenue; "
                "the rounding remainder goes to the largest share."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "explaining_forecast_misses": (
            "Explaining forecast misses",
            (
                "Variance, accuracy and claimed confidence by basis. "
                "Calibration across published forecasts separates bad "
                "luck from systematic optimism."
            ),
            "revenue forecast-calibration",
        ),
        "explaining_evasion_leakage": (
            "Explaining evasion leakage",
            (
                "Survey rates price the estimate; inspection counts "
                "and penalty recovery bound it. Leakage is labelled "
                "an estimate wherever it is quoted."
            ),
            "revenue evasion --from 2027-01-01 --to 2027-01-31",
        ),
        "explaining_points_liability": (
            "Explaining points liability",
            (
                "Outstanding points at a cent each plus live "
                "vouchers: travel promised and not yet taken, "
                "expiring points named before they lapse."
            ),
            "revenue member-board --on 2027-02-01",
        ),
        "explaining_advance_cash": (
            "Explaining advance cash",
            (
                "Advance entries take cash weeks before travel; "
                "quota and calendar figures show how much of a "
                "future train is already sold and at what discount."
            ),
            "revenue quota-board --on 2027-02-01",
        ),
        "explaining_discount_depth": (
            "Explaining discount depth",
            (
                "Average discount by channel beside live entries: "
                "what managed pricing gives away, where, and whether "
                "yield answers for it in the same period."
            ),
            "revenue channel-board --on 2027-02-01",
        ),
        "explaining_rule_spread": (
            "Explaining pricing rule spread",
            (
                "Deepest discount and steepest surcharge by kind, "
                "inside floor and ceiling bounds the quote states. "
                "No price moves except by an approved rule."
            ),
            "revenue rule-board",
        ),
        "explaining_concentration_risk": (
            "Explaining concentration risk",
            (
                "Largest account share of exposure and suspended "
                "exposure separated: credit risk concentrated is "
                "credit risk decided, whether or not anyone chose it."
            ),
            "revenue concentration-board",
        ),
        "auditing_a_price": (
            "Auditing one managed price",
            (
                "Leg price, catalogue discount, each rule that fired "
                "with the running price, and any bound applied: a "
                "dynamic price nobody can reproduce is a complaint."
            ),
            "revenue quote ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "auditing_a_refund": (
            "Auditing one refund quote",
            (
                "The governing rung, refund share, retained money "
                "and exchange fee in exact cents, from the frozen "
                "policy the passenger bought against."
            ),
            "revenue refund-quote FLEX --amount 42.00 --hours 30",
        ),
        "auditing_a_settlement_line": (
            "Auditing one settlement line",
            (
                "Operator history traces agreements and settled lines "
                "run by run; the frozen line is the payment record, "
                "not a recomputation."
            ),
            "revenue operator-history HOME",
        ),
        "closing_the_revenue_month": (
            "Closing the revenue month for finance",
            (
                "Mix, yield, trend, digest, allocation preview, "
                "forecast judgement and aged charges gathered once. "
                "The close signs figures the boards showed all month."
            ),
            "revenue digest --from 2027-01-01 --to 2027-01-31 --on 2027-02-01",
        ),
    }
)

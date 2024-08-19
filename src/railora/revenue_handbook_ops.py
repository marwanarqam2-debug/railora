"""Revenue handbook, operations shelf: the desk's recurring routines.

Daily, weekly and monthly revenue work stated as routines --
what to read, in what order, and which act each figure prompts
-- so the managed fare estate is tended on a rhythm rather than
repaired after complaints. Every command named is a leaf of the
``revenue`` group.
"""

from __future__ import annotations

from railora import reference_table, values

OPS_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "daily_revenue_routine": (
            "The daily revenue routine",
            (
                "Start with the digest for yesterday, then quota and "
                "corporate boards: exhausted caps and ageing charges "
                "are today's work. Expiring entries and draft rules "
                "awaiting a second person close the routine."
            ),
            "revenue digest --from 2027-02-01 --to 2027-02-01 --on 2027-02-02",
        ),
        "weekly_rule_review": (
            "The weekly pricing rule review",
            (
                "Read the rule board whole: kinds, spread, drafts. A "
                "rule that never fires is decoration; a rule that "
                "always fires is a fare change nobody approved as one. "
                "Retire or restate both kinds deliberately."
            ),
            "revenue rule-board",
        ),
        "weekly_quota_review": (
            "The weekly quota review",
            (
                "Quotas exhausting before midweek are sized or priced "
                "wrong; quotas never filling cap nothing. Size from "
                "forecast demand at a target utilisation, and price "
                "the spill before raising any cap."
            ),
            "revenue quota-board --on 2027-02-08",
        ),
        "monthly_allocation_settlement": (
            "Monthly allocation settlement",
            (
                "Preview the split, check shares cover the whole "
                "period, build the run, second-person approve, settle "
                "dated. Counterparties trace payment from frozen "
                "lines, never from a restated spreadsheet."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "monthly_forecast_publication": (
            "Monthly forecast publication",
            (
                "Publish before the period, on a named basis, with "
                "confidence claimed honestly. Calibration afterwards "
                "judges the claim; superseding after actuals arrive "
                "is fitting, not forecasting."
            ),
            "revenue forecast-calibration",
        ),
        "corporate_billing_cycle": (
            "The corporate billing cycle",
            (
                "Charges ride the freight invoice of the linked "
                "customer; paid follows the invoice. Ageing pending "
                "charges and concentration are read before statements "
                "go out, not after they are disputed."
            ),
            "revenue corporate-board --on 2027-02-01",
        ),
        "catalogue_expiry_routine": (
            "The catalogue expiry routine",
            (
                "Entries expiring inside thirty days need successors "
                "drafted, pointed at active policies, and activated "
                "by a second person before the old offer lapses and "
                "its channel goes unmanaged."
            ),
            "revenue catalogue-board --on 2027-02-01",
        ),
        "policy_review_routine": (
            "The refund policy review",
            (
                "Read retained curves at the notice hours passengers "
                "actually cancel at. Cliffs softer than the complaint "
                "rate suggests are revenue given away; cliffs harder "
                "are chargebacks being scheduled."
            ),
            "revenue scenario-refund FLEX --amount 42.00 --hours 96,72,48,24,0",
        ),
        "channel_review_routine": (
            "The channel review",
            (
                "Live entries and discount depth by channel. A channel "
                "with no live entry, or discounts far deeper than its "
                "neighbours, is a pricing decision taken by drift."
            ),
            "revenue channel-board --on 2027-02-01",
        ),
        "member_tier_review": (
            "The member tier review",
            (
                "Tiers, points liability and loyalty rules together. "
                "Expiring points are a promise about to lapse; warn "
                "members while the points can still buy travel."
            ),
            "revenue member-board --on 2027-02-01",
        ),
        "pass_pricing_review": (
            "The season pass pricing review",
            (
                "Break-even trips against real weekly rhythms: a pass "
                "nobody reaches break-even on is a donation request, "
                "a pass everyone beats is singles revenue forgone."
            ),
            (
                "revenue pass-compare ADV21 ALP CRD --travel 2027-02-01 "
                "--purchase 2027-01-01 --duration-days 30 --trips-per-week 5"
            ),
        ),
        "evasion_review_routine": (
            "The evasion review",
            (
                "Accepted surveys, leakage beside recovery, and the "
                "inspection plan to target rate. Roster inspection "
                "where surveys measured loss, not where shifts are "
                "convenient to fill."
            ),
            "revenue inspection-plan --from 2027-01-01 --to 2027-01-31 --target-rate-bp 200",
        ),
        "timetable_change_pricing": (
            "Pricing a timetable change",
            (
                "New services need quotas, rules judged at new loads, "
                "and catalogue validity covering the new dates. The "
                "fare calendar and ladder show passengers' prices "
                "before the timetable publishes them."
            ),
            "revenue ladder ADV21 ALP CRD --travel 2027-03-01",
        ),
        "incident_pricing_care": (
            "Pricing care during disruption",
            (
                "Dynamic surcharges during disruption read as "
                "profiteering however sound the arithmetic. Retire "
                "demand rules on affected entries first, argue about "
                "yield after passengers are home."
            ),
            "revenue rules --status active --kind demand",
        ),
        "group_sales_routine": (
            "The group sales routine",
            (
                "Price the party together, judge quota for every seat "
                "at once, and state per-person and party totals. A "
                "party split by a cap hears it before payment."
            ),
            (
                "revenue group-quote ADV21 ALP CRD --travel 2027-02-01 "
                "--purchase 2027-01-01 --party 12 --service IC1"
            ),
        ),
        "snapshot_handover_routine": (
            "The snapshot handover",
            (
                "Contract-check, then snapshot, then send. Finance and "
                "counterparties validate against the published schema; "
                "a renamed cents field is a billing error, not a "
                "surprise either side should discover."
            ),
            "revenue contract-check",
        ),
        "month_end_revenue_close": (
            "Month-end revenue close",
            (
                "Yield, mix, trend and digest for the month, allocation "
                "previewed, forecasts judged, charges aged. The close "
                "is the same figures the boards showed all month, "
                "gathered once and signed."
            ),
            "revenue mix --from 2027-01-01 --to 2027-01-31",
        ),
        "fare_change_argument": (
            "Arguing a fare change in the room",
            (
                "Elasticity stated, break-even named, catalogue "
                "scenario at filling loads, refund curve beside it. "
                "Four figures, each reproducible from the registers, "
                "beat one opinion about what passengers will bear."
            ),
            "revenue scenario-breakeven --price-change-bp 1000",
        ),
        "quota_inventory_reconciliation": (
            "Reconciling quotas with inventory weekly",
            (
                "Quota remaining beyond inventory available, or "
                "buckets closed with quota remaining, means the entry "
                "and the inventory promise different seats. Restate "
                "them together before the next sale."
            ),
            "revenue quota-inventory QTA1",
        ),
        "operator_relationship_review": (
            "The operator relationship review",
            (
                "Agreements, settled history and share-shift deltas "
                "per counterparty. Renegotiation argues from frozen "
                "lines and stated shares, not from remembered totals."
            ),
            "revenue operator-history HOME",
        ),
    }
)

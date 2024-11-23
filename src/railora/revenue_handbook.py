"""Revenue management handbook: working method per topic.

Split from :mod:`railora.revenue_reference` at the seam between
guidance text and the standards read back from domain constants;
the reference module serves this table whole, by topic or by
search. Every command named here is a leaf of the ``revenue``
group, so guidance can be followed verbatim at a terminal.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values
from railora.revenue_handbook_audit import AUDIT_TOPICS
from railora.revenue_handbook_boards import BOARD_TOPICS
from railora.revenue_handbook_counterparty import COUNTERPARTY_TOPICS
from railora.revenue_handbook_desk import DESK_TOPICS
from railora.revenue_handbook_disruption import DISRUPTION_TOPICS
from railora.revenue_handbook_finance import FINANCE_TOPICS
from railora.revenue_handbook_governance import GOVERNANCE_TOPICS
from railora.revenue_handbook_method import METHOD_TOPICS
from railora.revenue_handbook_more import HANDBOOK_MORE
from railora.revenue_handbook_ops import OPS_TOPICS
from railora.revenue_handbook_passenger import PASSENGER_TOPICS
from railora.revenue_handbook_review import REVIEW_TOPICS
from railora.revenue_handbook_season import SEASON_TOPICS
from railora.revenue_handbook_training import TRAINING_TOPICS

HANDBOOK: dict[str, values.Report] = reference_table.handbook_table(
    {
        "stating_a_refund_policy": (
            "Stating a refund policy",
            (
                "A refund policy is a named ladder of hour tiers: at least this "
                "many hours before departure, refund this share in basis points "
                "and charge this exchange fee. State every rung while the policy "
                "is draft, then a second person activates it. An active ladder is "
                "frozen -- passengers bought against it -- so a different promise "
                "is a new policy, never an edit."
            ),
            'revenue policy-create FLEX --name "Flexible advance"',
        ),
        "adding_policy_tiers": (
            "Adding policy tiers",
            (
                "One rung per notice hour; a second rung at the same hour is "
                "refused rather than restated. Below the lowest rung nothing is "
                "refunded and the exchange fee is the lowest rung's, so the "
                "harshest stated terms are the honest quote inside every window."
            ),
            "revenue tier-add FLEX --min-hours 48 --refund-bp 9000 --exchange-fee 0.00",
        ),
        "quoting_a_refund": (
            "Quoting a refund",
            (
                "The quote states the rung that governs the notice given, the "
                "refund, what the railway retains and the exchange fee, in exact "
                "cents. Quote before promising: the same figures are what a "
                "dispute will be settled from."
            ),
            "revenue refund-quote FLEX --amount 42.00 --hours 30",
        ),
        "opening_a_catalogue_entry": (
            "Opening a catalogue entry",
            (
                "A catalogue entry wraps one fare product for one channel and "
                "class scope, inside a validity window, bought between the "
                "advance minimum and maximum days ahead, at a stated discount. "
                "Draft it, point it at an active refund policy, and a second "
                "person activates it; an expired offer cannot go on sale."
            ),
            (
                'revenue catalogue-create ADV21 --fare STD --title "Advance 21" '
                "--valid-from 2027-01-01 --valid-to 2027-12-31 --channel online "
                "--advance-min 21 --discount-bp 3000 --policy FLEX"
            ),
        ),
        "reading_eligibility": (
            "Reading eligibility refusals",
            (
                "A quote outside an entry's terms refuses with every reason "
                "named -- wrong channel, outside validity, bought too late are "
                "three different conversations at the booking desk, and the "
                "passenger is owed the right one."
            ),
            ("revenue quote ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01"),
        ),
        "stating_pricing_rules": (
            "Stating dynamic pricing rules",
            (
                "A rule adjusts one entry's price when its condition holds, in "
                "priority order, compounding after the catalogue discount. The "
                "threshold means what the kind measures: load basis points for "
                "demand, peak and offpeak, notice days in hundredths for "
                "advance, party size in hundredths for group. One live rule per "
                "priority, activated by a second person."
            ),
            (
                'revenue rule-create ADV21 --name "Filling fast" --kind demand '
                "--threshold-bp 8000 --adjustment-bp 1500 --priority 10"
            ),
        ),
        "reading_a_managed_quote": (
            "Reading a managed quote",
            (
                "Every step is stated: leg price, catalogue discount, each rule "
                "that fired with the running price, and any floor or ceiling "
                "that bound the result. Load is judged live from tickets over "
                "inventory capacity or formation seats; a quote that cannot "
                "judge load says partial and demand rules do not fire."
            ),
            ("revenue quote ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01 --service IC1"),
        ),
        "seeing_the_price_curve": (
            "Seeing the price curve",
            (
                "The ladder quotes the same entry as the train fills, beside "
                "the yield desk's recommended adjustment at each load. Check "
                "the curve is monotonic before passengers meet it: a fuller "
                "train pricing cheaper than an emptier one is a rule stated "
                "backwards."
            ),
            "revenue ladder ADV21 ALP CRD --travel 2027-02-01",
        ),
        "capping_advance_seats": (
            "Capping advance seats with a quota",
            (
                "A quota caps how many seats on one service and class sell "
                "under one entry, however much inventory remains -- how an "
                "advance fare stays an advance fare. Sold is derived from live "
                "tickets on the entry's fare, so a refund hands the quota seat "
                "back. Check before selling; a closed or exhausted quota "
                "refuses with the figures."
            ),
            "revenue quota-create ADV21 IC1 2027-02-01 --seats 40",
        ),
        "opening_a_corporate_account": (
            "Opening a corporate account",
            (
                "A company travels on account at a stated discount, inside a "
                "credit limit, on stated terms. Link the freight customer who "
                "will be billed and charges ride that invoicing register "
                "instead of a second billing engine. Suspension stops new "
                "charges; closure refuses while exposure remains."
            ),
            (
                'revenue account-create ACME --name "Acme Ltd" --limit 5000.00 '
                "--discount-bp 1000 --terms 30 --customer ACME"
            ),
        ),
        "charging_and_billing": (
            "Charging and billing a corporate account",
            (
                "Price a charge from a ticket -- net paid through the account "
                "discount -- or state an amount for a group movement. The "
                "charge must fit the credit headroom. Invoicing names the "
                "freight invoice carrying it and checks the customer matches; "
                "the charge is paid when its invoice is."
            ),
            "revenue charge-raise ACME --ticket T000001",
        ),
        "reading_a_statement": (
            "Reading a corporate statement",
            (
                "The statement ages pending charges against the account's "
                "terms: a charge older than its terms without an invoice is "
                "the billing desk's overdue work, named before month end "
                "discovers it."
            ),
            "revenue statement ACME --on 2027-02-15",
        ),
        "sharing_through_revenue": (
            "Sharing through revenue between operators",
            (
                "Register each operator, then state dated share agreements -- "
                "network-wide or on one leg. One live share per operator and "
                "scope at a time, activated by a second person. Network-wide "
                "shares covering a period must sum to the whole 10000 basis "
                "points before a run can be built on them."
            ),
            (
                "revenue agreement-create HOME --share-bp 7000 "
                "--valid-from 2027-01-01 --valid-to 2027-12-31"
            ),
        ),
        "building_an_allocation_run": (
            "Building and settling an allocation run",
            (
                "A run freezes one period's retained ticket revenue split "
                "line by line, exact to the cent, the rounding remainder to "
                "the largest share. A second person approves; settlement is "
                "dated. Retained revenue counts what refunds kept, not gross "
                "sales, so no operator is paid from money handed back."
            ),
            "revenue run-build --from 2027-01-01 --to 2027-01-31",
        ),
        "forecasting_a_period": (
            "Forecasting a period",
            (
                "State expected tickets and revenue on a named basis with the "
                "confidence claimed, publish it, and let retained actuals "
                "judge it. Accuracy and confidence-met are measured on the "
                "forecast board; a superseded forecast stays readable so the "
                "miss can be learned from."
            ),
            (
                "revenue forecast-create --from 2027-02-01 --to 2027-02-28 "
                "--basis seasonal --tickets 12000 --amount 240000.00 "
                "--confidence-bp 8000"
            ),
        ),
        "surveying_evasion": (
            "Surveying fare evasion",
            (
                "Record tickets checked and found invalid at the average fare "
                "evaded; acceptance makes the survey the quoted figure. The "
                "evasion board sets estimated leakage beside observed "
                "inspection counts and penalty recovery, so the case for more "
                "inspection shifts is argued from all three numbers."
            ),
            (
                "revenue survey-record --on 2027-02-10 --checked 800 "
                "--invalid 24 --average-fare 9.50 --station ALP"
            ),
        ),
        "reading_the_boards": (
            "Reading the revenue boards",
            (
                "Catalogue, yield, refund exposure, quota, corporate, "
                "allocation, forecast and evasion boards each judge one "
                "question live from the registers; partial means work found. "
                "The mix board starts a revenue conversation from the whole "
                "railway -- tickets, passes, freight, penalties, corporate -- "
                "not one stream."
            ),
            "revenue catalogue-board --on 2027-02-01",
        ),
        "exporting_revenue_data": (
            "Exporting revenue data",
            (
                "Registers export as CSV for the spreadsheet, or as one "
                "contract-validated JSON snapshot for finance and allocation "
                "counterparties. The contract names every field and type; a "
                "renamed cents field downstream is a billing error, so "
                "unknown fields are violations, not surprises."
            ),
            "revenue snapshot",
        ),
        "running_a_scenario": (
            "Running a revenue scenario",
            (
                "Scenarios read the live registers and write nothing: one "
                "stated change -- a fare movement, a deeper discount, a "
                "quota cap, a share shift -- priced against the figures "
                "the boards state. Run them in the meeting, discard them "
                "after; the audit trail records decisions, not arguments."
            ),
            "revenue scenario-elasticity --price 42.00 --tickets 800 "
            "--price-change-bp 1000 --elasticity-bp 5000",
        ),
        "stating_elasticity": (
            "Stating demand elasticity",
            (
                "Elasticity is demand movement per fare movement, in "
                "basis points: 10000 means a ten percent rise loses ten "
                "percent of demand. The scenario never assumes it -- the "
                "caller states it, and the break-even leaf names the "
                "elasticity at which the same change stops earning."
            ),
            "revenue scenario-breakeven --price-change-bp 1000",
        ),
        "deepening_a_discount": (
            "Deepening a catalogue discount",
            (
                "A further discount off an already discounted entry is "
                "judged from the fare passengers pay now, with the entry's "
                "current and deepened discount stated beside the revenue "
                "verdict. The price floor still bounds what any rule set "
                "may charge, however deep the discount runs."
            ),
            "revenue scenario-discount ADV21 --fare 8.80 "
            "--extra-discount-bp 1000 --tickets 400 --elasticity-bp 12000",
        ),
        "sizing_a_quota": (
            "Sizing an advance quota",
            (
                "Size the cap from the demand it rations: forecast demand "
                "scaled to a target utilisation, never below seats "
                "already sold. The quota scenario prices the spill above "
                "the cap at the entry fare, so raising a cap is argued "
                "from capped revenue and spill together."
            ),
            "revenue scenario-quota-sizing QTA1 --demand 120 --target-utilisation-bp 8000",
        ),
        "sizing_a_credit_limit": (
            "Sizing a corporate credit limit",
            (
                "An account's own charges size its limit: average daily "
                "charging over its history, scaled to the cover wanted "
                "between invoice runs. The concentration board names the "
                "largest holder of exposure, because one account holding "
                "most of it is a credit decision taken by default."
            ),
            "revenue scenario-limit ACME --cover-days 45",
        ),
        "previewing_an_allocation": (
            "Previewing an allocation run",
            (
                "Preview the split before freezing it: the same live "
                "agreements and retained revenue a run would settle, "
                "answered without writing. Shares short of the whole "
                "answer partial with the shortfall named, and the share "
                "shift scenario prices moving basis points between "
                "operators before anyone proposes it."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "planning_inspection": (
            "Planning inspection effort",
            (
                "Accepted surveys price the leakage; the inspection plan "
                "states the excess invalid tickets above a target rate "
                "and what closing that gap is worth at the surveyed "
                "average fare. The evasion scenario prices a stated "
                "uplift and recovery share against one survey's loss."
            ),
            "revenue inspection-plan --from 2027-01-01 --to 2027-01-31 --target-rate-bp 200",
        ),
        "reading_rule_and_channel_boards": (
            "Reading rule and channel boards",
            (
                "The rule board summarises the whole rule set by kind -- "
                "live counts, deepest discount, steepest surcharge -- "
                "because a set nobody can summarise was never approved "
                "as a whole. The channel board names channels with no "
                "live entry, where passengers are offered nothing managed."
            ),
            "revenue rule-board",
        ),
        "quoting_a_member": (
            "Quoting a loyalty member",
            (
                "The member quote runs the managed pricing rules with the "
                "loyalty flag set, states the tier discount beside the "
                "quoted price, and prices points earned at one per whole "
                "dollar retained. Expiring points are named so the desk "
                "can warn before they lapse unspent."
            ),
            "revenue member-quote M1 ADV21 ALP CRD --travel 2027-02-01 --purchase 2027-01-01",
        ),
        "comparing_a_season_pass": (
            "Comparing a season pass",
            (
                "The pass prices through the season multiple on the "
                "entry's fare product; singles price through the managed "
                "quote. Break-even trips state where the pass starts "
                "earning, and the passenger's weekly rhythm says whether "
                "they reach it inside the pass's life."
            ),
            "revenue pass-compare ADV21 ALP CRD --travel 2027-02-01 "
            "--purchase 2027-01-01 --duration-days 30 --trips-per-week 5",
        ),
        "reconciling_quota_and_inventory": (
            "Reconciling quota and inventory",
            (
                "Quota remaining above inventory available makes the cap "
                "decoration; buckets closed with quota remaining promises "
                "seats inventory will not release. The reconciliation "
                "names both disagreements beside the bucket figures, so "
                "the entry and the inventory can be restated together."
            ),
            "revenue quota-inventory QTA1",
        ),
        "pricing_a_group": (
            "Pricing a group together",
            (
                "Group rules fire on party size inside the managed quote, "
                "and the advance quota is judged for every seat at once "
                "where a service is named. A party split by a cap is a "
                "refusal to give before payment, not after it."
            ),
            "revenue group-quote ADV21 ALP CRD --travel 2027-02-01 "
            "--purchase 2027-01-01 --party 12 --service IC1",
        ),
        "sizing_loyalty_offers": (
            "Sizing loyalty offers to their audience",
            (
                "Tiers, outstanding points liability and live loyalty "
                "rules belong in one answer: a rule with no rewarded "
                "members, or rewarded members with no rule, is a promise "
                "pointing at nobody. The member board names either gap."
            ),
            "revenue member-board --on 2027-02-01",
        ),
    }
)
HANDBOOK.update(HANDBOOK_MORE)
HANDBOOK.update(BOARD_TOPICS)
HANDBOOK.update(OPS_TOPICS)
HANDBOOK.update(FINANCE_TOPICS)
HANDBOOK.update(PASSENGER_TOPICS)
HANDBOOK.update(AUDIT_TOPICS)
HANDBOOK.update(METHOD_TOPICS)
HANDBOOK.update(DESK_TOPICS)
HANDBOOK.update(SEASON_TOPICS)
HANDBOOK.update(COUNTERPARTY_TOPICS)
HANDBOOK.update(TRAINING_TOPICS)
HANDBOOK.update(GOVERNANCE_TOPICS)
HANDBOOK.update(DISRUPTION_TOPICS)
HANDBOOK.update(REVIEW_TOPICS)

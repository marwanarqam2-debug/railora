"""Revenue management glossary: terms as the code enforces them.

Split from :mod:`railora.revenue_reference` beside the handbook;
each term is pinned to the meaning refusals, quotes and boards use,
so the revenue desk, the booking desk and finance argue from one
vocabulary.
"""

from __future__ import annotations

from railora import reference_table, values
from railora.revenue_glossary_audit import AUDIT_TERMS
from railora.revenue_glossary_boards import BOARD_TERMS
from railora.revenue_glossary_counterparty import COUNTERPARTY_TERMS
from railora.revenue_glossary_desk import DESK_TERMS
from railora.revenue_glossary_disruption import DISRUPTION_TERMS
from railora.revenue_glossary_finance import FINANCE_TERMS
from railora.revenue_glossary_governance import GOVERNANCE_TERMS
from railora.revenue_glossary_method import METHOD_TERMS
from railora.revenue_glossary_more import GLOSSARY_MORE
from railora.revenue_glossary_passenger import PASSENGER_TERMS
from railora.revenue_glossary_review import REVIEW_TERMS
from railora.revenue_glossary_season import SEASON_TERMS
from railora.revenue_glossary_training import TRAINING_TERMS

GLOSSARY: dict[str, values.Report] = reference_table.glossary_table(
    {
        "fare_product": (
            "fare product",
            (
                "The base price of a leg: base plus per-zone, first class by "
                "percentage. A catalogue entry offers it; the product itself "
                "has no channel, validity or advance terms."
            ),
        ),
        "catalogue_entry": (
            "catalogue entry",
            (
                "One fare product offered through one channel and class scope, "
                "inside a validity window, bought a stated number of days "
                "ahead, at a stated discount. Draft, active or retired."
            ),
        ),
        "channel": (
            "channel",
            (
                "Where an entry sells: station, online, mobile, corporate, "
                "agent, or all. A quote through the wrong channel refuses by "
                "name."
            ),
        ),
        "advance_window": (
            "advance window",
            (
                "The days of notice an entry requires: bought at least the "
                "minimum and at most the maximum days before travel."
            ),
        ),
        "refund_policy": (
            "refund policy",
            (
                "A named ladder of hour tiers an operator states and a second "
                "person activates; catalogue entries point at the promise "
                "they sell against."
            ),
        ),
        "policy_tier": (
            "policy tier",
            (
                "One rung: at least this many hours before departure, refund "
                "this share and charge this exchange fee. One rung per hour."
            ),
        ),
        "pricing_rule": (
            "pricing rule",
            (
                "A signed basis-point adjustment to one entry's price when "
                "its condition holds, applied in priority order after the "
                "catalogue discount."
            ),
        ),
        "threshold": (
            "threshold",
            (
                "What a rule's condition measures: load basis points for "
                "demand, peak and offpeak; notice days in hundredths for "
                "advance; party size in hundredths for group."
            ),
        ),
        "load_factor": (
            "load factor",
            (
                "Live tickets over capacity -- stated inventory where it "
                "exists, else formation seats -- in basis points, judged at "
                "quote time."
            ),
        ),
        "managed_quote": (
            "managed quote",
            (
                "A leg priced through catalogue discount and live rules, "
                "every step stated, held between the price floor and ceiling "
                "shares of the undiscounted leg price."
            ),
        ),
        "price_floor": (
            "price floor",
            (
                "The smallest share of the leg price dynamic pricing may "
                "reach; discount rules compounding past it are bound there "
                "and the quote says so."
            ),
        ),
        "price_ceiling": (
            "price ceiling",
            (
                "The largest multiple of the leg price surcharges may reach; "
                "demand answers, it does not triple by accident."
            ),
        ),
        "price_ladder": (
            "price ladder",
            (
                "The same entry quoted as the train fills, beside the "
                "recommended adjustment at each load; monotonic is healthy."
            ),
        ),
        "advance_quota": (
            "advance quota",
            (
                "At most this many seats on one service and class sell under "
                "one entry, however much inventory remains."
            ),
        ),
        "quota_sold": (
            "quota sold",
            (
                "Live tickets on the entry's fare, service, date and class, "
                "derived at read time; a refund hands the seat back."
            ),
        ),
        "corporate_account": (
            "corporate account",
            (
                "A company travelling on account at a stated discount, "
                "inside a credit limit, on stated terms, optionally linked "
                "to the freight customer who is billed."
            ),
        ),
        "exposure": (
            "exposure",
            (
                "Pending plus invoiced corporate charges: what the account "
                "owes the railway right now, against its credit limit."
            ),
        ),
        "headroom": (
            "headroom",
            (
                "Credit limit minus exposure; a charge must fit inside it "
                "or the account stops travelling on account until it pays."
            ),
        ),
        "corporate_charge": (
            "corporate charge",
            (
                "One amount raised against an account, priced from a ticket "
                "through its discount or stated outright, pending, invoiced, "
                "paid or void."
            ),
        ),
        "revenue_operator": (
            "revenue operator",
            (
                "A railway sharing through-ticket revenue: the home operator "
                "and the neighbours whose metals a through ticket rides."
            ),
        ),
        "allocation_agreement": (
            "allocation agreement",
            (
                "One operator's dated share of ticket revenue, network-wide "
                "or on one leg; one live share per operator and scope."
            ),
        ),
        "allocation_run": (
            "allocation run",
            (
                "One period's retained revenue frozen line by line per "
                "operator, approved by a second person and settled dated."
            ),
        ),
        "retained_revenue": (
            "retained revenue",
            (
                "What tickets actually kept: price plus class and exchange "
                "fees, and for refunded tickets what the ladder retained. "
                "The figure splits and forecasts judge."
            ),
        ),
        "rounding_remainder": (
            "rounding remainder",
            (
                "The cents left when shares are rounded half-up, given to "
                "the largest share so lines sum to the total exactly."
            ),
        ),
        "revenue_forecast": (
            "revenue forecast",
            (
                "Expected tickets and revenue for a period on a named basis "
                "with claimed confidence, judged against retained actuals."
            ),
        ),
        "forecast_accuracy": (
            "forecast accuracy",
            (
                "One minus the relative error against actuals, in basis "
                "points; confidence is met when accuracy reaches the claim."
            ),
        ),
        "evasion_survey": (
            "evasion survey",
            (
                "Tickets checked and found invalid at the average fare "
                "evaded; accepted surveys are the quoted leakage figure."
            ),
        ),
        "invalid_rate": (
            "invalid rate",
            (
                "Invalid tickets as basis points of checked, in a survey or "
                "in the inspection register's observed counts."
            ),
        ),
        "estimated_leakage": (
            "estimated leakage",
            (
                "Retained revenue scaled by the survey invalid rate: the "
                "fare money evasion is estimated to have taken in a period."
            ),
        ),
        "penalty_recovery": (
            "penalty recovery",
            (
                "Paid penalty notices and late fees, set beside estimated "
                "leakage so enforcement argues from both figures."
            ),
        ),
        "refund_exposure": (
            "refund exposure",
            (
                "Net paid value of sold tickets still to travel on "
                "refundable fares: the ceiling a disruption day could claim."
            ),
        ),
        "revenue_mix": (
            "revenue mix",
            (
                "The period's money by stream -- tickets, passes, freight, "
                "penalties, corporate -- with each stream's share."
            ),
        ),
        "yield": (
            "yield",
            (
                "Retained revenue per ticket and per available seat: what "
                "the timetable earns, not merely what it sells."
            ),
        ),
        "basis_point": (
            "basis point",
            (
                "A hundredth of a percent. Discounts, shares, load and "
                "confidence are integer basis points, exact by hand."
            ),
        ),
        "snapshot_contract": (
            "snapshot contract",
            (
                "Every revenue register's fields and JSON types, validated "
                "before export; unknown fields are violations."
            ),
        ),
        "elasticity": (
            "elasticity",
            (
                "Demand movement per fare movement in basis points: "
                "10000 means a ten percent rise loses ten percent of "
                "demand. Stated by the caller, never assumed."
            ),
        ),
        "break_even_elasticity": (
            "break-even elasticity",
            (
                "The elasticity at which a stated fare change stops "
                "earning: demand falls by exactly the share that "
                "cancels the fare movement."
            ),
        ),
        "spill": (
            "spill",
            (
                "Demand above a quota cap: passengers the entry cannot "
                "sell to, who may buy dearer or not travel."
            ),
        ),
        "scenario": (
            "scenario",
            (
                "One stated change priced against the live registers, "
                "writing nothing. Decisions are audited; arguments "
                "are not."
            ),
        ),
        "peak_load": (
            "peak load",
            (
                "The load factor at which an entry's expected revenue "
                "is highest in its catalogue scenario."
            ),
        ),
        "retained_curve": (
            "retained curve",
            (
                "What a refund policy retains at each notice hour; "
                "its steepest step is the cliff complaints live on."
            ),
        ),
        "cover_days": (
            "cover days",
            ("Days of average charging a credit limit is sized to carry between invoice runs."),
        ),
        "concentration": (
            "concentration",
            (
                "How much corporate exposure one account holds; the "
                "largest share is named on the concentration board."
            ),
        ),
        "allocation_preview": (
            "allocation preview",
            (
                "A run's split answered without freezing it, from the "
                "same agreements and retained revenue."
            ),
        ),
        "target_rate": (
            "target rate",
            (
                "The invalid-ticket rate inspection planning aims at; "
                "excess above it is priced at the surveyed fare."
            ),
        ),
    }
)
GLOSSARY.update(GLOSSARY_MORE)
GLOSSARY.update(BOARD_TERMS)
GLOSSARY.update(FINANCE_TERMS)
GLOSSARY.update(PASSENGER_TERMS)
GLOSSARY.update(AUDIT_TERMS)
GLOSSARY.update(METHOD_TERMS)
GLOSSARY.update(DESK_TERMS)
GLOSSARY.update(SEASON_TERMS)
GLOSSARY.update(COUNTERPARTY_TERMS)
GLOSSARY.update(TRAINING_TERMS)
GLOSSARY.update(GOVERNANCE_TERMS)
GLOSSARY.update(DISRUPTION_TERMS)
GLOSSARY.update(REVIEW_TERMS)

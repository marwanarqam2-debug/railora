"""Revenue handbook, board shelf: reading every dated and range board.

Each board judges one question live from the registers and
answers partial when it finds work. This shelf states what each
board is for, what partial means on it, and the act it prompts,
so a partial answer is read as a work list rather than a fault.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

BOARD_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "reading_catalogue_board": (
            "Reading the catalogue board",
            (
                "Live offers, expiry inside thirty days, entries with no "
                "rules and no refund policy. Partial means an entry is "
                "expiring; draft its successor before the old one lapses."
            ),
            "revenue catalogue-board --on 2027-02-01",
        ),
        "reading_yield_board": (
            "Reading the yield board",
            (
                "Retained revenue, tickets and average fare over a "
                "period, beside the mix that produced them. Yield "
                "falling while tickets rise is discounting eating the "
                "railway; yield rising while tickets fall is pricing "
                "passengers away."
            ),
            "revenue yield --from 2027-01-01 --to 2027-01-31",
        ),
        "reading_refund_exposure": (
            "Reading refund exposure",
            (
                "Future sold tickets and the money that could walk back "
                "out under their policies. Exposure is a liability "
                "figure for finance, not a forecast of refunds."
            ),
            "revenue refund-exposure --on 2027-02-01",
        ),
        "reading_quota_board": (
            "Reading the quota board",
            (
                "Open quotas by fullness, exhausted named first. A quota "
                "exhausting early every week is sized wrong or priced "
                "too cheap; the sizing scenario argues which."
            ),
            "revenue quota-board --on 2027-02-01",
        ),
        "reading_corporate_board": (
            "Reading the corporate board",
            (
                "Exposure, headroom and charges ageing past terms, "
                "over-limit accounts named. Partial means billing work "
                "exists before month end discovers it."
            ),
            "revenue corporate-board --on 2027-02-01",
        ),
        "reading_allocation_board": (
            "Reading the allocation board",
            (
                "Shares covering today and whether they sum to the "
                "whole, beside runs awaiting approval or settlement. "
                "Incomplete shares block settlement honestly."
            ),
            "revenue allocation-board --on 2027-02-01",
        ),
        "reading_forecast_board": (
            "Reading the forecast board",
            (
                "Published forecasts against retained actuals, missed "
                "confidence named. A miss is learned from by basis: "
                "trend, seasonal, timetable and manual fail differently."
            ),
            "revenue forecast-board --on 2027-02-01",
        ),
        "reading_evasion_board": (
            "Reading the evasion board",
            (
                "Survey leakage beside observed inspection counts and "
                "penalty recovery. Leakage above recovery argues for "
                "more inspection; recovery above leakage argues the "
                "survey overstates or enforcement already works."
            ),
            "revenue evasion --from 2027-01-01 --to 2027-01-31",
        ),
        "reading_revenue_mix": (
            "Reading the revenue mix",
            (
                "The period's money by stream -- tickets, passes, "
                "freight, penalties, corporate -- with shares. Start "
                "revenue conversations from the whole railway, not the "
                "stream whose owner is in the room."
            ),
            "revenue mix --from 2027-01-01 --to 2027-01-31",
        ),
        "reading_the_digest": (
            "Reading the revenue digest",
            (
                "One attention list for the period: expiring entries, "
                "exhausted quotas, ageing charges, incomplete shares, "
                "missed confidence, leakage above recovery. Work the "
                "list top to bottom; each item names its board."
            ),
            "revenue digest --from 2027-01-01 --to 2027-01-31 --on 2027-02-01",
        ),
        "reading_the_trend": (
            "Reading the revenue trend",
            (
                "Monthly retained revenue, tickets, corporate charges "
                "and survey rates. A month with no retained revenue "
                "answers partial because the picture is incomplete, "
                "not because the arithmetic doubts itself."
            ),
            "revenue trend --from 2022-11-01 --to 2027-01-31",
        ),
        "exporting_one_register": (
            "Exporting one register as CSV",
            (
                "One register for the spreadsheet, columns stated by "
                "the export table. Formula-leading cells are escaped, "
                "so a note beginning with an equals sign stays a note."
            ),
            "revenue export fare_catalogue",
        ),
        "checking_the_contract": (
            "Checking the snapshot contract",
            (
                "The live snapshot judged against its contract, "
                "violations by register, row and field. Run it before "
                "sending data to finance or counterparties."
            ),
            "revenue contract-check",
        ),
        "publishing_the_schema": (
            "Publishing the snapshot schema",
            (
                "The contract as JSON Schema for consumers validating "
                "on their side, guarded against drift from the code "
                "that enforces it by test."
            ),
            "revenue contract",
        ),
        "listing_policies_and_tiers": (
            "Listing policies and tiers",
            (
                "Policies by status and tiers by policy: the promises "
                "currently sold against, and the ladders behind them. "
                "Retired policies remain readable for old tickets."
            ),
            "revenue policies --status active",
        ),
        "listing_entries_and_rules": (
            "Listing entries and rules",
            (
                "Catalogue entries by status, channel, class and fare; "
                "rules by catalogue, status and kind. Draft rows are "
                "work awaiting a second person, not offers."
            ),
            "revenue catalogue --status active",
        ),
        "listing_quotas": (
            "Listing advance quotas",
            (
                "Quotas by catalogue, service, date, class and status, "
                "sold and remaining derived from live tickets. A "
                "refund hands its quota seat back immediately."
            ),
            "revenue quotas --status open",
        ),
        "listing_accounts_and_charges": (
            "Listing accounts and charges",
            (
                "Corporate accounts by status with exposure and "
                "headroom; charges by account and status. Pending "
                "charges ageing past terms are billing work named."
            ),
            "revenue accounts --status active",
        ),
        "listing_operators_and_agreements": (
            "Listing operators and agreements",
            (
                "Operators and their dated shares, network-wide or by "
                "leg. One live share per operator and scope keeps "
                "settlement arithmetic unambiguous."
            ),
            "revenue agreements --status active",
        ),
        "listing_runs_and_forecasts": (
            "Listing runs and forecasts",
            (
                "Allocation runs by status with frozen lines; "
                "forecasts by status and basis. Draft runs and "
                "unpublished forecasts decide nothing yet."
            ),
            "revenue runs --status settled",
        ),
        "listing_surveys": (
            "Listing evasion surveys",
            (
                "Surveys by status and station. Only accepted surveys "
                "are quoted; recorded ones await acceptance, void "
                "ones remain for audit."
            ),
            "revenue surveys --status accepted",
        ),
    }
)

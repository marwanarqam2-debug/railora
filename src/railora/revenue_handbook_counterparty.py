"""Revenue handbook, counterparty shelf: operators and accounts.

What allocation counterparties and corporate account holders
are owed in figures: shares stated, deltas priced, statements
aged honestly, limits fitted from history, and settlement
traced from frozen lines to dated payment.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

COUNTERPARTY_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "stating_shares_to_operators": (
            "Stating shares to operators",
            (
                "Network-wide and leg shares with validity windows, "
                "one live share per scope. Overlap refusals keep "
                "the statement unambiguous for every party."
            ),
            "revenue agreements --status active",
        ),
        "pricing_a_share_change": (
            "Pricing a share change for counterparties",
            (
                "Shift scenario deltas sum to zero and name who "
                "pays for whose gain before negotiation begins. "
                "No counterparty discovers its delta afterwards."
            ),
            "revenue scenario-allocation --total 50000.00 --shift-bp 500 --on 2027-02-01",
        ),
        "previewing_settlement_together": (
            "Previewing settlement together",
            (
                "The preview is the run before freezing: same "
                "agreements, same retained revenue, lines visible "
                "to every operator who will be paid from them."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "tracing_payment_to_lines": (
            "Tracing payment to frozen lines",
            (
                "Operator history joins agreements to settled lines "
                "run by run. Payment traces to frozen figures, "
                "never to a recomputation after the fact."
            ),
            "revenue operator-history HOME",
        ),
        "explaining_retained_base": (
            "Explaining the retained base",
            (
                "Operators share what refunds kept, not gross "
                "sales. The definition is stated in the method "
                "table and applied identically every month."
            ),
            "revenue method-entry retained_revenue",
        ),
        "statement_honesty": (
            "Statement honesty for corporate accounts",
            (
                "Exposure, headroom, pending ageing against terms "
                "and invoice links on one statement. Account "
                "holders dispute figures they can see."
            ),
            "revenue statement ACME --on 2027-02-01",
        ),
        "fitting_limits_openly": (
            "Fitting credit limits openly",
            (
                "Average daily charging times cover days, beside "
                "the current limit. A fitted limit argued from "
                "history beats a round number defended by habit."
            ),
            "revenue scenario-limit ACME --cover-days 45",
        ),
        "suspension_without_surprise": (
            "Suspension without surprise",
            (
                "Ageing and concentration read before suspension; "
                "new charges stop, owed money and invoice path "
                "continue exactly as stated."
            ),
            "revenue concentration-board",
        ),
        "invoice_link_discipline": (
            "Invoice link discipline",
            (
                "Charges ride the linked customer's freight "
                "invoice; paid follows the invoice. No second "
                "billing engine, no payment before its invoice."
            ),
            "revenue charges --status invoiced",
        ),
        "forecast_sharing": (
            "Sharing forecasts with counterparties",
            (
                "Basis, expectation and confidence published "
                "before the period; calibration afterwards shared "
                "with the same honesty as the claim."
            ),
            "revenue forecast-calibration",
        ),
        "survey_sharing": (
            "Sharing evasion surveys",
            (
                "Accepted surveys, leakage labelled estimate, "
                "recovery beside it. Counterparties funding "
                "inspection see the figures that justify it."
            ),
            "revenue evasion --from 2027-01-01 --to 2027-01-31",
        ),
        "contract_for_counterparties": (
            "The contract for counterparties",
            (
                "Snapshot schema published and drift-guarded; "
                "consumers validate on their side against the "
                "same contract the exporter enforces."
            ),
            "revenue contract",
        ),
    }
)

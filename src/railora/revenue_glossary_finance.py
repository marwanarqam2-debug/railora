"""Revenue glossary, finance shelf: money words as finance reads them.

Exposure, headroom, retained and refundable money, settlement
and calibration -- the vocabulary finance and counterparties use
when they read Railora's revenue snapshot, pinned to the same
arithmetic the boards enforce.
"""

from __future__ import annotations

from railora import reference_table, values

FINANCE_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "gross_sales": (
            "gross sales",
            (
                "Ticket money before refunds; allocation never splits "
                "gross, because operators are not paid from money "
                "handed back to passengers."
            ),
        ),
        "retained_money": (
            "retained money",
            (
                "What refunds kept plus fees earned: the settlement "
                "base every allocation run freezes."
            ),
        ),
        "refundable_money": (
            "refundable money",
            (
                "Future ticket value returnable under stated "
                "policies, carried as exposure until travel."
            ),
        ),
        "exchange_income": (
            "exchange income",
            (
                "Fees kept when tickets move rather than refund, "
                "retained inside the same settlement base."
            ),
        ),
        "class_change_income": (
            "class change income",
            (
                "Upgrade money added to a ticket after sale, counted "
                "with its price in retained revenue."
            ),
        ),
        "corporate_receivable": (
            "corporate receivable",
            (
                "Pending and invoiced corporate charges: money owed "
                "by accounts, aged against their terms."
            ),
        ),
        "credit_headroom": (
            "credit headroom",
            (
                "Limit minus exposure; a charge must fit inside it before it may be raised at all."
            ),
        ),
        "over_limit_account": (
            "over-limit account",
            (
                "Exposure beyond the stated limit, named on the "
                "corporate board until billing or payment cures it."
            ),
        ),
        "settlement_date": (
            "settlement date",
            (
                "The dated act that closes an approved run; payment "
                "traces from frozen lines to that date."
            ),
        ),
        "counterparty_share": (
            "counterparty share",
            (
                "An operator's basis-point portion of network-wide "
                "retained revenue under a live agreement."
            ),
        ),
        "leg_share": (
            "leg share",
            (
                "A share stated for one origin-destination pair, "
                "reported beside network settlement, not inside it."
            ),
        ),
        "forecast_variance": (
            "forecast variance",
            (
                "Actual retained money minus expected, signed; "
                "accuracy folds it against the expectation."
            ),
        ),
        "confidence_claim": (
            "confidence claim",
            (
                "The accuracy a forecast asserted when published, judged later without restating it."
            ),
        ),
        "leakage_estimate": (
            "leakage estimate",
            (
                "Retained revenue scaled by surveyed invalid share: "
                "an estimate argued from samples, labelled as one."
            ),
        ),
        "recovery_rate": (
            "recovery rate",
            (
                "Collected penalty money against issued notices in "
                "a period, beside leakage on the evasion board."
            ),
        ),
        "points_liability": (
            "points liability",
            (
                "Outstanding loyalty points at a cent each: travel already promised, not yet taken."
            ),
        ),
        "voucher_liability": (
            "voucher liability",
            (
                "Live loyalty vouchers at face value, beside points "
                "in the member board's promise total."
            ),
        ),
        "pass_deferred_revenue": (
            "pass deferred revenue",
            (
                "Season pass money earned over travel days, not on the day the pass was sold."
            ),
        ),
        "advance_cash": (
            "advance cash",
            (
                "Money taken weeks before travel under advance "
                "entries; cash early, revenue at departure."
            ),
        ),
        "yield_per_seat": (
            "yield per seat",
            (
                "Retained revenue over available seats: what the "
                "timetable earns from capacity it already runs."
            ),
        ),
    }
)

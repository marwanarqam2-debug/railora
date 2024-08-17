"""Revenue glossary, board shelf: what each board's figures mean.

Board vocabulary pinned to the arithmetic behind it -- exposure
and headroom, covering share and calibration, leakage and
recovery, attention lists and partial answers -- so a board
read in a meeting means the same thing in the audit afterwards.
"""

from __future__ import annotations

from railora import reference_table, values

BOARD_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "attention_list": (
            "attention list",
            (
                "The digest's named work items for a period, each "
                "pointing at the board that states it in full."
            ),
        ),
        "partial_answer": (
            "partial answer",
            (
                "A complete answer about an incomplete picture: work "
                "found, named exactly, exit status saying so."
            ),
        ),
        "live_entry": (
            "live entry",
            (
                "An active catalogue entry inside its validity window "
                "on the day judged, sellable through its channel."
            ),
        ),
        "expiring_entry": (
            "expiring entry",
            (
                "A live entry whose validity ends within thirty days, "
                "named so a successor can be drafted in time."
            ),
        ),
        "average_fare": (
            "average fare",
            (
                "Retained revenue divided by tickets in a period; "
                "the yield board's per-passenger figure."
            ),
        ),
        "refundable_exposure": (
            "refundable exposure",
            (
                "Money future sold tickets could return under their "
                "policies, a liability figure rather than a forecast."
            ),
        ),
        "quota_fullness": (
            "quota fullness",
            (
                "Sold against quota seats in basis points; exhausted "
                "quotas refuse managed sales with the figures."
            ),
        ),
        "ageing_charge": (
            "ageing charge",
            (
                "A pending corporate charge older than the account's "
                "terms, billing work named before month end."
            ),
        ),
        "unsettled_run": (
            "unsettled run",
            (
                "An approved allocation run not yet settled dated; "
                "counterparties are owed a traceable payment."
            ),
        ),
        "missed_confidence": (
            "missed confidence",
            (
                "A published forecast whose accuracy landed below "
                "the confidence it claimed when published."
            ),
        ),
        "penalty_recovery": (
            "penalty recovery",
            (
                "Penalty money actually collected in a period, set "
                "beside survey leakage on the evasion board."
            ),
        ),
        "stream_share": (
            "stream share",
            (
                "One revenue stream's basis-point share of the period total on the mix board."
            ),
        ),
        "monthly_chunk": (
            "monthly chunk",
            (
                "A calendar month of the trend window, partial first "
                "and last months included whole by stated rule."
            ),
        ),
        "contract_violation": (
            "contract violation",
            (
                "A snapshot field unknown, missing or wrongly typed, "
                "named by register, row and field."
            ),
        ),
        "draft_row": (
            "draft row",
            (
                "A register row awaiting activation or approval; "
                "visible in listings, deciding nothing yet."
            ),
        ),
        "frozen_line": (
            "frozen line",
            (
                "An allocation line as built, never restated; settlement pays the frozen figures."
            ),
        ),
        "quoted_survey": (
            "quoted survey",
            (
                "An accepted evasion survey, the only kind boards and plans price leakage from."
            ),
        ),
        "successor_entry": (
            "successor entry",
            (
                "The next catalogue offer drafted before a live one "
                "expires, so a channel never goes unmanaged."
            ),
        ),
        "billing_work": (
            "billing work",
            (
                "Pending charges, overdue statements and unlinked "
                "invoices the corporate board names as tasks."
            ),
        ),
        "settlement_blocker": (
            "settlement blocker",
            (
                "Incomplete shares, unapproved runs or missing "
                "agreements that honestly block paying operators."
            ),
        ),
    }
)

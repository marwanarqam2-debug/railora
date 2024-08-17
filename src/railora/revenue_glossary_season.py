"""Revenue glossary, season shelf: the revenue year in words.

Advance sales, peak and quiet seasons, settlement rhythm,
renewal and expiry -- calendar vocabulary pinned to the
figures boards state as the year turns.
"""

from __future__ import annotations

from railora import reference_table, values

SEASON_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "advance_season": (
            "advance season",
            (
                "Weeks before holiday travel when advance entries and quotas shape the train's mix."
            ),
        ),
        "peak_season": (
            "peak season",
            (
                "Full trains and peak rules firing together, bounded by the price ceiling."
            ),
        ),
        "quiet_month": (
            "quiet month",
            (
                "Low load judged by offpeak rules; discounted seats earn more than empty ones."
            ),
        ),
        "settlement_rhythm": (
            "settlement rhythm",
            (
                "Monthly preview, build, approval and dated "
                "settlement counterparties plan cash from."
            ),
        ),
        "seasonal_basis": (
            "seasonal basis",
            (
                "A forecast claiming last year's shape, judged by calibration when the season lands."
            ),
        ),
        "renewal_season": (
            "renewal season",
            (
                "When season passes are compared against singles "
                "at real weekly rhythms and repriced honestly."
            ),
        ),
        "expiry_season": (
            "expiry season",
            (
                "When points and entries lapse; successors and warnings arrive before the date does."
            ),
        ),
        "survey_season": (
            "survey season",
            (
                "Measuring evasion after inspection or fare changes, accepted before quoted."
            ),
        ),
        "refund_peak": (
            "refund peak",
            (
                "Exposure concentrated after disruption, stated "
                "as liability until travel dates pass."
            ),
        ),
        "year_close": (
            "year close",
            (
                "Mix, yield, calibration and settled history gathered once and signed for the year."
            ),
        ),
        "successor_season": (
            "successor season",
            (
                "Drafting next validity's entries while current "
                "ones still sell, channels never unmanaged."
            ),
        ),
        "holiday_group": (
            "holiday group",
            (
                "Parties travelling together in school holidays, "
                "quota judged for every seat at once."
            ),
        ),
        "corporate_year_end_term": (
            "corporate year end",
            (
                "Ageing, concentration and fitted limits read before statements close the year."
            ),
        ),
        "timetable_season": (
            "timetable season",
            (
                "New services priced, capped and covered before passengers meet their fares."
            ),
        ),
    }
)

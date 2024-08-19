"""Revenue handbook, season shelf: the revenue year as it turns.

Advance sales before holidays, peak surcharges in summer,
offpeak discounts in quiet months, corporate billing at year
end, allocation settlement each month, forecasts judged each
season -- the managed fare estate through a calendar year.
"""

from __future__ import annotations

from railora import reference_table, values

SEASON_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "advance_sales_before_holidays": (
            "Advance sales before holidays",
            (
                "Quota caps protect late full-fare demand while "
                "advance entries fill early trains. Fare calendars "
                "show passengers what waiting will cost."
            ),
            "revenue fare-calendar ADV21 ALP CRD --travel 2027-12-24 --notice 84,56,42,28,21",
        ),
        "peak_season_surcharges": (
            "Peak season surcharges",
            (
                "Demand and peak rules earn when trains fill; "
                "ceilings keep surcharges honest. Ladders are "
                "checked monotonic before the season opens."
            ),
            "revenue ladder ADV21 ALP CRD --travel 2027-08-01",
        ),
        "quiet_month_discounts": (
            "Quiet month discounts",
            (
                "Offpeak rules and deepened discounts judged at "
                "stated elasticity. Empty seats earn nothing; "
                "discounted seats earn their retained fare."
            ),
            (
                "revenue scenario-discount ADV21 --fare 8.80 "
                "--extra-discount-bp 1000 --tickets 400 --elasticity-bp 15000"
            ),
        ),
        "corporate_year_end": (
            "Corporate billing at year end",
            (
                "Ageing charges, concentration and fitted limits "
                "read before statements close the year. Suspended "
                "exposure is named, never netted away."
            ),
            "revenue corporate-board --on 2027-12-31",
        ),
        "monthly_settlement_rhythm": (
            "The monthly settlement rhythm",
            (
                "Preview, build, approve, settle dated, every "
                "month. Counterparties plan cash from frozen lines "
                "arriving on a rhythm they can trust."
            ),
            "revenue allocation-preview --from 2027-01-01 --to 2027-01-31",
        ),
        "seasonal_forecast_basis": (
            "The seasonal forecast basis",
            (
                "Seasonal forecasts claim confidence against last "
                "year's shape; calibration judges whether the "
                "season repeated or merely resembled itself."
            ),
            "revenue forecasts --status published --basis seasonal",
        ),
        "timetable_change_season": (
            "Timetable change season",
            (
                "New services need quotas, validity covering new "
                "dates, and rules judged at new loads before "
                "passengers meet the prices."
            ),
            "revenue catalogue-board --on 2027-05-01",
        ),
        "school_holiday_groups": (
            "School holiday group travel",
            (
                "Group rules and quota judged whole for parties "
                "travelling together. Split parties hear refusal "
                "before payment, with alternatives priced."
            ),
            (
                "revenue group-quote ADV21 ALP CRD --travel 2027-08-01 "
                "--purchase 2027-06-01 --party 20 --service IC1"
            ),
        ),
        "member_points_expiry_season": (
            "Member points expiry season",
            (
                "Points earned last year lapse this year; member "
                "quotes name expiring balances while travel can "
                "still be bought with them."
            ),
            "revenue member-board --on 2027-11-01",
        ),
        "season_pass_renewal": (
            "Season pass renewal season",
            (
                "Break-even trips against real rhythms decide "
                "renewal honestly. Passes nobody beats are "
                "repriced or sold as singles instead."
            ),
            (
                "revenue pass-compare ADV21 ALP CRD --travel 2027-09-01 "
                "--purchase 2027-08-01 --duration-days 90 --trips-per-week 5"
            ),
        ),
        "evasion_survey_season": (
            "Evasion survey season",
            (
                "Surveys follow inspection changes and fare "
                "changes, accepted before quoted. Leakage "
                "estimates expire like the evidence they are."
            ),
            "revenue inspection-plan --from 2027-01-01 --to 2027-03-31 --target-rate-bp 200",
        ),
        "refund_peak_after_disruption": (
            "Refund peaks after disruption",
            (
                "Exposure figures state money that could walk "
                "back; policy curves state what each notice "
                "retains. Desk answers quote rungs, not sympathy."
            ),
            "revenue refund-exposure --on 2027-02-01",
        ),
        "year_end_revenue_close": (
            "Year-end revenue close",
            (
                "Mix, yield, trend, calibration, concentration "
                "and settled history gathered once. The year "
                "signs figures its boards showed all along."
            ),
            "revenue digest --from 2027-01-01 --to 2027-12-31 --on 2027-12-31",
        ),
        "new_year_catalogue": (
            "The new year catalogue",
            (
                "Successor entries activated before old validity "
                "lapses, policies pointed and frozen, channels "
                "covered. No channel starts the year unmanaged."
            ),
            "revenue channel-board --on 2027-01-01",
        ),
    }
)

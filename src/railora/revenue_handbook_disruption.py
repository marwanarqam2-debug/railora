"""Revenue handbook, disruption shelf: money when travel breaks.

Cancelled trains, crowded replacements, refund queues, corporate
travellers rebooked in bulk, allocation periods containing a bad
week and forecasts judged after weather: the revenue desk's part
in disruption, stated before the next difficult day arrives.
"""

from __future__ import annotations

from railora import reference_table, values

DISRUPTION_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "refund_queue_triage": (
            "Triaging a refund queue",
            (
                "Start from exposure, not from the loudest queue: "
                "sold tickets still to travel on refundable fares "
                "bound what disruption can claim. Quote each "
                "policy rung exactly, because passengers comparing "
                "answers at the desk will find any inconsistency "
                "before finance does."
            ),
            "revenue refund-exposure --on 2027-02-03",
        ),
        "replacement_train_pricing": (
            "Pricing replacement trains fairly",
            (
                "A replacement service filling quickly will fire "
                "demand rules exactly as a planned service would. "
                "Read the ladder before the crowd meets it; if a "
                "surcharge would punish passengers the railway "
                "displaced, retire the rule openly for the day "
                "rather than discounting case by case."
            ),
            "revenue ladder ADV21 ALP CRD --travel 2027-02-04",
        ),
        "advance_quota_after_cancellation": (
            "Advance quotas after a cancellation",
            (
                "Refunded tickets hand quota seats back because "
                "sold is derived from live tickets, so a cancelled "
                "service reopens its advance cap by itself. Check "
                "the quota before rebooking a group onto the "
                "replacement, and reconcile against inventory "
                "where buckets were closed in the confusion."
            ),
            "revenue quota-board --on 2027-02-05",
        ),
        "corporate_rebooking_charges": (
            "Corporate rebooking without double charging",
            (
                "A company whose travellers were rebooked should "
                "see one charge per journey, priced through its "
                "account discount and inside its headroom. Void "
                "the charge for the train that never ran before "
                "raising the replacement, and let the statement "
                "show both acts with their dates."
            ),
            "revenue statement ACME --on 2027-02-06",
        ),
        "allocation_period_with_a_bad_week": (
            "An allocation period containing a bad week",
            (
                "Retained revenue already excludes money handed "
                "back, so a disrupted week settles smaller without "
                "any special adjustment. Preview the split, show "
                "counterparties the retained base beside gross "
                "sales, and let the frozen lines carry the week "
                "exactly as passengers experienced it."
            ),
            "revenue allocation-preview --from 2027-02-01 --to 2027-02-28",
        ),
        "forecast_after_weather": (
            "Judging a forecast after severe weather",
            (
                "A forecast missed because trains did not run is "
                "still a missed forecast; calibration records the "
                "gap without editing the claim. The learning is "
                "in the basis chosen next time, where weather "
                "risk is either priced into confidence or "
                "explicitly left outside it."
            ),
            "revenue forecast-board --on 2027-03-01",
        ),
        "evasion_during_disruption": (
            "Fare evasion during disruption",
            (
                "Crowded replacement trains and waived checks "
                "change what an invalid rate means, so survey "
                "again once normal inspection resumes before "
                "quoting leakage. Accepted surveys from calm "
                "weeks must not price a chaotic one, and the "
                "board labels every estimate it shows."
            ),
            "revenue evasion --from 2027-02-01 --to 2027-02-28",
        ),
        "member_points_after_cancellation": (
            "Member points after a cancellation",
            (
                "Points earned on a journey that never ran are a "
                "liability question, not a pricing one: the "
                "member board shows outstanding and expiring "
                "balances so the desk can warn travellers whose "
                "rebooked trip lands after an expiry date. "
                "Generosity stated in advance beats goodwill "
                "improvised per passenger."
            ),
            "revenue member-board --on 2027-02-07",
        ),
        "season_pass_disruption_value": (
            "Season pass value in a disrupted month",
            (
                "A pass holder who lost a week of travel reaches "
                "break-even later than the rhythm promised. "
                "Compare the pass against managed singles at the "
                "real weekly trips before renewal, and let that "
                "arithmetic, not sympathy, set any extension "
                "offer the railway chooses to make."
            ),
            (
                "revenue pass-compare ADV21 ALP CRD --travel 2027-03-01 "
                "--purchase 2027-02-01 --duration-days 30 --trips-per-week 4"
            ),
        ),
        "group_travel_rebooked_together": (
            "Rebooking a group together",
            (
                "Judge the advance quota for every seat at once "
                "on the replacement service, because splitting a "
                "school party across two trains is a safeguarding "
                "decision disguised as a fare. The group quote "
                "refuses whole or prices whole, before payment."
            ),
            (
                "revenue group-quote ADV21 ALP CRD --travel 2027-02-08 "
                "--purchase 2027-02-01 --party 18 --service IC1"
            ),
        ),
        "channel_messages_matching_prices": (
            "Channel messages matching live prices",
            (
                "When entries are retired or rules changed for a "
                "disrupted day, every channel must tell the same "
                "story as the catalogue. The channel board names "
                "uncovered channels where passengers would meet "
                "an unmanaged fare and a message nobody approved."
            ),
            "revenue channel-board --on 2027-02-09",
        ),
        "digest_after_a_difficult_month": (
            "The digest after a difficult month",
            (
                "Close the month from the digest: retained "
                "revenue, mix by stream, boards still partial. "
                "A disrupted month explained stream by stream "
                "needs no special narrative, because refunds, "
                "penalties and corporate charges each kept their "
                "own register through the bad days."
            ),
            "revenue digest --from 2027-02-01 --to 2027-02-28 --on 2027-03-01",
        ),
    }
)

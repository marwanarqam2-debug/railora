"""Revenue glossary, disruption shelf: money words for bad days.

Refund queues, replacement pricing, reopened quotas and
forecasts judged after weather -- terms pinned to the same
registers the desk reads while travel is broken.
"""

from __future__ import annotations

from railora import reference_table, values

DISRUPTION_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "refund_queue": (
            "refund queue",
            (
                "Passengers claiming against policy rungs after "
                "disruption, bounded in total by refund exposure "
                "on tickets still to travel."
            ),
        ),
        "replacement_pricing": (
            "replacement pricing",
            (
                "Managed prices on trains absorbing displaced "
                "passengers, ladder-checked before the crowd "
                "meets a demand surcharge."
            ),
        ),
        "reopened_quota": (
            "reopened quota",
            (
                "Advance seats handed back when refunded tickets "
                "stop counting as live sales against a cap."
            ),
        ),
        "double_charge_guard": (
            "double charge guard",
            (
                "Voiding the charge for a train that never ran "
                "before raising its replacement on an account."
            ),
        ),
        "disrupted_period_base": (
            "disrupted period base",
            (
                "Retained revenue for a period containing a bad "
                "week, already net of money handed back."
            ),
        ),
        "weather_miss": (
            "weather miss",
            (
                "Forecast error caused by trains not running, "
                "recorded in calibration without editing the "
                "published claim."
            ),
        ),
        "waived_check_survey": (
            "waived-check survey",
            (
                "An invalid rate measured while inspection was "
                "suspended, not comparable with calm-week "
                "surveys pricing leakage."
            ),
        ),
        "cancelled_points": (
            "cancelled points",
            (
                "Loyalty points attached to a journey that never "
                "ran, visible as liability until resolved."
            ),
        ),
        "pass_extension_value": (
            "pass extension value",
            (
                "Break-even trips recalculated at the rhythm a "
                "disrupted month actually allowed a holder."
            ),
        ),
        "whole_party_refusal": (
            "whole-party refusal",
            (
                "A group quote refusing every seat together "
                "rather than splitting the party across trains."
            ),
        ),
        "channel_message_gap": (
            "channel message gap",
            (
                "A sales channel telling passengers a fare story "
                "the live catalogue no longer supports."
            ),
        ),
        "difficult_month_digest": (
            "difficult month digest",
            (
                "Month-end retained revenue and mix explained stream by stream after disruption."
            ),
        ),
    }
)

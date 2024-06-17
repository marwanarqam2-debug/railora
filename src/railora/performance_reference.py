"""Performance handbook, glossary and standards.

Control, commercial and the regulator share words -- right-time,
PPM, attribution, regime, pack -- that must mean one thing when a
number is argued over. The handbook states the working method per
topic, the glossary pins each term to the meaning the code
enforces, and the standards read the enforced constants back out
of the domain modules, so published guidance and refused
behaviour cannot drift apart.
"""

from __future__ import annotations

from railora import (
    delay_attribution,
    performance_compensation,
    performance_plans,
    performance_regimes,
    performance_reports,
    punctuality,
    reference_table,
    values,
)

HANDBOOK: dict[str, values.Report] = {
    "measuring_punctuality": {
        "title": "Measuring punctuality from running records",
        "guidance": (
            "The headline judges final arrivals: right-time means "
            "no later than planned, PPM means within the regime "
            "threshold of plan. Cancellations count beside the "
            "arrival measures, never inside them, and coverage "
            "states how many trains that ran were actually "
            "measured. Draft services and superseded records "
            "never count."
        ),
        "command": (
            "performance measure --from 2022-12-01 --to 2022-12-31 --scope-kind "
            "route --scope-code ALP-CRD"
        ),
    },
    "attributing_delay": {
        "title": "Attributing delay minutes to cause and party",
        "guidance": (
            "Split one recorded delay into rows by cause and "
            "responsible party; live splits may not exceed the "
            "delay. The other party agrees or disputes -- the "
            "proposer cannot accept their own split -- and agreed "
            "rows become final at period close. Withdrawn rows "
            "free their minutes for a corrected proposal."
        ),
        "command": (
            "performance attribute RUN0123ABCD --cause signal --responsibility "
            "infrastructure --minutes 8"
        ),
    },
    "holding_a_regime": {
        "title": "Holding a scope to a performance regime",
        "guidance": (
            "Draft targets in exact tenths of a percent, then "
            "activate: one active regime per scope over "
            "overlapping periods, so no result can be argued "
            "against two yardsticks. Evaluation judges right-time, "
            "PPM, cancellations and mean delay, and states the "
            "bonus or penalty per whole PPM point."
        ),
        "command": (
            "performance regime-create --name December --scope-kind route --scope- "
            "code ALP-CRD --from 2022-12-01 --to 2022-12-31 --right-time 50.0 --ppm "
            "90.0 --max-cancellations 5.0 --max-mean-delay 3.0"
        ),
    },
    "improving_performance": {
        "title": "Running an improvement plan",
        "guidance": (
            "A plan freezes its baseline from the equally long "
            "window before it starts and names one measure it "
            "must move. Actions need evidence to close done, and "
            "completion is judged against the live measure, not "
            "declared: closing short is abandonment with an "
            "outcome note."
        ),
        "command": (
            "performance plan-create --title 'Recover Brookfield' --scope-kind "
            "route --scope-code ALP-CRD --owner pat --from 2022-12-24 --to "
            "2026-12-31 --measure ppm --target 90.0"
        ),
    },
    "checking_compensation": {
        "title": "Checking compensation against measured delay",
        "guidance": (
            "Claims freeze the incident delay at filing; linkage "
            "cross-checks that figure against the measured final "
            "arrival and flags delay or percent mismatches "
            "without rewriting money already promised. Eligible "
            "unclaimed tickets state the exposure nobody has "
            "claimed yet, with its basis named per ticket."
        ),
        "command": "performance compensation --from 2022-12-01 --to 2022-12-31",
    },
    "submitting_a_pack": {
        "title": "Freezing and submitting a regulatory pack",
        "guidance": (
            "Prepare freezes the period's measures and checksums "
            "them; ready, submitted, then accepted or returned. "
            "A pack with no measured arrivals cannot be "
            "submitted. Drift compares the frozen figures with "
            "the live facts so later corrections are quantified, "
            "never silently absorbed."
        ),
        "command": (
            "performance pack-create --title 'December return' --from 2022-12-01 --to 2022-12-31"
        ),
    },
    "reading_trend": {
        "title": "Reading trend and forecast",
        "guidance": (
            "Trend states the daily measure with a trailing mean "
            "over measured days and names the unmeasured ones. "
            "Forecast fits least squares over measured days at "
            "their true offsets, refuses fewer than three, and "
            "clamps percent projections to 0..100, stating the "
            "clamp."
        ),
        "command": (
            "performance forecast --from 2022-12-01 --to 2022-12-31 --measure ppm --horizon 7"
        ),
    },
}

GLOSSARY: dict[str, values.Report] = {
    "right_time": {
        "term": "right-time",
        "definition": "Final arrival no later than planned; delay of zero or less.",
    },
    "ppm": {
        "term": "PPM",
        "definition": (
            "Public performance measure shape: share of measured final "
            "arrivals within the regime threshold minutes of plan."
        ),
    },
    "coverage": {
        "term": "coverage",
        "definition": (
            "Measured final arrivals over trains that ran; stated beside "
            "every measure so partial evidence cannot pass as complete."
        ),
    },
    "scope": {
        "term": "scope",
        "definition": (
            "The slice judged: network, a route ORIGIN-DESTINATION, a station, or a service kind."
        ),
    },
    "attribution": {
        "term": "attribution",
        "definition": (
            "Minutes of one recorded delay assigned to a cause and a "
            "responsible party; live splits never exceed the delay."
        ),
    },
    "regime": {
        "term": "regime",
        "definition": (
            "Targets one scope is held to over one period, with bonus "
            "and penalty cents per whole PPM point."
        ),
    },
    "baseline": {
        "term": "baseline",
        "definition": (
            "A plan's measure over the equally long window before it starts, frozen at opening."
        ),
    },
    "pack": {
        "term": "regulatory pack",
        "definition": (
            "One period's measures frozen and checksummed for "
            "submission; drift compares them with the live facts."
        ),
    },
    "tenths": {
        "term": "tenths",
        "definition": (
            "Percents and mean delay stored as exact tenths -- 955 is "
            "95.5% -- never as floats that round on the way back."
        ),
    },
    "exposure": {
        "term": "exposure",
        "definition": (
            "Estimated compensation owed on eligible tickets nobody has "
            "claimed yet, basis stated per ticket."
        ),
    },
}


def _standards() -> dict[str, values.Report]:
    """Performance limits read back from the domain constants."""
    return {
        "ppm_threshold": {
            "standard": "default PPM threshold",
            "value": punctuality.DEFAULT_PPM_THRESHOLD_MIN,
            "unit": "minutes",
            "note": "a regime may state its own threshold, 1 to 60",
        },
        "threshold_table": {
            "standard": "measure thresholds",
            "value": ", ".join(str(t) for t in punctuality.THRESHOLDS_MIN),
            "unit": "minutes late",
            "note": "every measure table states each band",
        },
        "scope_kinds": {
            "standard": "scope kinds",
            "value": ", ".join(punctuality.SCOPE_KINDS),
            "unit": "codes",
            "note": "network carries no code; the rest must name one",
        },
        "attribution_causes": {
            "standard": "attribution causes",
            "value": ", ".join(delay_attribution.ATTRIBUTION_CAUSES),
            "unit": "codes",
            "note": "the closed cause vocabulary attribution accepts",
        },
        "responsibilities": {
            "standard": "responsible parties",
            "value": ", ".join(delay_attribution.RESPONSIBILITIES),
            "unit": "codes",
            "note": "whose account attributed minutes land on",
        },
        "regime_statuses": {
            "standard": "regime lifecycle",
            "value": ", ".join(performance_regimes.REGIME_STATUSES),
            "unit": "statuses",
            "note": "one active regime per scope over overlapping periods",
        },
        "plan_measures": {
            "standard": "plan target measures",
            "value": ", ".join(performance_plans.TARGET_MEASURES),
            "unit": "measures",
            "note": "completion is judged on the named measure",
        },
        "pack_statuses": {
            "standard": "pack lifecycle",
            "value": ", ".join(performance_reports.PACK_STATUSES),
            "unit": "statuses",
            "note": "an unmeasured pack cannot be submitted",
        },
        "trend_measures": {
            "standard": "trend measures",
            "value": ", ".join(performance_reports.TREND_MEASURES),
            "unit": "measures",
            "note": "daily series trend and forecast can judge",
        },
        "linkage_tolerance": {
            "standard": "compensation linkage tolerance",
            "value": performance_compensation.MISMATCH_TOLERANCE_MIN,
            "unit": "minutes",
            "note": "frozen and measured delay may differ this far unflagged",
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())

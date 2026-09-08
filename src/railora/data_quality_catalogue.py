"""The coherence catalogue in plain words.

Split from :mod:`railora.data_quality` at the catalogue seam:
one plain sentence per check family and the catalogue report
an operator reads before deciding which family to repair
first. Names and severities stay with the family table in
:mod:`railora.data_quality`, passed in here so the catalogue
can never list a family the report does not run.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from railora import values
from railora.store import Store

Family = tuple[str, str, Callable[[Store, dict[str, list[str]]], list[values.Report]]]


# One plain sentence per family, for the catalogue an operator
# reads before deciding which family to repair first. The names
# and severities stay in FAMILIES; this states only what each
# family means, keyed by the same names so a family added
# without a description fails its catalogue test, not silently.
FAMILY_DESCRIPTIONS = {
    "blank_code": "rows whose natural key code is blank or only whitespace",
    "blank_status": "rows whose lifecycle status is blank, so the work cannot be stated",
    "blank_reference": "rows whose public reference is blank and cannot be addressed",
    "orphan_station_code": "station_code references naming no station in the register",
    "orphan_service_code": "service_code references naming no timetabled service",
    "orphan_route_station": "role-spelled station references (origin, home, via) naming no station",
    "orphan_register_code": "register references naming no row in their own register",
    "invalid_date": "stored dates that are not real ISO calendar dates",
    "inverted_date_range": "date windows whose end precedes their start",
    "invalid_timestamp": "stored *_at stamps no ISO parser can read as an instant",
    "negative_money": "negative amounts in money columns whose name declares a magnitude",
    "negative_minutes": "negative clock or duration minutes, signed delay excepted",
    "basis_points_out_of_range": "share basis points outside 0 to 10000, adjustment excepted",
    "negative_measure": "negative counts, weights, speeds, seats and other magnitudes",
    "percent_out_of_range": "negative percents, and score or discount shares over 100 percent",
    "blank_label": "rows whose name or title label is blank in every list that shows them",
    "implausible_year": "calendar years outside the span a railway register can mean",
    "padded_identifier": "codes or references padded with whitespace no lookup will match",
    "blank_actor": "actor columns filled in with blank text, so the action is unattributable",
    "blank_classification": "kind, category or severity columns recorded as blank text",
    "duplicate_key": "rows sharing a code or reference with another row in the register",
    "inverted_timestamp_range": "instant pairs whose end precedes their start",
    "non_positive_sequence": "sequence numbers at or below zero in ordered registers",
    "tenths_out_of_range": "negative scaled tenths, and punctuality shares over the whole",
    "blank_reason": "reason columns recorded as blank text, so the decision is unjustified",
    "blank_owner": "owner columns recorded as blank text, so the work belongs to nobody",
    "padded_status": "statuses padded with whitespace no lifecycle filter will match",
    "negative_quantity": "negative quantities, per-day rates and power ratings",
    "dimension_out_of_range": "platform, zone or track counts outside their declared bounds",
    "blank_annotation": "note or description columns recorded as blank text",
    "padded_classification": "kind, category or severity padded with whitespace",
    "inverted_span": "stop, metre, chainage or year spans ending before they start",
    "non_positive_id": "surrogate or reference ids at or below zero, naming no row",
    "negative_scaled_measure": "negative scaled energy, carbon, area or electrical measures",
    "blank_enum_spelling": "role, channel, travel-class or outcome columns recorded as blank text",
    "padded_enum_spelling": "role, channel or travel-class spellings padded with whitespace",
    "negative_tally": "negative headcounts, fitting counts, quantities and path tallies",
    "non_positive_position": "platform or fare-bucket rank at or below zero, naming no place",
    "blank_contact": "email or contact columns recorded as blank text, so nobody can be reached",
    "malformed_email": "email addresses with no at-sign or dotted domain, undeliverable",
    "invalid_boolean": "declared boolean flags holding neither 0 nor 1, a third truth value",
    "score_out_of_range": "audit or risk scores outside the declared 0 to 100 span",
    "risk_rating_out_of_range": "likelihood or residual ratings outside the declared 1 to 5",
    "malformed_weekdays": "weekday lists that are blank or hold days outside 0 to 6",
    "blank_notice_text": "headline, body or message blank, so the notice says nothing",
    "padded_label": "name or title labels padded with whitespace, sorting apart",
    "blank_person": "actor, author, assessor or assignee blank, so nobody is named",
    "padded_code_reference": "code references padded with whitespace, naming no register row",
    "blank_code_reference": "code references blank but present, claiming a link to nothing",
    "padded_linked_reference": "linked references padded with whitespace no lookup will match",
    "blank_linked_reference": "linked references blank but present, claiming a link to nothing",
    "level_out_of_range": "escalation or protection levels outside the declared 0 to 3",
    "priority_out_of_range": "priorities outside every register's declared span",
    "malformed_checksum": "checksums that are not a 64-digit lowercase hex digest",
    "blank_suffixed_status": "suffixed statuses blank but present, sub-lifecycle unstateable",
    "padded_suffixed_status": "suffixed statuses padded with whitespace no board filter will match",
    "blank_declared_spelling": "confidence or risk-band blank but present, outside its vocabulary",
    "padded_declared_spelling": "confidence, risk-band or age-band padded with whitespace",
    "grade_out_of_range": "structure grades outside the declared 1 to 5 steps",
    "blank_serial": "serials blank but present, so the part cannot be identified",
    "clock_minute_out_of_range": "clock minutes past 1439, naming no time of day",
    "signal_aspects_out_of_range": "signal aspect counts outside the declared 1 to 6",
    "padded_actor": "actor columns padded with whitespace, grouping apart",
    "blank_area": "station-area columns blank but present, outside its vocabulary",
    "padded_area": "station-area spellings padded with whitespace no board will match",
    "blank_verdict": "candidate verdicts blank but present, decision unstateable",
    "padded_verdict": "candidate verdicts padded with whitespace no funding board matches",
    "speed_out_of_range": "declared speeds below 5 or past 400 km/h, outside every span",
    "voltage_out_of_range": "supply voltages past the declared 50000 volt ceiling",
    "gauge_out_of_range": "track gauges outside the declared 600 to 3000 millimetres",
    "headway_out_of_range": "service headways of zero or past the declared 120 minutes",
    "order_quantity_out_of_range": "catering line quantities outside the declared 1 to 10",
    "blank_step_free_route": "step-free route columns blank but present, outside its vocabulary",
    "padded_step_free_route": "step-free route spellings padded with whitespace no planner matches",
    "sight_distance_out_of_range": "sight distances past the declared 5000 metre ceiling",
    "traffic_volume_out_of_range": "daily train or road volumes past their declared ceilings",
    "inspection_interval_out_of_range": "inspection intervals of zero or past 3650 days",
    "clearance_out_of_range": "structure clearances outside the declared 2000 to 10000 mm",
    "contact_height_out_of_range": "contact wire heights outside the declared 3000 to 8000 mm",
    "planned_units_out_of_range": "diagrammed unit counts of zero or past the declared 20",
    "blank_system": "system columns blank but present, outside its vocabulary",
    "padded_system": "system spellings padded with whitespace no safety board matches",
    "chainage_out_of_range": "chainages past the declared 500000 metre ceiling",
    "seat_count_out_of_range": "seat counts past the ceiling each column declares",
    "axle_load_out_of_range": "axle loads outside the span each column declares",
    "buffer_out_of_range": "timetable buffers past the ceiling each column declares",
    "advance_days_out_of_range": "advance-booking windows past the declared 365 days",
    "height_out_of_range": "heights outside the span each column declares",
    "blank_condition_grade": "condition grades blank but present, outside its vocabulary",
    "padded_condition_grade": "condition grades padded with whitespace no board matches",
    "width_out_of_range": "structure widths outside the declared 1000 to 30000 mm",
    "extent_out_of_range": "metre extents outside the span each column declares",
    "distance_out_of_range": "journey distances past the declared 2000000 metre ceiling",
    "wagon_capacity_out_of_range": "wagon capacities outside the span each column declares",
    "life_years_out_of_range": "expected lives outside the declared 1 to 150 years",
    "duty_limit_out_of_range": "crew duty limits outside the span each column declares",
    "day_window_out_of_range": "day windows past the ceiling each column declares",
    "blank_side": "side columns blank but present, outside its vocabulary",
    "padded_side": "side spellings padded with whitespace no board matches",
    "service_minute_out_of_range": "service minutes outside the declared two-day 0 to 2879 clock",
    "closing_minute_out_of_range": "closing minutes outside the declared 1 to 1440 span",
    "power_out_of_range": "power capacities outside the span each column declares",
    "weight_out_of_range": "weights past the widest ceiling each column declares",
    "rate_out_of_range": "unit rates in cents past the ceiling each column declares",
    "declared_bp_out_of_range": "basis points outside the narrower span each column declares",
    "declared_percent_out_of_range": "percents outside the span each column declares",
    "points_out_of_range": "points past the ceiling each column declares",
    "blank_required_cert": "required-certificate columns blank but present, outside its vocabulary",
    "padded_required_cert": "required-cert spellings padded with whitespace no board matches",
    "wind_out_of_range": "wind or gust readings past the ceiling each column declares",
    "temperature_out_of_range": "temperatures outside the declared -600 to 600 tenths",
    "precipitation_out_of_range": "precipitation past the declared 20000 tenths ceiling",
    "ground_cover_out_of_range": "snow or vegetation past the ceiling each column declares",
    "visibility_out_of_range": "visibility or sighting past the ceiling each column declares",
    "adhesion_out_of_range": "adhesion risks outside the declared 0 to 100 span",
    "water_level_out_of_range": "river levels past the declared 50000 millimetre ceiling",
    "carbon_out_of_range": "carbon wear or grams past the ceiling each column declares",
    "blank_mitigation": "mitigation columns blank but present, outside its vocabulary",
    "padded_mitigation": "mitigation spellings padded with whitespace no board matches",
    "tally_out_of_range": "gateline tallies past the declared 1000000 ceiling",
    "force_out_of_range": "brake or uplift forces past the ceiling each column declares",
    "current_out_of_range": "feeder currents past the declared 20000 amp ceiling",
    "area_out_of_range": "retail areas outside the declared 1 to 100000 square metres",
    "delay_out_of_range": "delay minutes past the widest declared 10000 ceiling",
    "measured_value_out_of_range": "tunnel measurements outside the declared 0 to 100000000 span",
    "min_hours_out_of_range": "refund tier hours outside the declared 0 to 8760 span",
    "rank_out_of_range": "fare bucket ranks past the declared 20 ceiling",
    "blank_phenomenon": "phenomenon columns blank but present, outside its vocabulary",
    "padded_phenomenon": "phenomenon spellings padded with whitespace no board matches",
    "capacity_out_of_range": "capacities past the declared 1000000 crowd ceiling",
    "crowd_out_of_range": "drill or disruption crowds past the ceiling each declares",
    "expected_tickets_out_of_range": "forecast tickets past the declared 10000000 ceiling",
    "survey_count_out_of_range": "evasion survey counts past the declared 1000000 ceiling",
    "metre_out_of_range": "lengths or positions past the declared 500000 metre ceiling",
    "freeze_days_out_of_range": "pass freeze lengths outside the declared 1 to 90 days",
    "consumption_out_of_range": "expected consumption outside the declared 1 to 1000000 span",
    "allowance_out_of_range": "path or leg allowances past the declared 120 ceiling",
    "blank_scenario": "scenario columns blank but present, outside its vocabulary",
    "padded_scenario": "scenario spellings padded with whitespace no board matches",
    "money_amount_out_of_range": "capital money past the declared 100000000000 cent ceiling",
    "appraisal_tenths_out_of_range": "appraisal tenths past the widest declared 100000 ceiling",
    "regime_tenths_out_of_range": "regime tenths past the ceiling each column declares",
    "minute_ceiling_out_of_range": "minute amounts of zero where forbidden, or past their ceiling",
    "treatment_interval_out_of_range": "treatment intervals of zero or past the declared 90 days",
    "volume_out_of_range": "wagon volumes past the declared 10000000 litre ceiling",
    "scaled_amount_out_of_range": "scaled energy or fuel amounts past the ceiling each declares",
    "minimum_out_of_range": "stated amounts below the minimum each column declares",
    "blank_target_measure": "target-measure columns blank but present, outside its vocabulary",
    "padded_target_measure": "target-measure spellings padded with whitespace no board matches",
    "adjustment_bp_out_of_range": "pricing adjustments outside the declared -9000..20000, or zero",
    "early_delay_out_of_range": "delays earlier than the declared -720 minute floor",
    "early_mean_delay_out_of_range": "mean delays earlier than the declared -7200 tenth floor",
    "compensation_percent_out_of_range": "compensation percents outside the 25, 50, 100 tiers",
    "positive_amount_out_of_range": "rates, prices, values, rents or lives stated as zero",
    "blank_vocabulary_spelling": "cause, damage, format or scope columns blank but present",
    "padded_vocabulary_spelling": "vocabulary spellings padded with whitespace no board matches",
    "part_exceeds_whole": "parts larger than the whole they are part of",
    "identical_pair_ends": "origin and destination, requester and authoriser, stated the same",
    "inverted_deadline_date": "expiry or due dates stated before the day they run from",
    "status_date_mismatch": "closed, cleared, lifted or settled statuses apart from their date",
    "status_actor_mismatch": "withdrawn or applied statuses apart from the actor who acted",
    "scope_target_mismatch": "scope words apart from the section, station or code they scope",
    "remedial_date_mismatch": "remedial statuses apart from their due or done date",
    "area_target_mismatch": "area words apart from the facility, platform or unit they name",
    "kind_measure_mismatch": "kind words apart from the height, price or spacing they declare",
    "conditional_link_mismatch": "leg, outcome or result words apart from the link they state",
    "companion_pair_mismatch": "companion fields stated one without the other, a window one-ended",
    "either_or_missing": "stops with neither arrival nor departure, lives with neither bound",
    "approval_without_approver": "approved statuses with no approver named, authority unexercised",
    "status_reason_missing": "escalated, held or reunited statuses with no reason recorded",
    "status_evidence_missing": "surrendered, dispatched or invoiced statuses with no evidence",
    "kind_requirement_missing": "kind words apart from the measure or feeder they require",
    "trigger_link_missing": "trigger or leg words apart from the link they name",
    "explanation_missing": "failed results or damage with no findings or description stated",
    "exactly_one_link": "invoice lines naming not exactly one of what they bill",
    "at_least_one_link": "actions or plans naming none of the links they answer or state",
    "inverted_window_minute": "minute windows closing before they open, corrections before checks",
    "inverted_event_date": "closures, removals or releases dated before the day they follow",
    "measure_order_inverted": "gusts, advance windows or targets stated running backwards",
    "stated_word_mismatch": "repaired, valid, pass or good words apart from their companion",
    "companion_presence_mismatch": "companions stated one without the other, a pair one-ended",
    "publication_state_mismatch": "valid flags apart from the published status or zero problems",
    "neutral_voltage_mismatch": "neutral sections apart from the zero voltage they declare",
    "sighting_link_missing": "obstructed sightings naming no crossing, the safety link missing",
    "vegetation_measure_mismatch": "vegetation heights stated beside kinds that are not vegetation",
    "turnaround_station_mismatch": "turnaround legs whose from and to stations are not the same",
    "delay_statement_mismatch": "delays of 5 minutes or more with no reason stated beside them",
    "shortfall_explanation_missing": "scores below 70, inaccurate checks, with no explanation stated",
    "movement_sign_mismatch": "delivery quantities not positive, issue quantities not negative",
    "foreign_key": "SQLite foreign-key violations, grouped by child table",
}


def catalogue(families: Sequence[Family]) -> values.Report:
    """Every check family with its severity and plain meaning.

    The report states findings; this states the questions. An
    operator handed a ``--check`` name, or a probe author wiring
    an alert per family, should not need the source open to know
    what a family judges or whether it can make the answer
    partial. Errors are the families that can; warnings never
    do, and the catalogue says so per family rather than leaving
    it to be inferred from a findings list that may be empty.
    """
    entries = [
        {
            "check": family,
            "severity": severity,
            "description": FAMILY_DESCRIPTIONS[family],
            "makes_partial": severity == "error",
        }
        for family, severity, _runner in families
    ]
    entries.append(
        {
            "check": "foreign_key",
            "severity": "error",
            "description": FAMILY_DESCRIPTIONS["foreign_key"],
            "makes_partial": True,
        }
    )
    return {
        "checks": entries,
        "count": len(entries),
        "errors": sum(1 for entry in entries if entry["severity"] == "error"),
        "warnings": sum(1 for entry in entries if entry["severity"] == "warning"),
        "partial": False,
    }

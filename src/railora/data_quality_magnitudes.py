"""Magnitude families: stored values past the magnitude declared.

Beside the extent families: a timetable minute past the
second day, a feeder claiming more power than any supply
declares, a wagon heavier than every register's widest
span, a unit rate no tariff can mean. Each column here
carries a CHECK magnitude in its migration, so a stored
value outside it arrived after the checks were dropped --
declared over the column shapes the live schema exposes,
counting only, in a module sized under the guard from the
start. Where one spelling is declared at different spans
in different registers, the widest declared span judges
it: a value honest in one register must never be counted
corrupt in another.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Service minutes, by the span each column declares: the
# timetable's two-day clock, 0..2879, for arrivals,
# departures and the instants a diagram is planned,
# predicted, published and repaired against. The negative
# side stays with negative_minutes, whose ``_min`` suffix
# judges each below zero; this family judges the top, and
# the zero an end minute may not state.
SERVICE_MINUTE_SPANS = {
    "actual_min": (0, 2879),
    "arrival_min": (0, 2879),
    "closed_min": (0, 2879),
    "completed_end_min": (0, 2879),
    "corrected_min": (0, 2879),
    "departure_min": (0, 2879),
    "dispatched_min": (0, 2879),
    "end_min": (0, 2879),
    "expected_end_min": (0, 2879),
    "found_min": (0, 2879),
    "generated_min": (0, 2879),
    "planned_min": (0, 2879),
    "predicted_min": (0, 2879),
    "published_min": (0, 2879),
    "ready_min": (0, 2879),
    "repaired_min": (0, 2879),
    "valid_from_min": (0, 2879),
    "valid_to_min": (1, 2879),
}

_is_service_minute = core._named(*SERVICE_MINUTE_SPANS)


def service_minute_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Service minutes outside the declared two-day clock.

    A stop's arrival is CHECKed 0..2879, the minute of a
    two-day timetable, and a validity end 1..2879. A
    stored 28800 is seconds in a minute column, or a
    duration written as an instant, yet a punctuality
    board subtracting the figure files the service as a
    day late while the register counts it timetabled.
    Warning beside the clock minute: the row stays
    addressable, only its stated instant cannot be read
    against the diagram, and only the timetable register
    can say whether the unit or the instant was wrong.
    """
    return core._shaped_family(
        store,
        schema,
        _is_service_minute,
        core._outside_named_spans(SERVICE_MINUTE_SPANS),
    )


# Closing minutes, by the span each column declares: when
# a facility closes and when staffing ends, 1..1440, the
# end of the day stated as its last minute rather than
# the zero the clock family would read as midnight.
CLOSING_MINUTE_SPANS = {
    "closes_min": (1, 1440),
    "staffed_to_min": (1, 1440),
}

_is_closing_minute = core._named(*CLOSING_MINUTE_SPANS)


def closing_minute_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Closing minutes outside the declared 1..1440 span.

    A facility's closing minute is CHECKed 1..1440 and a
    staffing end the same, so midnight closing is stated
    as the day's last minute, never as zero. A stored
    zero reads as closing at the day's first instant and
    one past 1440 names no time at all, yet an opening
    board pairing the figure with its opening minute
    either bars passengers from an open facility or
    promises one long shut. Warning beside the service
    minute: the facility stays addressable, only its
    stated closing cannot be read.
    """
    return core._shaped_family(
        store,
        schema,
        _is_closing_minute,
        core._outside_named_spans(CLOSING_MINUTE_SPANS),
    )


# Power capacities, by the span each column declares: a
# feeder's capacity and firm capacity, a unit's rated
# power. The negative side stays with negative_quantity,
# whose ``_kw`` suffix judges each below zero.
POWER_SPANS = {
    "capacity_kw": (1, 500000),
    "firm_capacity_kw": (0, 500000),
    "rated_power_kw": (0, 20000),
}

_is_power = core._named(*POWER_SPANS)


def power_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Power capacities outside the span each column declares.

    A feeder's capacity is CHECKed 1..500000 kW and a
    unit's rated power 0..20000, the spans load boards
    allocate against. A capacity of zero offers a feeder
    that can carry nothing and one of 5000000 is watts in
    a kilowatt column, yet a load board summing
    capacities routes demand to a feeder that cannot
    carry it while the register counts it available.
    Warning beside the voltage: the feeder stays
    addressable, only its stated capacity cannot be
    allocated against.
    """
    return core._shaped_family(
        store, schema, _is_power, core._outside_named_spans(POWER_SPANS)
    )


# Weights, by the widest ceiling each spelling declares:
# a wagon's capacity and tare, a load's weight, sand
# carried, a terminal's handling capacity. The negative
# side stays with negative_measure, whose ``_kg`` suffix
# judges each below zero; this family judges the top.
WEIGHT_CEILINGS = {
    "capacity_kg": 10000000,
    "handling_capacity_kg": 100000000,
    "sand_kg": 100000,
    "tare_kg": 200000,
    "weight_kg": 2000000,
}

_is_weight = core._named(*WEIGHT_CEILINGS)


def weight_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Weights past the widest ceiling each column declares.

    A wagon's tare is CHECKed to 200000 kg and a load's
    weight to 2000000 at its widest, the ceilings route
    availability boards judge a consist against. A stored
    weight past its ceiling is grams in a kilogram
    column, or a whole train written as one wagon, yet
    an availability board summing the figure bars the
    consist from every route while the register counts
    it loaded. Warning beside the axle load: the wagon
    stays addressable, only its stated weight cannot be
    summed.
    """
    return core._shaped_family(
        store, schema, _is_weight, core._past_named_ceilings(WEIGHT_CEILINGS)
    )


# Unit rates in cents, by the widest ceiling each
# spelling declares: a fare averaged, a fee per tonne or
# tonne-day, a price per unit or litre, a rate per day,
# a bonus or penalty per point. The negative side stays
# with negative_money where its tokens claim the column.
RATE_CEILINGS = {
    "average_fare_cents": 1000000,
    "bonus_cents_per_point": 100000000,
    "dwell_fee_cents_per_tonne_day": 1000000,
    "exchange_fee_cents": 1000000,
    "handling_fee_cents_per_tonne": 1000000,
    "penalty_cents_per_point": 100000000,
    "price_cents_per_unit": 100000,
    "rate_cents_per_day": 10000000,
    "rate_cents_per_tonne_km": 1000000,
    "unit_price_cents_per_litre": 100000,
}

_is_rate = core._named(*RATE_CEILINGS)


def rate_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Unit rates past the ceiling each column declares.

    A handling fee is CHECKed to 1000000 cents per tonne
    and a unit price to 100000, the ceilings settlement
    boards multiply quantities against. A stored rate
    past its ceiling is a total written as a rate, or a
    stray digit, yet a settlement board pricing by the
    figure bills a thousand tariffs while the register
    counts the rate stated. Warning beside the negative
    money: the agreement stays addressable, only its
    stated rate cannot be priced against, and only the
    commercial register can say whether the total or
    the rate was wrong.
    """
    return core._shaped_family(
        store, schema, _is_rate, core._past_named_ceilings(RATE_CEILINGS)
    )


# Declared basis points narrower than the whole: a
# contingency and a discount rate capped well under
# 10000, a utilisation floor, a share that may not state
# zero. The basis-point family judges 0..10000; this
# judges the narrower span each column declares.
DECLARED_BP_SPANS = {
    "contingency_bp": (0, 5000),
    "discount_rate_bp": (0, 2000),
    "max_utilisation_bp": (1000, 10000),
    "share_bp": (1, 10000),
}

_is_declared_bp = core._named(*DECLARED_BP_SPANS)


def declared_bp_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Basis points outside the narrower span declared.

    A contingency is CHECKed 0..5000 bp and a discount
    rate 0..2000, inside the whole the basis-point
    family judges, and a share 1..10000 so a partner
    cannot hold nothing. A stored contingency of 9000
    passes the whole-share judgement yet no capital
    board can fund it, and a zero share splits revenue
    to a partner holding none while the register counts
    the split stated. Warning beside the basis points:
    the agreement stays addressable, only its stated
    share cannot be settled against.
    """
    return core._shaped_family(
        store, schema, _is_declared_bp, core._outside_named_spans(DECLARED_BP_SPANS)
    )


# Declared percents with a span of their own: first-class
# and overtime multipliers stated as percents of the
# base, an escalation capped at half. The percent family
# judges the negative side of every ``_percent`` column;
# this judges the declared span itself.
DECLARED_PERCENT_SPANS = {
    "escalation_percent": (0, 50),
    "first_class_percent": (100, 400),
    "overtime_percent": (100, 400),
}

_is_declared_percent = core._named(*DECLARED_PERCENT_SPANS)


def declared_percent_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Percents outside the span each column declares.

    A first-class fare is CHECKed 100..400 percent of
    the base and an escalation 0..50, multipliers a
    pricing board applies directly. A stored multiplier
    of 40 discounts first class below standard and one
    of 4000 is basis points in a percent column, yet a
    pricing board applying the figure either gives the
    seat away or prices it past every tariff while the
    register counts the multiplier stated. Warning
    beside the percent: the fare stays addressable,
    only its stated multiplier cannot be priced.
    """
    return core._shaped_family(
        store,
        schema,
        _is_declared_percent,
        core._outside_named_spans(DECLARED_PERCENT_SPANS),
    )


# Points, by the ceiling each column declares: earthing
# points at a site, a candidate's total. The negative
# side stays with negative_measure, whose ``_points``
# suffix judges each below zero.
POINT_CEILINGS = {
    "earth_points": 100,
    "total_points": 1000,
}

_is_points = core._named(*POINT_CEILINGS)


def points_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Points past the ceiling each column declares.

    A site's earthing points are CHECKed to 100 and a
    candidate's total to 1000, the ceilings safety and
    funding boards rank against. A stored total past
    its ceiling is a score summed twice, or money in a
    points column, yet a funding board ranking by the
    figure promotes the candidate past every rival
    while the register counts it scored. Warning beside
    the score: the candidate stays addressable, only
    its stated total cannot be ranked.
    """
    return core._shaped_family(
        store, schema, _is_points, core._past_named_ceilings(POINT_CEILINGS)
    )


_is_required_cert = core._named("required_cert")


def blank_required_cert_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Required-certificate columns filled in with blank text.

    A duty states the certificate it requires -- medical,
    traction, route, safety, first aid -- from a CHECK
    vocabulary with no blank member, and rostering boards
    match crew against exactly that word. A blank
    requirement claims the duty was assessed and records
    none of it, so any crew member reads as qualified
    while the register counts the requirement stated.
    Warning beside the blank system: the duty is
    readable, only its stated requirement is missing.
    """
    return core._shaped_family(store, schema, _is_required_cert, core._blank_text)


def padded_required_cert_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Required-certificate spellings padded with whitespace.

    A ``' traction'`` duty passes presence, yet no board
    filtering on ``traction`` will ever list it, and the
    duty is rostered as if it needed no certificate
    while the register counts the requirement stated.
    The vocabulary is CHECKed exact, so a padded
    spelling arrived after the checks were dropped.
    Error beside the padded side: requirement-based
    reports lose the duty while totals keep counting it
    assessed, the grouping lie at rostering scale.
    """
    return core._shaped_family(store, schema, _is_required_cert, core._padded_text)


# (family name, severity, runner) for the magnitude
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
MAGNITUDE_FAMILIES = (
    ("service_minute_out_of_range", "warning", service_minute_checks),
    ("closing_minute_out_of_range", "warning", closing_minute_checks),
    ("power_out_of_range", "warning", power_checks),
    ("weight_out_of_range", "warning", weight_checks),
    ("rate_out_of_range", "warning", rate_checks),
    ("declared_bp_out_of_range", "warning", declared_bp_checks),
    ("declared_percent_out_of_range", "warning", declared_percent_checks),
    ("points_out_of_range", "warning", points_checks),
    ("blank_required_cert", "warning", blank_required_cert_checks),
    ("padded_required_cert", "error", padded_required_cert_checks),
)

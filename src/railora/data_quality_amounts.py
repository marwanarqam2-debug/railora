"""Amount families: stated amounts past their declared top.

Beside the count families: a capital amount past the
ceiling every money register declares, an appraisal
ratio in tenths past its span, a scaled energy total
past the meter's top. Each column here carries a CHECK
span in its migration, so a stored value past it
arrived after the checks were dropped -- declared over
the column shapes the live schema exposes, counting
only, in a module sized under the guard from the
start. Where a negative side already belongs to the
money, minute, measure or tenths family claiming the
column, this leaf judges only the top; a declared
minimum no neighbour states is judged here beside it.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Capital and maintenance money, by the widest ceiling
# each spelling declares: amount, budget, estimated,
# estimated cost and actual cents each to 100000000000,
# narrower registers stating less. The negative side
# stays with negative_money where its tokens claim the
# spelling, and signed amount columns keep their sign;
# this family judges only the top a funding board sums.
MONEY_CEILINGS = {
    "amount_cents": 100000000000,
    "budget_cents": 100000000000,
    "estimated_cents": 100000000000,
    "estimated_cost_cents": 100000000000,
    "actual_cents": 100000000000,
}

_is_money_amount = core._named(*MONEY_CEILINGS)
_family = core._shaped_family


def money_amount_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Money amounts past the widest ceiling declared.

    A programme's budget, a candidate's estimated cost
    and a structure's actual cents are each CHECKed to
    100000000000 at their widest, the ceiling funding
    boards state a portfolio against. A stored amount
    past it is whole units in a cents column, yet a
    funding board reading the figure commits a century
    of capital to one scheme while the register counts
    it appraised. Warning beside the money: the scheme
    stays addressable, only its stated amount cannot
    be funded against.
    """
    return _family(
        store, schema, _is_money_amount, core._past_named_ceilings(MONEY_CEILINGS)
    )


# Appraisal tenths, by the widest ceiling each spelling
# declares: baseline, benefit-cost, measured and target
# tenths each to 100000, the freight target stating
# less. The negative side stays with tenths_out_of_range,
# whose suffix claims each spelling.
APPRAISAL_CEILINGS = {
    "baseline_tenths": 100000,
    "benefit_cost_tenths": 100000,
    "measured_tenths": 100000,
    "target_tenths": 100000,
}

_is_appraisal_tenths = core._named(*APPRAISAL_CEILINGS)


def appraisal_tenths_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Appraisal tenths past the widest ceiling declared.

    An improvement plan's baseline and target, a
    candidate's benefit-cost ratio and a freight
    measurement are each CHECKed to 100000 tenths at
    their widest, the span appraisal boards rank a
    scheme against. A stored ratio past the ceiling is
    hundredths in a tenths column, yet a board reading
    the figure funds the scheme ahead of every honest
    rival while the register counts it appraised.
    Warning beside the tenths: the scheme stays
    addressable, only its stated ratio cannot be
    ranked against.
    """
    return _family(
        store,
        schema,
        _is_appraisal_tenths,
        core._past_named_ceilings(APPRAISAL_CEILINGS),
    )


# Performance regime tenths, by the ceiling each column
# declares: cancellations to 1000, mean delay allowed
# to 6000, mean delay measured to 14400. The negative
# side stays with tenths_out_of_range, whose suffix
# claims each spelling; this family judges the top a
# regime board breaches against.
REGIME_CEILINGS = {
    "max_cancellation_tenths": 1000,
    "max_mean_delay_tenths": 6000,
    "mean_delay_tenths": 14400,
}

_is_regime_tenths = core._named(*REGIME_CEILINGS)


def regime_tenths_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Regime tenths past the ceiling each column declares.

    A performance regime's cancellation cap is CHECKed
    to 1000 tenths, its mean-delay cap to 6000 and a
    measured mean delay to 14400, the ceilings breach
    boards judge a period against. A stored cap past
    its ceiling is a share no service can breach, yet
    a board reading the figure passes a regime that
    failed every passenger while the register counts
    it governed. Warning beside the tenths: the regime
    stays addressable, only its stated cap cannot be
    breached against.
    """
    return _family(
        store, schema, _is_regime_tenths, core._past_named_ceilings(REGIME_CEILINGS)
    )


# Minute ceilings, by the top each column declares: a
# restriction expiry on the two-day clock to 2879, a
# drill duration and an attributed delay to 1440, a
# punctuality threshold to 60. Zero is forbidden where
# the span starts at one. The negative side stays with
# negative_minutes, whose suffix claims each spelling
# and whose bare ``minutes`` this round states beside
# them.
MINUTE_CEILINGS = {
    "expires_min": 2879,
    "duration_min": 1440,
    "minutes": 1440,
    "ppm_threshold_min": 60,
}

_is_minute_ceiling = core._named(*MINUTE_CEILINGS)


def minute_ceiling_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Minute amounts of zero where forbidden, or past top.

    A restriction's expiry is CHECKed to 2879 on the
    two-day clock, a drill's duration and an attributed
    delay to 1440, a regime's punctuality threshold to
    60, the ceilings clock and breach boards plot
    against. A stored expiry past its ceiling names no
    moment either day holds, yet a board reading the
    figure lifts a restriction that never expires while
    the register counts it imposed; a zero duration
    rehearses nothing. Warning beside the minutes: the
    row stays addressable, only its stated minute
    cannot be plotted.
    """
    return _family(
        store,
        schema,
        _is_minute_ceiling,
        core._zero_or_past_named_ceilings(
            MINUTE_CEILINGS, ("duration_min", "minutes", "ppm_threshold_min")
        ),
    )


# Vegetation treatment interval: CHECKed 1..90 days
# where stated. The negative side stays with
# negative_measure, whose ``_days`` suffix claims the
# spelling; what remains is a zero interval and one
# past every declared treatment cycle.
TREATMENT_CEILING = 90

_is_treatment_interval = core._named("treatment_interval_days")


def treatment_interval_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Treatment intervals of zero, or past ninety days.

    A weather plan's vegetation treatment interval is
    CHECKed 1..90 days, the cycle lineside boards
    schedule cutting against. A stored interval past
    the ceiling is a year written as one cycle, yet a
    board reading the figure leaves growth standing
    through leaf fall while the register counts the
    plan stated; a zero interval schedules treatment
    every day it claims to space. Warning beside the
    measure: the plan stays addressable, only its
    stated cycle cannot be scheduled against.
    """
    return _family(
        store, schema, _is_treatment_interval, core._zero_or_past(TREATMENT_CEILING)
    )


# Wagon volume: CHECKed to 10000000 litres. The
# negative side stays with negative_measure, whose
# ``_litres`` suffix claims the spelling; this family
# judges the top a loading board fills against.
VOLUME_CEILING = 10000000

_is_volume = core._named("volume_litres")


def volume_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Wagon volumes past the declared ten million litres.

    A wagon profile's volume is CHECKed 0..10000000
    litres, the capacity loading boards fill a consist
    against. A stored volume past the ceiling is
    millilitres in a litres column, yet a board reading
    the figure loads one wagon as a whole train while
    the register counts it profiled. Warning beside
    the measure: the wagon stays addressable, only its
    stated volume cannot be loaded against.
    """
    return _family(store, schema, _is_volume, core._past_ceiling(VOLUME_CEILING))


# Scaled amounts, by the ceiling each column declares:
# cumulative and regenerated milli-kilowatt-hours to
# 1000000000000, quantity and regenerated milli-units
# to 1000000000, fuel milli-litres to 100000000000.
# Zero is forbidden where the span starts at one. The
# negative side stays with the scaled-measure, quantity
# or measure family whose suffix claims each spelling.
SCALED_CEILINGS = {
    "cumulative_milli_kwh": 1000000000000,
    "regenerated_milli_kwh": 1000000000000,
    "quantity_milli": 1000000000,
    "regenerated_milli": 1000000000,
    "capacity_milli_litres": 100000000000,
    "reorder_milli_litres": 100000000000,
    "quantity_milli_litres": 100000000000,
}

_is_scaled_amount = core._named(*SCALED_CEILINGS)


def scaled_amount_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Scaled amounts of zero where forbidden, or past top.

    A feeder meter's cumulative milli-kilowatt-hours are
    CHECKed to 1000000000000, a fuel tank's capacity
    milli-litres to 100000000000, the ceilings settlement
    and fuel boards state a total against. A stored
    total past its ceiling is whole units in a milli
    column, yet a settlement board reading the figure
    bills a fleet's year to one feeder while the
    register counts it metered; a zero tank capacity
    holds nothing it claims to hold. Warning beside
    the scaled measure: the asset stays addressable,
    only its stated amount cannot be settled against.
    """
    return _family(
        store,
        schema,
        _is_scaled_amount,
        core._zero_or_past_named_ceilings(
            SCALED_CEILINGS,
            ("quantity_milli", "capacity_milli_litres", "quantity_milli_litres"),
        ),
    )


# Declared minima no neighbour states, by the floor
# each column declares: a group request seats at least
# two, a component life, a stock movement, an expected
# quantity and a points award each at least one. The
# negative side stays with the measure or scaled family
# claiming the spelling -- bare ``points`` stated beside
# the measure suffixes this round -- so this family
# judges the present value under its floor alone.
MINIMUM_FLOORS = {
    "seats_requested": 2,
    "life_days": 1,
    "quantity_kg": 1,
    "expected_milli": 1,
    "points": 1,
}

_is_minimum = core._named(*MINIMUM_FLOORS)


def minimum_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Stated amounts below the minimum each column declares.

    A group request's seats are CHECKed at least two, a
    component's life and a points award at least one,
    the floors booking and award boards state a claim
    against. A stored request for one seat is a group
    of nobody, yet a booking board reading the figure
    holds group inventory for a solo traveller while
    the register counts it requested; a zero life
    expires the component it claims to last. Warning
    beside the measure: the row stays addressable, only
    its stated amount cannot be claimed against.
    """
    return _family(store, schema, _is_minimum, core._below_named_floors(MINIMUM_FLOORS))


_is_target_measure = core._named("target_measure")


def blank_target_measure_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Target-measure columns filled in with blank text.

    An improvement plan states its target measure --
    right time, punctuality, cancellations, mean delay
    -- from a CHECK vocabulary with no blank member, and
    breach boards group plans by exactly that word. A
    blank measure claims a plan will move a number and
    records none of which, so the plan reads as governed
    while no punctuality, cancellation or delay figure
    was ever named. Warning beside the blank scenario:
    the plan is readable, only its stated measure is
    missing.
    """
    return _family(store, schema, _is_target_measure, core._blank_text)


def padded_target_measure_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Target-measure spellings padded with whitespace.

    A ``' ppm'`` plan passes presence, yet no board
    filtering on ``ppm`` will ever list it, and the
    regime is replanned as if punctuality had no plan
    while the register counts the measure stated. The
    vocabulary is CHECKed exact, so a padded spelling
    arrived after the checks were dropped. Error beside
    the padded scenario: measure-based reports lose the
    plan while totals keep counting it governed, the
    grouping lie at regime scale.
    """
    return _family(store, schema, _is_target_measure, core._padded_text)


# (family name, severity, runner) for the amount
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
AMOUNT_FAMILIES = (
    ("money_amount_out_of_range", "warning", money_amount_checks),
    ("appraisal_tenths_out_of_range", "warning", appraisal_tenths_checks),
    ("regime_tenths_out_of_range", "warning", regime_tenths_checks),
    ("minute_ceiling_out_of_range", "warning", minute_ceiling_checks),
    ("treatment_interval_out_of_range", "warning", treatment_interval_checks),
    ("volume_out_of_range", "warning", volume_checks),
    ("scaled_amount_out_of_range", "warning", scaled_amount_checks),
    ("minimum_out_of_range", "warning", minimum_checks),
    ("blank_target_measure", "warning", blank_target_measure_checks),
    ("padded_target_measure", "error", padded_target_measure_checks),
)

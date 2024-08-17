"""Range families: stored values outside the range declared.

Beside the span families: a chainage past the end of any
line the register can mean, a seat count no consist can
hold, an axle load past what the track is declared for.
Each column here carries a CHECK range in its migration,
so a stored value outside it arrived after the checks
were dropped -- declared over the column shapes the live
schema exposes, counting only, in a module sized under
the guard from the start.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

_is_chainage = core._named("chainage_m", "start_chainage_m", "end_chainage_m")


def chainage_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Chainages past the declared 500000 metre ceiling.

    A section's and a structure's chainage are CHECKed
    0..500000 m: where along the line the asset sits. A
    stored 5000000 is millimetres in a metre column, or a
    grid reference written as a distance, and every board
    ordering assets along the line files it past the
    terminus while the register counts it located.
    Warning beside the negative measures: the asset stays
    addressable, only its stated place cannot be trusted,
    and only the owning register can say whether the
    survey or the unit was wrong.
    """
    return core._shaped_family(store, schema, _is_chainage, core._past_ceiling(500000))


# Seat counts, by the ceiling each column declares: a
# vehicle's own seats, a diagram's planned and actual
# seats, a requirement and a quota. The negative side
# stays with negative_measure, whose _seats suffix judges
# each below zero; this family judges the top.
SEAT_CEILINGS = {
    "seats": 1000,
    "planned_seats": 5000,
    "actual_seats": 5000,
    "required_seats": 5000,
    "seats_before": 5000,
    "seats_after": 5000,
    "quota_seats": 10000,
}

_is_seat_count = core._named(*SEAT_CEILINGS)


def seat_count_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Seat counts past the ceiling each column declares.

    A vehicle's seats are CHECKed 0..1000 and a diagram's
    planned seats 0..5000, the consists the capacity
    boards sum. A stored count past its ceiling -- a
    fleet total written into one leg, a stray digit --
    overstates every capacity judgement over the leg
    while the diagram counts it covered. Warning beside
    the planned units: the leg stays addressable, only
    its stated capacity cannot be read, and only the
    diagram register can say whether a passenger count
    was written into a seat column.
    """
    return core._shaped_family(
        store, schema, _is_seat_count, core._past_named_ceilings(SEAT_CEILINGS)
    )


# Axle loads in tenths of a tonne, by the span each
# column declares: a structure's stated load and the
# heaviest axle a route admits, whose floor is the
# lightest limit a register can mean.
AXLE_LOAD_SPANS = {"axle_load_tenths_t": (0, 400), "max_axle_tenths_t": (50, 400)}

_is_axle_load = core._named(*AXLE_LOAD_SPANS)


def axle_load_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Axle loads outside the span each column declares.

    Axle loads are CHECKed to 400 tenths of a tonne --
    forty tonnes an axle -- and a route's admitted
    maximum no lower than 50. A stored 4000 is kilograms
    in a tenths column, and a maximum of 5 bars every
    unit from the route, yet a gauging board matching
    stock to routes by axle load either offers the route
    to stock that will damage it or bars it outright.
    Warning beside the gauge: the structure stays
    addressable, only its stated loading cannot be read.
    """
    return core._shaped_family(
        store, schema, _is_axle_load, core._outside_named_spans(AXLE_LOAD_SPANS)
    )


# Timetable buffers in minutes, by the ceiling each
# column declares: the recovery allowance on one path
# and the totals a capacity study sums over a pattern.
BUFFER_CEILINGS = {"buffer_min": 60, "min_buffer_min": 10000, "total_buffer_min": 10000}

_is_buffer = core._named(*BUFFER_CEILINGS)


def buffer_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Timetable buffers past the ceiling each column declares.

    A path's buffer is CHECKed 0..60 minutes, the
    recovery allowance a timetable can honestly carry,
    and a study's buffer totals 0..10000. A stored 600
    is seconds in a minute column, and a capacity board
    summing buffers over the pattern reads resilience
    the timetable never had while the study counts the
    pattern robust. Warning beside the headway: the
    pattern stays addressable, only its stated recovery
    cannot be trusted to absorb the delay it promises.
    """
    return core._shaped_family(
        store, schema, _is_buffer, core._past_named_ceilings(BUFFER_CEILINGS)
    )


_is_advance_days = core._named("advance_min_days", "advance_max_days")


def advance_days_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Advance-booking windows past the declared 365 days.

    A fare's advance window is CHECKed 0..365 days: how
    far ahead of travel the fare may be sold. A stored
    3650 is a decade in a day column, and a booking board
    opening the fare a year early sells travel the
    timetable has not declared while the fare register
    counts the window stated. Warning beside the
    inspection interval: the fare stays addressable,
    only its stated selling window cannot be read, and
    only the fare register can say whether hours were
    written into a day column.
    """
    return core._shaped_family(store, schema, _is_advance_days, core._past_ceiling(365))


# Heights, by the span each column declares: a
# structure's height, the tallest vehicle a route
# admits and a vehicle's own height, in the units each
# spelling states.
HEIGHT_SPANS = {
    "height_mm": (0, 6000),
    "max_height_mm": (2000, 10000),
    "vehicle_height_mm": (1000, 10000),
    "height_m": (1, 1000),
}

_is_height = core._named(*HEIGHT_SPANS)


def height_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Heights outside the span each column declares.

    A structure's height is CHECKed 0..6000 mm, a
    vehicle's 1000..10000 mm and a mast's 1..1000 m. A
    stored height outside its span -- metres in a
    millimetre column, a chainage in a height column --
    files the asset apart on every gauging board, which
    either bars stock that fits or offers a route to
    stock that will strike it. Warning beside the
    clearance: the asset stays addressable by its code,
    only its stated height cannot be read, and only the
    owning register can say whether the survey or the
    unit was wrong.
    """
    return core._shaped_family(
        store, schema, _is_height, core._outside_named_spans(HEIGHT_SPANS)
    )


_is_condition_grade = core._named("condition_grade")


def blank_condition_grade_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Condition grades filled in with blank text.

    A structure and a feeder each state their condition
    -- good, fair, poor, critical -- from a CHECK
    vocabulary with no blank member, and renewal boards
    split the estate by exactly that word. A blank grade
    claims the asset was assessed and records none of
    it, so it falls out of every per-condition list
    while the register counts it inspected. Warning
    beside the blank system: the row is readable, only
    its stated condition is missing.
    """
    return core._shaped_family(store, schema, _is_condition_grade, core._blank_text)


def padded_condition_grade_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Condition grade spellings padded with whitespace.

    A ``' poor'`` structure passes presence, yet no
    board filtering on ``poor`` will ever list it, and a
    renewal programme is planned as if the structure
    were sound while the register counts it assessed.
    The vocabulary is CHECKed exact, so a padded
    spelling arrived after the checks were dropped.
    Error beside the padded system: condition-based
    reports lose the row while totals keep counting it
    inspected, the grouping lie at renewal scale.
    """
    return core._shaped_family(store, schema, _is_condition_grade, core._padded_text)


# (family name, severity, runner) for the range families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
RANGES_FAMILIES = (
    ("chainage_out_of_range", "warning", chainage_checks),
    ("seat_count_out_of_range", "warning", seat_count_checks),
    ("axle_load_out_of_range", "warning", axle_load_checks),
    ("buffer_out_of_range", "warning", buffer_checks),
    ("advance_days_out_of_range", "warning", advance_days_checks),
    ("height_out_of_range", "warning", height_checks),
    ("blank_condition_grade", "warning", blank_condition_grade_checks),
    ("padded_condition_grade", "error", padded_condition_grade_checks),
)

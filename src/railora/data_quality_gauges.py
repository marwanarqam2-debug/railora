"""Gauge families: tallies and forces past their declared top.

Beside the reading families: a gateline count past the
million its register declares, a brake force no wagon
inspection can state, a feeder current past every section
rating. Each column here carries a CHECK span in its
migration, so a stored value past it arrived after the
checks were dropped -- declared over the column shapes
the live schema exposes, counting only, in a module sized
under the guard from the start. Where a negative side
already belongs to the tally or scaled-measure family
claiming the column, this leaf judges only the top; a
gauge with no such neighbour is judged whole.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Gateline and crowd tallies, by the ceiling each column
# declares: entries, exits and rejected tickets at a
# gateline, a counted headcount on a platform, each to
# 1000000. The negative side stays with negative_tally,
# which claims each spelling by name; this family judges
# the top a crowd board sums.
TALLY_CEILINGS = {
    "entries": 1000000,
    "exits": 1000000,
    "headcount": 1000000,
    "rejected": 1000000,
}

_is_tally_gauge = core._named(*TALLY_CEILINGS)
_family = core._shaped_family


def tally_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Gateline tallies past the million each column declares.

    A gateline count is CHECKed to 1000000 entries, exits
    and rejected tickets, and a crowd headcount the same,
    the ceilings staffing boards divide by platform area.
    A stored tally past its ceiling is a cumulative total
    written as one count, yet a crowd board reading the
    figure evacuates a quiet concourse while the register
    counts the count observed. Warning beside the tally:
    the count stays addressable, only its stated crowd
    cannot be staffed against.
    """
    return _family(
        store, schema, _is_tally_gauge, core._past_named_ceilings(TALLY_CEILINGS)
    )


# Forces, by the ceiling each column declares: a wagon's
# brake force to 10000 kN, a contact wire's uplift force
# to 1000 N. The negative side stays with
# negative_scaled_measure, whose ``_kn`` suffix and named
# electrical magnitudes judge each below zero.
FORCE_CEILINGS = {
    "brake_force_kn": 10000,
    "uplift_force_n": 1000,
}

_is_force = core._named(*FORCE_CEILINGS)


def force_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Brake and uplift forces past the ceiling each declares.

    A wagon inspection's brake force is CHECKed to 10000
    kN and a pantograph inspection's uplift force to
    1000 N, the ceilings braking and contact boards judge
    a vehicle against. A stored force past its ceiling
    is newtons in a kilonewton column, yet a braking
    board reading the figure clears a wagon whose brakes
    were never proved while the register counts it
    inspected. Warning beside the scaled measure: the
    inspection stays addressable, only its stated force
    cannot be cleared against.
    """
    return _family(store, schema, _is_force, core._past_named_ceilings(FORCE_CEILINGS))


# Feeder current: a section's maximum current, CHECKed
# to 20000 A on the section register and to 10000 on a
# unit, so the widest declared ceiling is judged. The
# negative side stays with negative_scaled_measure,
# whose named electrical magnitudes claim the spelling.
CURRENT_CEILING = 20000

_is_current = core._named("max_current_a")


def current_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Feeder currents past the widest ceiling declared.

    A power section's maximum current is CHECKed to
    20000 A and a unit's to 10000, the ratings load-flow
    boards allocate paths against. A stored current past
    the widest ceiling is milliamps written as amps, yet
    a load board reading the figure paths a second
    freight over a feeder that would trip while the
    register counts the section rated. Warning beside
    the voltage: the section stays addressable, only its
    stated current cannot be allocated against.
    """
    return _family(store, schema, _is_current, core._past_ceiling(CURRENT_CEILING))


# Retail area: a unit's floor area, CHECKed 1..100000
# square metres. The negative side stays with
# negative_scaled_measure, whose ``_sqm`` suffix judges
# below zero; what remains is the zero naming no unit
# and the figure past every declared letting.
AREA_CEILING = 100000

_is_area = core._named("area_sqm")


def area_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Retail areas of zero or past the declared ceiling.

    A station retail unit's area is CHECKed 1..100000
    square metres, the span rent boards price a letting
    against. A stored area past the ceiling is square
    centimetres in a metre column, yet a rent board
    reading the figure values a kiosk as a terminus
    while the register counts the unit let; a zero area
    lets a unit that occupies nothing. Warning beside
    the scaled measure: the letting stays addressable,
    only its stated area cannot be priced.
    """
    return _family(store, schema, _is_area, core._zero_or_past(AREA_CEILING))


# Delay minutes: the signed minute the negative-minutes
# family deliberately leaves alone, because early is a
# fact. Bounded registers CHECK it to 720, 1440 or
# 10000 minutes by scope, so the widest declared
# ceiling is judged and the signed side stays honest.
DELAY_CEILING = 10000

_is_delay = core._named("delay_min")


def delay_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Delay minutes past the widest ceiling declared.

    A running record's delay is CHECKed within 10000
    minutes at its widest, and a prediction's within a
    day either way, the spans punctuality boards average
    a route against. A stored delay past the widest
    ceiling is seconds written as minutes, yet a
    punctuality board reading the figure writes off a
    route for a week that never happened while the
    register counts the service run. Warning beside the
    signed minute: the record stays addressable, only
    its stated delay cannot be averaged.
    """
    return _family(store, schema, _is_delay, core._past_ceiling(DELAY_CEILING))


# Tunnel test measurements: a measured value CHECKed
# 0..100000000 beside its unit, airflow and lux sharing
# one shape. No suffix family claims the spelling, so
# the whole declared span is judged here.
MEASURED_SPAN = (0, 100000000)

_is_measured = core._named("measured_value")


def measured_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Tunnel measurements outside the declared span.

    A tunnel system test's measured value is CHECKed
    0..100000000 beside the unit that gives it meaning,
    the span ventilation and lighting boards pass a
    system against. A stored value past the ceiling is
    a cumulative counter written as one reading, yet a
    safety board reading the figure passes a tunnel
    whose fans were never proved while the register
    counts the system tested. Warning beside the
    system: the test stays addressable, only its stated
    measurement cannot be passed against.
    """
    return _family(store, schema, _is_measured, core._outside_span(*MEASURED_SPAN))


# Refund tier hours: the hours before departure a tier
# starts at, CHECKed 0..8760, a year of hours. No
# suffix family claims the spelling, so the whole
# declared span is judged here, negative side included.
HOURS_SPAN = (0, 8760)

_is_hours = core._named("min_hours")


def hours_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Refund tier hours outside the declared span.

    A refund policy tier's minimum hours is CHECKed
    0..8760, the ladder refund boards price a surrender
    against. A stored figure past the ceiling is
    minutes written as hours, yet a refund board
    reading it refuses every surrender inside a year
    while the register counts the tier stated. Warning
    beside the advance days: the tier stays
    addressable, only its stated threshold cannot be
    refunded against.
    """
    return _family(store, schema, _is_hours, core._outside_span(*HOURS_SPAN))


# Fare bucket rank: CHECKed 1..20 in the bucket
# register. The non-positive position family claims
# zero and below beside the platform; this family
# judges the top that family leaves open.
RANK_CEILING = 20

_is_rank = core._named("rank")


def rank_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Fare bucket ranks past the declared ceiling.

    A fare bucket's rank is CHECKed 1..20, the ladder
    revenue boards open and close buckets by. A stored
    rank past the ceiling is a bucket code's number
    written as its rank, yet a revenue board reading
    the figure holds the cheapest bucket shut behind
    nineteen that do not exist while the register
    counts it ranked. Warning beside the position: the
    bucket stays addressable, only its stated rank
    cannot be opened against.
    """
    return _family(store, schema, _is_rank, core._past_ceiling(RANK_CEILING))


_is_phenomenon = core._named("phenomenon", "trigger_phenomenon")


def blank_phenomenon_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Phenomenon columns filled in with blank text.

    A weather reading states its phenomenon -- wind,
    rain, snow, ice, heat, fog, leaf fall, flood -- and
    a seasonal plan its trigger phenomenon, each from a
    CHECK vocabulary with no blank member, and weather
    boards group restrictions by exactly that word. A
    blank phenomenon claims a reading was taken and
    records none of what was read, so the restriction
    reads as weather-driven while no wind, flood or
    frost was ever named. Warning beside the blank
    mitigation: the reading is readable, only its
    stated weather is missing.
    """
    return _family(store, schema, _is_phenomenon, core._blank_text)


def padded_phenomenon_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Phenomenon spellings padded with whitespace.

    A ``' fog'`` reading passes presence, yet no board
    filtering on ``fog`` will ever list it, and the
    line is replanned as if visibility were clear while
    the register counts the phenomenon stated. The
    vocabulary is CHECKed exact, so a padded spelling
    arrived after the checks were dropped. Error beside
    the padded mitigation: phenomenon-based reports
    lose the reading while totals keep counting it
    observed, the grouping lie at weather scale.
    """
    return _family(store, schema, _is_phenomenon, core._padded_text)


# (family name, severity, runner) for the gauge
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
GAUGE_FAMILIES = (
    ("tally_out_of_range", "warning", tally_checks),
    ("force_out_of_range", "warning", force_checks),
    ("current_out_of_range", "warning", current_checks),
    ("area_out_of_range", "warning", area_checks),
    ("delay_out_of_range", "warning", delay_checks),
    ("measured_value_out_of_range", "warning", measured_checks),
    ("min_hours_out_of_range", "warning", hours_checks),
    ("rank_out_of_range", "warning", rank_checks),
    ("blank_phenomenon", "warning", blank_phenomenon_checks),
    ("padded_phenomenon", "error", padded_phenomenon_checks),
)

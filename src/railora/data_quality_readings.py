"""Reading families: stored readings past the span declared.

Beside the magnitude families: a gust no anemometer on the
estate can state, a temperature outside the sixty degrees
either way the weather register declares, rain past every
gauge, a river higher than its flood threshold can mean.
Each column here carries a CHECK span in its migration, so
a stored value outside it arrived after the checks were
dropped -- declared over the column shapes the live schema
exposes, counting only, in a module sized under the guard
from the start. Where a negative side already belongs to
the measure, scaled-measure or tenths family claiming the
column, this leaf judges only the top; a signed reading
with no such neighbour is judged whole.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Wind readings, by the ceiling each column declares: a
# sustained wind to 300 km/h, a gust and a restriction's
# gust threshold to 350. The negative side stays with
# negative_measure, whose ``_kmh`` suffix judges each
# below zero; the speed family deliberately leaves weather
# readings out, so the top is judged here and only here.
WIND_CEILINGS = {
    "gust_at_least_kmh": 350,
    "gust_kmh": 350,
    "wind_kmh": 300,
}

_is_wind = core._named(*WIND_CEILINGS)


def wind_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Wind readings past the ceiling each column declares.

    A forecast wind is CHECKed to 300 km/h and a gust to
    350, the ceilings restriction boards trigger closures
    against. A stored gust of 3500 is a reading in tenths
    written whole, yet a restriction board comparing the
    figure closes the line for a storm that never blew
    while the register counts the reading observed.
    Warning beside the declared speed: the reading stays
    addressable, only its stated wind cannot be triggered
    against, and only the weather register can say
    whether the unit or the storm was wrong.
    """
    return core._shaped_family(store, schema, _is_wind, core._past_named_ceilings(WIND_CEILINGS))


# Temperature readings in tenths of a degree, by the span
# each column declares: an observed temperature and a
# restriction's at-least and at-most thresholds, each
# -600..600. The tenths family excludes ``temp_`` columns
# by prefix because frost is signed; that leaves both
# ends of the declared span to this family.
TEMPERATURE_COLUMNS = ("temp_at_least_tenths", "temp_at_most_tenths", "temp_tenths_c")
TEMPERATURE_SPAN = (-600, 600)

_is_temperature = core._named(*TEMPERATURE_COLUMNS)


def temperature_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Temperatures outside the declared -600..600 tenths.

    A weather reading is CHECKed -600..600 tenths of a
    degree, sixty either way, and a heat or ice
    restriction's thresholds the same. A stored 3500 is
    hundredths written as tenths, yet a restriction board
    comparing the figure imposes a heat cap in midwinter
    while the register counts the threshold stated.
    Warning beside the tenths: the reading stays
    addressable, only its stated temperature cannot be
    compared, and only the weather register can say
    whether the scale or the season was wrong.
    """
    return core._shaped_family(
        store, schema, _is_temperature, core._outside_span(*TEMPERATURE_SPAN)
    )


# Precipitation readings in tenths of a millimetre, by
# the ceiling each column declares: observed rain and a
# restriction's at-least threshold, each to 20000. The
# negative side stays with the tenths family, whose
# suffix judges each below zero; this family judges the
# top the tenths family leaves open.
PRECIPITATION_CEILINGS = {
    "precip_at_least_tenths_mm": 20000,
    "precip_tenths_mm": 20000,
}

_is_precipitation = core._named(*PRECIPITATION_CEILINGS)


def precipitation_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Precipitation past the ceiling each column declares.

    Observed rain is CHECKed to 20000 tenths of a
    millimetre, two metres of rain, and a flood
    restriction's threshold the same. A stored figure
    past the ceiling is a cumulative total written as
    one reading, yet a restriction board comparing it
    floods the line on paper while the register counts
    the reading observed. Warning beside the river
    level: the reading stays addressable, only its
    stated rain cannot be thresholded against.
    """
    return core._shaped_family(
        store, schema, _is_precipitation, core._past_named_ceilings(PRECIPITATION_CEILINGS)
    )


# (family name, severity, runner) for the reading
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
READING_FAMILIES = (
    ("wind_out_of_range", "warning", wind_checks),
    ("temperature_out_of_range", "warning", temperature_checks),
    ("precipitation_out_of_range", "warning", precipitation_checks),
)

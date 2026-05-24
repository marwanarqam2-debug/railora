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
# negative side stays with negative_measure, whose
# ``_mm`` suffix judges each below zero; this family
# judges the top that family leaves open.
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


# Ground cover, by the ceiling each column declares:
# snow depth to 500 cm, vegetation height to 3000. The
# negative side stays with negative_scaled_measure,
# whose ``_cm`` suffix judges each below zero; this
# family judges the top a clearance board reads.
GROUND_COVER_CEILINGS = {
    "snow_cm": 500,
    "vegetation_height_cm": 3000,
}

_is_ground_cover = core._named(*GROUND_COVER_CEILINGS)


def ground_cover_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Snow and vegetation past the ceiling each declares.

    A snow reading is CHECKed to 500 cm and a vegetation
    height to 3000, the ceilings clearance and leaf-fall
    boards judge a section against. A stored snow depth
    of 5000 is millimetres in a centimetre column, yet a
    winter board reading the figure ploughs a section
    under five metres of imagined snow while the
    register counts the depth observed. Warning beside
    the precipitation: the inspection stays addressable,
    only its stated cover cannot be cleared against.
    """
    return core._shaped_family(
        store, schema, _is_ground_cover, core._past_named_ceilings(GROUND_COVER_CEILINGS)
    )


# Visibility, by the ceiling each column declares: a
# weather visibility to 100000 m, a crossing sighting
# distance to 5000. The negative side stays with
# negative_measure, whose ``_m`` suffix judges each
# below zero; the sight-distance family claims its own
# spellings, so these two are judged here.
VISIBILITY_CEILINGS = {
    "sighting_m": 5000,
    "visibility_m": 100000,
}

_is_visibility = core._named(*VISIBILITY_CEILINGS)


def visibility_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Visibility past the ceiling each column declares.

    A fog reading's visibility is CHECKed to 100000 m
    and a crossing's sighting distance to 5000, the
    ceilings fog and crossing-risk boards judge against.
    A stored visibility past its ceiling is a chainage
    written as a sighting, yet a fog board reading the
    figure lifts restrictions in a whiteout while the
    register counts the visibility observed. Warning
    beside the sight distance: the reading stays
    addressable, only its stated visibility cannot be
    restricted against.
    """
    return core._shaped_family(
        store, schema, _is_visibility, core._past_named_ceilings(VISIBILITY_CEILINGS)
    )


# Adhesion risk, by the span each column declares: an
# observed risk and a restriction's at-least threshold,
# each 0..100. No suffix family claims these spellings,
# so the whole declared span is judged here, negative
# side included.
ADHESION_COLUMNS = ("adhesion_risk", "adhesion_risk_at_least")
ADHESION_SPAN = (0, 100)

_is_adhesion = core._named(*ADHESION_COLUMNS)


def adhesion_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Adhesion risks outside the declared 0..100 span.

    A leaf-fall reading's adhesion risk is CHECKed
    0..100 and a treatment restriction's threshold the
    same, the span sanding boards rank sections by. A
    stored risk of 900 is a score summed across sections
    written as one, yet a sanding board ranking by the
    figure treats one section and starves the rest
    while the register counts the risk observed. Warning
    beside the score: the reading stays addressable,
    only its stated risk cannot be ranked.
    """
    return core._shaped_family(store, schema, _is_adhesion, core._outside_span(*ADHESION_SPAN))


# Water levels, by the ceiling each column declares: a
# river level and the flood threshold it is judged
# against, each to 50000 mm. The negative side stays
# with negative_measure, whose ``_mm`` suffix judges
# each below zero; this family judges the top.
WATER_LEVEL_CEILINGS = {
    "river_level_mm": 50000,
    "threshold_mm": 50000,
}

_is_water_level = core._named(*WATER_LEVEL_CEILINGS)


def water_level_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """River levels past the ceiling each column declares.

    A flood watch's river level is CHECKed to 50000 mm
    and its threshold the same, the pair a flood board
    subtracts to state the margin. A stored level past
    the ceiling is a chainage in a level column, yet a
    flood board reading the figure evacuates a dry
    valley while the register counts the level watched.
    Warning beside the precipitation: the watch stays
    addressable, only its stated level cannot be
    margined against its threshold.
    """
    return core._shaped_family(
        store, schema, _is_water_level, core._past_named_ceilings(WATER_LEVEL_CEILINGS)
    )


# Carbon readings, by the ceiling each column declares:
# contact-wire carbon wear to 1000 tenths of a
# millimetre, carbon grams per unit to 100000. The
# negative side stays with the measure and scaled-measure
# families, whose suffixes judge each below zero.
CARBON_CEILINGS = {
    "carbon_grams_per_unit": 100000,
    "carbon_tenths_mm": 1000,
}

_is_carbon = core._named(*CARBON_CEILINGS)


def carbon_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Carbon readings past the ceiling each column declares.

    A pantograph carbon strip's wear is CHECKed to 1000
    tenths of a millimetre and a unit's carbon grams to
    100000, the ceilings renewal and emissions boards
    judge against. A stored wear past its ceiling is a
    whole strip written as its wear, yet a renewal board
    reading the figure condemns a sound strip while the
    register counts it inspected. Warning beside the
    scaled measure: the strip stays addressable, only
    its stated wear cannot be renewed against.
    """
    return core._shaped_family(
        store, schema, _is_carbon, core._past_named_ceilings(CARBON_CEILINGS)
    )


_is_mitigation = core._named("mitigation")


def blank_mitigation_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Mitigation columns filled in with blank text.

    A diagram shortfall states its mitigation -- none,
    step up, strengthen, accept, cancel the service --
    from a CHECK vocabulary with no blank member, and
    planning boards group shortfalls by exactly that
    word. A blank mitigation claims the shortfall was
    answered and records none of it, so the shortfall
    reads as handled while no crew, unit or cancellation
    was ever arranged. Warning beside the blank
    required certificate: the shortfall is readable,
    only its stated answer is missing.
    """
    return core._shaped_family(store, schema, _is_mitigation, core._blank_text)


def padded_mitigation_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Mitigation spellings padded with whitespace.

    A ``' step_up'`` shortfall passes presence, yet no
    board filtering on ``step_up`` will ever list it,
    and the diagram is replanned as if the shortfall
    needed no extra unit while the register counts the
    mitigation stated. The vocabulary is CHECKed exact,
    so a padded spelling arrived after the checks were
    dropped. Error beside the padded required
    certificate: mitigation-based reports lose the
    shortfall while totals keep counting it answered,
    the grouping lie at diagram scale.
    """
    return core._shaped_family(store, schema, _is_mitigation, core._padded_text)


# (family name, severity, runner) for the reading
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
READING_FAMILIES = (
    ("wind_out_of_range", "warning", wind_checks),
    ("temperature_out_of_range", "warning", temperature_checks),
    ("precipitation_out_of_range", "warning", precipitation_checks),
    ("ground_cover_out_of_range", "warning", ground_cover_checks),
    ("visibility_out_of_range", "warning", visibility_checks),
    ("adhesion_out_of_range", "warning", adhesion_checks),
    ("water_level_out_of_range", "warning", water_level_checks),
    ("carbon_out_of_range", "warning", carbon_checks),
    ("blank_mitigation", "warning", blank_mitigation_checks),
    ("padded_mitigation", "error", padded_mitigation_checks),
)

"""Span families: stored values outside the span declared.

Beside the limits families: a sight distance longer than any
crossing register declares, a daily traffic volume past the
ceiling its risk judgement was computed against, an inspection
interval longer than a decade. Each column here carries a
CHECK span in its migration, so a stored value outside it
arrived after the checks were dropped -- declared over the
column shapes the live schema exposes, counting only, in a
module sized under the guard from the start.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

_is_sight_distance = core._named("sight_distance_m")


def sight_distance_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Sight distances past the declared 5000 metre ceiling.

    A crossing's and a sighting assessment's sight distance
    are CHECKed 0..5000 m: how far along the line a road
    user or a driver can see. A stored 50000 is the same
    figure in centimetres, or a chainage written into the
    sighting column, and every risk board bucketing
    crossings by sighting files it as the safest crossing
    on the estate while the register still counts it
    assessed. Warning beside the negative measures: the
    crossing stays addressable, only its stated sighting
    cannot be trusted, and only the owning register can
    say whether the survey or the unit was wrong.
    """
    return core._shaped_family(store, schema, _is_sight_distance, core._past_ceiling(5000))


# Daily traffic volumes, by the ceiling each column
# declares: trains through a crossing in a day, and road
# vehicles over it. The negative side stays with
# negative_quantity, whose per-day suffix judges both
# below zero; this family judges the top of each span.
TRAFFIC_CEILINGS = {"trains_per_day": 2000, "road_vehicles_per_day": 200000}

_is_traffic_volume = core._named(*TRAFFIC_CEILINGS)


def _past_traffic_ceiling(column: str) -> str:
    """Past the daily ceiling the named traffic column declares."""
    return f'"{column}" > {TRAFFIC_CEILINGS[column]}'


def traffic_volume_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Daily traffic volumes past their declared ceilings.

    Trains per day are CHECKed 0..2000 and road vehicles
    per day 0..200000, the spans the crossing risk model
    was calibrated against. A stored volume past either
    ceiling -- an annual total written into a daily
    column, a stray digit -- inflates every exposure
    judgement that multiplies the two flows, so the
    crossing climbs the risk board on traffic it never
    carries while its own register counts it assessed.
    Warning beside the negative quantities: the crossing
    stays addressable, only its stated exposure cannot
    be read, and only the owning register can say
    whether the count or the period was wrong.
    """
    return core._shaped_family(store, schema, _is_traffic_volume, _past_traffic_ceiling)


_is_inspection_interval = core._named("inspection_interval_days", "test_interval_days")


def inspection_interval_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Inspection intervals outside the declared 1..3650 days.

    Facility, crossing, structure and test intervals are
    CHECKed 1..3650 days: at least daily, at most once a
    decade. An interval of 0 makes every due-date board
    call the asset overdue the day it is inspected, and
    one of 36500 -- a decade in hours, or a stray digit --
    pushes the next inspection past every planning
    horizon while the register counts the asset on a
    stated cycle. Warning beside the negative measures:
    the asset stays addressable, only its stated cycle
    cannot be trusted to schedule the next visit.
    """
    return core._shaped_family(store, schema, _is_inspection_interval, core._zero_or_past(3650))


_is_clearance = core._named("clearance_mm")


def clearance_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Structure clearances outside the declared 2000..10000 mm.

    A structure's clearance is CHECKed 2000..10000 mm, from
    the tightest footbridge a person can pass under to the
    tallest span the register can mean. A clearance of 200
    is metres written into a millimetre column, and one of
    60000 is a length, yet a gauging board matching units
    to routes by clearance either bars the route or offers
    it to stock that will strike the structure. Warning
    beside the gauge: the structure stays addressable by
    its code, only its stated fit over the track cannot
    be read, and only the owning register can say whether
    the survey or the unit was wrong.
    """
    return core._shaped_family(store, schema, _is_clearance, core._below_floor_or_past(2000, 10000))


_is_contact_height = core._named("contact_height_mm")


def contact_height_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Contact wire heights outside the declared 3000..8000 mm.

    An overhead section's contact height is CHECKed
    3000..8000 mm, the span a pantograph can follow. A
    height of 550 is centimetres in a millimetre column,
    and one of 55000 is a chainage, yet an electrification
    board grouping sections by wire height files it apart
    while the estate total counts the section wired, and
    a unit diagrammed under it is planned against a wire
    it cannot touch. Warning beside the voltage: the
    section stays addressable, only its stated wire
    cannot be read as a height a train can draw from.
    """
    return core._shaped_family(
        store, schema, _is_contact_height, core._below_floor_or_past(3000, 8000)
    )


_is_planned_units = core._named("planned_units")


def planned_units_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Diagrammed unit counts outside the declared 1..20.

    A diagram leg's planned units are CHECKed 1..20: the
    consist the timetable promises. Zero units promises a
    service with no train, and fifty promises a consist
    no platform on the route can hold, yet a capacity
    board summing planned seats over the leg either
    understates the service to nothing or overstates it
    past the fleet while the diagram counts the leg
    covered. Warning beside the headway: the leg stays
    addressable, only its stated consist cannot be read,
    and only the diagram register can say whether a
    vehicle count was written into a unit column.
    """
    return core._shaped_family(store, schema, _is_planned_units, core._zero_or_past(20))


_is_system = core._named("system")


def blank_system_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """System columns filled in with blank text.

    A tunnel system and a protection fitment each state
    their system -- ventilation, fire detection, aws,
    etcs -- from a CHECK vocabulary with no blank member,
    and safety boards split the estate by exactly that
    word. A blank system claims the asset was classified
    and records none of it, so it falls out of every
    per-system list while the register counts it fitted.
    Warning beside the blank area: the row is readable,
    only its stated system is missing.
    """
    return core._shaped_family(store, schema, _is_system, core._blank_text)


def padded_system_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """System spellings padded with whitespace.

    A ``' aws'`` fitment passes presence, yet no board
    filtering on ``aws`` will ever list the unit, and a
    route requiring train protection is planned as if
    the unit were unfitted while the register counts it
    protected. The vocabularies are CHECKed exact, so a
    padded spelling arrived after the checks were
    dropped. Error beside the padded area: system-based
    reports lose the row while totals keep counting it
    fitted, the grouping lie at safety scale.
    """
    return core._shaped_family(store, schema, _is_system, core._padded_text)


# Percent, label and year families moved here from
# railora.data_quality when that module outgrew the size
# guard; the family table there still states them in
# catalogue order through these runners.


# A percent is a share, but not always of a whole: a first-class
# fare at 150% and overtime at time-and-a-half are legitimate,
# so only the sign is judged in general. Two percents are
# shares of a whole by definition -- an assessment score and a
# booking discount -- and those are bounded above as well.
BOUNDED_PERCENT_COLUMNS = ("score_percent", "discount_percent")


def percent_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Negative percents, and whole-shares over 100%."""
    return core._shaped_family(
        store,
        schema,
        lambda column: column.endswith("_percent"),
        lambda column: (
            core._outside_span(0, 100)(column)
            if column in BOUNDED_PERCENT_COLUMNS
            else core._below_zero(column)
        ),
    )


def blank_label_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Rows whose human label -- ``name`` or ``title`` -- is blank.

    A register row is addressed by code or reference, but it is
    read by its label in every list, board and report; a blank
    one renders as an unnamed entry an operator cannot tell
    from its neighbours. Warning rather than error: the row is
    still addressable, and only its register knows whether the
    label was ever required.
    """
    return core._shaped_family(
        store,
        schema,
        core._named("name", "title"),
        core._blank_or_absent,
    )


# A calendar-year column names a year a railway could record:
# a build year, a programme start, a renewal target. The span
# spelling is ``*_years`` and the rate spelling ``*_per_year``;
# neither is a year, and neither is judged here. The bounds
# match the contract validator's, stated once per layer.
YEAR_BOUNDS = (1800, 2200)


def implausible_year_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Calendar years outside the span a register can mean."""
    return core._shaped_family(
        store,
        schema,
        lambda column: (
            (column == "year" or column.endswith("_year")) and not column.endswith("_per_year")
        ),
        core._outside_span(*YEAR_BOUNDS),
    )


# (family name, severity, runner) for the span families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
SPANS_FAMILIES = (
    ("sight_distance_out_of_range", "warning", sight_distance_checks),
    ("traffic_volume_out_of_range", "warning", traffic_volume_checks),
    ("inspection_interval_out_of_range", "warning", inspection_interval_checks),
    ("clearance_out_of_range", "warning", clearance_checks),
    ("contact_height_out_of_range", "warning", contact_height_checks),
    ("planned_units_out_of_range", "warning", planned_units_checks),
    ("blank_system", "warning", blank_system_checks),
    ("padded_system", "error", padded_system_checks),
)

"""Limits families: engineering values past their declared limit.

Beside the bounds families: a speed no register declares a
train or a road vehicle may reach, a supply voltage past
every electrification limit the estate states, a track gauge
no wheelset in the fleet is built for. Each column here
carries a CHECK span in its migration, so a stored value
outside it arrived after the checks were dropped -- declared
over the column shapes the live schema exposes, counting
only, in a module sized under the guard from the start.
"""

from __future__ import annotations

from railora import values
from railora.data_quality_core import Schema, _blank_text, _padded_text, _shaped_family
from railora.store import Store

# Declared speed columns: every one is CHECKed inside
# 5..400 km/h (a section limit 5..350, a unit's maximum
# 10..350, a road speed 5..130, a weather cap 5..350, a
# train speed 5..400). Weather readings are deliberately
# absent: wind_kmh and gust_at_least_kmh state what the sky
# did, not what a vehicle may do, and their spans differ.
SPEED_COLUMNS = (
    "limit_kmh",
    "max_speed_kmh",
    "road_speed_kmh",
    "speed_cap_kmh",
    "train_speed_kmh",
)


def _is_speed(column: str) -> bool:
    return column in SPEED_COLUMNS


def _outside_speed(column: str) -> str:
    """Below every declared minimum or above every maximum.

    The negative side stays with negative_measure, which
    judges every ``*_kmh`` below zero; this family judges
    the speeds that are present yet no register declares:
    a crawl under 5 km/h stated as a limit, or a figure
    past the 400 km/h ceiling every span respects.
    """
    return f'("{column}" BETWEEN 0 AND 4) OR "{column}" > 400'


def speed_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Declared speeds outside every span the registers state.

    A section limit of 450 km/h is not an ambitious railway,
    it is a limit no timetable, braking curve or capacity
    judgement was ever computed against, and every board
    that buckets sections by speed files it apart while the
    route total still counts the section as operable. A
    limit of 2 km/h is the same lie at the other end: below
    the minimum every migration declares, it reads as a
    closure nobody declared. Warning beside the negative
    measures: the row stays addressable, only its stated
    speed cannot be trusted, and only the owning register
    can say whether a unit conversion was dropped.
    """
    return _shaped_family(store, schema, _is_speed, _outside_speed)


def _is_voltage(column: str) -> bool:
    return column in ("voltage_v", "supply_voltage_v")


def _past_voltage(column: str) -> str:
    """Past the 50 kV ceiling both voltage columns declare."""
    return f'"{column}" > 50000'


def voltage_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Supply voltages past the declared 50 kV ceiling.

    Both voltage columns are CHECKed at or below 50000 V --
    the highest electrification the estate declares. A
    feeder stated at 90000 V either names a supply no
    pantograph on the fleet can draw from, or a kilovolt
    figure written into a volt column, and every energy
    board grouping by supply voltage files it in a class of
    its own while the estate total counts it electrified.
    The negative side stays with the scaled measures; this
    family judges the top. Warning: the asset stays
    addressable, only its stated supply cannot be read.
    """
    return _shaped_family(store, schema, _is_voltage, _past_voltage)


def _is_gauge(column: str) -> bool:
    return column == "gauge_mm"


def _outside_gauge(column: str) -> str:
    """Outside the 600..3000 mm span the fleet declares."""
    return f'"{column}" NOT BETWEEN 600 AND 3000'


def gauge_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Track gauges outside the declared 600..3000 mm.

    A unit's gauge is CHECKed 600..3000 mm, from the
    narrowest industrial line to the broadest main line the
    register can mean. A gauge of 14350 is standard gauge
    with a stray digit, and a gauge of 0 is no railway at
    all, yet a compatibility board matching units to routes
    by gauge either drops the unit or offers it for work
    its wheelsets cannot run. Warning beside the structure
    grades: the unit stays addressable by its code, only
    its stated fit to the track cannot be read.
    """
    return _shaped_family(store, schema, _is_gauge, _outside_gauge)


def _is_headway(column: str) -> bool:
    return column == "headway_min"


def _outside_headway(column: str) -> str:
    """A headway of no minutes, or past the declared 120.

    The negative side stays with negative_minutes, which
    judges every ``*_min`` below zero; this family judges
    the zero that promises trains on top of each other and
    the span past two hours no service pattern declares.
    """
    return f'"{column}" = 0 OR "{column}" > 120'


def headway_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Service headways outside the declared 1..120 minutes.

    A pattern's headway is CHECKed 1..120: the interval the
    timetable promises between trains. A headway of 0
    promises every train at once, and one of 600 promises a
    service thinner than any pattern the register declares,
    yet a capacity board dividing the hour by the headway
    either divides by nothing or understates the route
    while the pattern still counts as a stated service.
    Warning beside the clock minutes: the pattern stays
    addressable, only its stated interval cannot be read.
    """
    return _shaped_family(store, schema, _is_headway, _outside_headway)


def _is_order_quantity(column: str) -> bool:
    return column == "qty"


def _outside_quantity(column: str) -> str:
    """Outside the 1..10 a catering line declares."""
    return f'"{column}" NOT BETWEEN 1 AND 10'


def order_quantity_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Catering line quantities outside the declared 1..10.

    A catering line's qty is CHECKed 1..10: one order line
    is one passenger's meal, not a pallet. A qty of 0 bills
    and loads nothing while the order counts the line as
    served, and a qty of 100 is a stock movement written
    into an order, inflating every covers board that sums
    the lines. Warning beside the tallies: the order stays
    addressable, only its stated quantity cannot be read,
    and only the catering register can say whether a group
    booking was flattened into one line.
    """
    return _shaped_family(store, schema, _is_order_quantity, _outside_quantity)


def _is_step_free_route(column: str) -> bool:
    return column == "step_free_route"


def blank_step_free_route_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Step-free route columns filled in with blank text.

    A station accessibility profile states its step-free
    route -- full, partial or none -- from a CHECK
    vocabulary with no blank member, and journey planners
    split stations by exactly that word. A blank route
    claims the profile was assessed and records none of
    it, so the station falls out of every step-free list
    while the accessibility register counts it profiled.
    Warning beside the blank area: the profile is
    readable, only its stated route is missing.
    """
    return _shaped_family(store, schema, _is_step_free_route, _blank_text)


def padded_step_free_route_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Step-free route spellings padded with whitespace.

    A ``' full'`` route passes presence, yet no planner
    filtering on ``full`` will ever list the station, and
    a wheelchair user is routed away from a station that
    could have served them while the register counts it
    step-free. The vocabulary is CHECKed exact, so a padded
    spelling arrived after the checks were dropped. Error
    beside the padded area: route-based reports lose the
    station while totals keep counting it profiled.
    """
    return _shaped_family(store, schema, _is_step_free_route, _padded_text)


# (family name, severity, runner) for the limits families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
LIMITS_FAMILIES = (
    ("speed_out_of_range", "warning", speed_checks),
    ("voltage_out_of_range", "warning", voltage_checks),
    ("gauge_out_of_range", "warning", gauge_checks),
    ("headway_out_of_range", "warning", headway_checks),
    ("order_quantity_out_of_range", "warning", order_quantity_checks),
    ("blank_step_free_route", "warning", blank_step_free_route_checks),
    ("padded_step_free_route", "error", padded_step_free_route_checks),
)

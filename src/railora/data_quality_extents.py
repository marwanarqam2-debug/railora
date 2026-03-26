"""Extent families: stored values outside the extent declared.

Beside the range families: a structure wider than any span
the register declares, a spacing no cross-passage can mean,
a journey distance past the end of the network, a terminal
that claims more wagons than it can hold. Each column here
carries a CHECK extent in its migration, so a stored value
outside it arrived after the checks were dropped --
declared over the column shapes the live schema exposes,
counting only, in a module sized under the guard from the
start.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

_is_width = core._named("width_mm")


def width_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Structure widths outside the declared 1000..30000 mm.

    A structure's width is CHECKed 1000..30000 mm, from the
    narrowest culvert a person can inspect to the widest
    bridge deck the register can mean. A width of 30 is
    metres in a millimetre column and one of 300000 is a
    chainage, yet a gauging board matching loads to decks
    by width either bars stock that fits or offers a deck
    that cannot carry it. Warning beside the clearance:
    the structure stays addressable by its code, only its
    stated width cannot be read, and only the owning
    register can say whether the survey or the unit was
    wrong. The negative side stays with negative_measure,
    whose ``_mm`` suffix judges it below zero.
    """
    return core._shaped_family(store, schema, _is_width, core._below_floor_or_past(1000, 30000))


# Metre extents, by the span each column declares: the
# spacing between cross-passages, a structure's span, an
# overlap or overshoot at a junction, the longest train a
# route admits. The negative side stays with
# negative_measure, whose ``_m`` suffix judges each below
# zero; this family judges the declared span itself.
EXTENT_SPANS = {
    "spacing_m": (10, 5000),
    "span_m": (1, 10000),
    "overlap_m": (0, 2000),
    "overshoot_m": (0, 10000),
    "max_length_m": (0, 10000),
}

_is_extent = core._named(*EXTENT_SPANS)


def extent_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Metre extents outside the span each column declares.

    Cross-passage spacing is CHECKed 10..5000 m and a span
    1..10000 m, the extents escape and structure boards
    plan against. A spacing of 5 claims passages closer
    than the tunnel can hold and one of 50000 is a route
    length in a spacing column, yet an evacuation board
    spacing refuges by the figure promises escape the
    tunnel never had while the register counts it fitted.
    Warning beside the sight distance: the asset stays
    addressable, only its stated extent cannot be trusted
    to plan against.
    """
    return core._shaped_family(store, schema, _is_extent, core._outside_named_spans(EXTENT_SPANS))


_is_distance = core._named("distance_m")


def distance_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Journey distances past the declared 2000000 metre ceiling.

    A diagram leg's distance is CHECKed 0..2000000 m: how
    far the leg runs, the figure mileage and energy boards
    sum over the diagram. A stored 20000000 is millimetres
    in a metre column, or a chainage written as a journey,
    and every board totalling leg distances files the
    diagram as running ten networks while the register
    counts it diagrammed. Warning beside the chainage:
    the leg stays addressable, only its stated distance
    cannot be summed, and only the diagram register can
    say whether the unit or the journey was wrong.
    """
    return core._shaped_family(store, schema, _is_distance, core._past_ceiling(2000000))


# Wagon capacities, by the span each column declares: a
# terminal's wagon capacity, the separation a shunt keeps
# and the spaces a siding offers.
WAGON_SPANS = {
    "capacity_wagons": (1, 500),
    "separation_wagons": (0, 50),
    "spaces": (0, 100),
}

_is_wagon_capacity = core._named(*WAGON_SPANS)


def wagon_capacity_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Wagon capacities outside the span each column declares.

    A freight terminal's capacity is CHECKed 1..500 wagons
    and a siding's spaces 0..100, the spans wagon boards
    allocate against. A capacity of zero offers a terminal
    that can hold nothing and one of 5000 promises room
    past every yard on the network, yet an allocation
    board summing capacities routes wagons to a terminal
    that cannot receive them while the register counts it
    available. Warning beside the planned units: the
    terminal stays addressable, only its stated capacity
    cannot be allocated against.
    """
    return core._shaped_family(
        store, schema, _is_wagon_capacity, core._outside_named_spans(WAGON_SPANS)
    )


# (family name, severity, runner) for the extent families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
EXTENTS_FAMILIES = (
    ("width_out_of_range", "warning", width_checks),
    ("extent_out_of_range", "warning", extent_checks),
    ("distance_out_of_range", "warning", distance_checks),
    ("wagon_capacity_out_of_range", "warning", wagon_capacity_checks),
)

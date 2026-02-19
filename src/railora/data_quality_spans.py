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


def _past_sight_distance(column: str) -> str:
    """Past the 5000 m ceiling both sight columns declare.

    The negative side stays with negative_measure, which
    judges every ``*_m`` below zero; this family judges the
    top, where a sighting longer than five kilometres is a
    unit conversion dropped, not a clear view.
    """
    return f'"{column}" > 5000'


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
    return core._shaped_family(store, schema, _is_sight_distance, _past_sight_distance)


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


def _outside_inspection_interval(column: str) -> str:
    """No interval at all, or past the declared decade.

    The negative side stays with negative_measure, which
    judges every ``*_days`` below zero; this family judges
    the zero that promises continuous inspection and the
    span past 3650 days no register declares.
    """
    return f'"{column}" = 0 OR "{column}" > 3650'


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
    return core._shaped_family(
        store, schema, _is_inspection_interval, _outside_inspection_interval
    )


# (family name, severity, runner) for the span families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
SPANS_FAMILIES = (
    ("sight_distance_out_of_range", "warning", sight_distance_checks),
    ("traffic_volume_out_of_range", "warning", traffic_volume_checks),
    ("inspection_interval_out_of_range", "warning", inspection_interval_checks),
)

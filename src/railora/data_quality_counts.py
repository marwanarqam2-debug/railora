"""Count families: stated counts past their declared top.

Beside the gauge families: a crowd capacity no concourse
holds, a drill crowd past the muster its register
declares, a forecast expecting more tickets than the
network sells. Each column here carries a CHECK span in
its migration, so a stored value past it arrived after
the checks were dropped -- declared over the column
shapes the live schema exposes, counting only, in a
module sized under the guard from the start. Where a
negative side already belongs to the measure or tally
family claiming the column, this leaf judges only the
top; a count with no such neighbour is judged whole.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Crowd capacity: a counted area's capacity CHECKed to
# 1000000 beside its headcount, the ceiling crowd boards
# divide the count by. Lift and seat capacities state
# the same spelling with no ceiling of their own, yet
# none holds a million either, so the widest declared
# ceiling is judged. The negative side stays with
# negative_measure, which claims the spelling by name.
CAPACITY_CEILING = 1000000

_is_capacity = core._named("capacity")
_family = core._shaped_family


def capacity_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Capacities past the million the crowd register declares.

    A crowd count's capacity is CHECKed 1..1000000, the
    figure occupancy boards state a concourse against. A
    stored capacity past the ceiling is a cumulative
    throughput written as one area's holding, yet an
    occupancy board reading it reports an empty terminus
    at crush load while the register counts the count
    observed. Warning beside the measure: the count
    stays addressable, only its stated capacity cannot
    be occupied against.
    """
    return _family(store, schema, _is_capacity, core._past_ceiling(CAPACITY_CEILING))


# Drill and disruption crowds, by the ceiling each
# column declares: drill participants and evacuated
# each to 100000, passengers affected by a disruption
# to 1000000. The negative side stays with
# negative_tally, which claims each spelling by name;
# this family judges the top a muster board sums.
CROWD_CEILINGS = {
    "participants": 100000,
    "evacuated": 100000,
    "passengers_affected": 1000000,
}

_is_crowd = core._named(*CROWD_CEILINGS)


def crowd_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Crowd counts past the ceiling each column declares.

    An evacuation drill's participants and evacuated are
    each CHECKed to 100000 and a disruption's passengers
    affected to 1000000, the ceilings muster and
    compensation boards plan against. A stored crowd
    past its ceiling is a network total written as one
    drill's muster, yet a safety board reading the
    figure passes a drill that never assembled while
    the register counts it exercised. Warning beside
    the tally: the drill stays addressable, only its
    stated crowd cannot be mustered against.
    """
    return _family(store, schema, _is_crowd, core._past_named_ceilings(CROWD_CEILINGS))


# Forecast tickets: a revenue forecast's expected
# tickets, CHECKed to 10000000 for one period on one
# basis. The negative side stays with negative_tally,
# which claims the spelling by name.
EXPECTED_TICKETS_CEILING = 10000000

_is_expected_tickets = core._named("expected_tickets")


def expected_tickets_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Expected tickets past the declared ten million.

    A revenue forecast's expected tickets are CHECKed
    0..10000000, the volume yield boards price a period
    against. A stored expectation past the ceiling is a
    decade written as one period, yet a yield board
    reading the figure staffs gatelines for passengers
    who never arrive while the register counts the
    forecast stated. Warning beside the tally: the
    forecast stays addressable, only its stated volume
    cannot be priced against.
    """
    return _family(
        store, schema, _is_expected_tickets, core._past_ceiling(EXPECTED_TICKETS_CEILING)
    )


# (family name, severity, runner) for the count
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
COUNT_FAMILIES = (
    ("capacity_out_of_range", "warning", capacity_checks),
    ("crowd_out_of_range", "warning", crowd_checks),
    ("expected_tickets_out_of_range", "warning", expected_tickets_checks),
)

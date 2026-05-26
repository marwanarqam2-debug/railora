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
    return _family(store, schema, _is_tally_gauge, core._past_named_ceilings(TALLY_CEILINGS))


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


# (family name, severity, runner) for the gauge
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
GAUGE_FAMILIES = (
    ("tally_out_of_range", "warning", tally_checks),
    ("force_out_of_range", "warning", force_checks),
    ("current_out_of_range", "warning", current_checks),
)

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
        store,
        schema,
        _is_expected_tickets,
        core._past_ceiling(EXPECTED_TICKETS_CEILING),
    )


# Fare-evasion survey counts, by the ceiling each
# column declares: tickets checked 1..1000000, tickets
# found invalid 0..1000000. The negative side stays
# with negative_measure, whose ``_count`` suffix claims
# each spelling; what remains is a survey that checked
# nobody and counts past every declared sample.
SURVEY_CEILINGS = {
    "checked_count": 1000000,
    "invalid_count": 1000000,
}

_is_survey_count = core._named(*SURVEY_CEILINGS)


def survey_count_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Survey counts of zero checked, or past the ceiling.

    A fare-evasion survey's checked count is CHECKed
    1..1000000 and its invalid count 0..1000000, the
    sample leakage boards estimate evasion from. A
    stored count past its ceiling is a year of checks
    written as one survey, yet a leakage board reading
    the figure prosecutes a rate no sample supports
    while the register counts the survey taken; a zero
    checked count estimates from nobody. Warning beside
    the measure: the survey stays addressable, only its
    stated sample cannot be estimated from.
    """
    return _family(
        store,
        schema,
        _is_survey_count,
        core._zero_or_past_named_ceilings(SURVEY_CEILINGS, ("checked_count",)),
    )


# Metre lengths and positions, by the widest ceiling
# each spelling declares: a section length to 500000,
# a lineside position the same, narrower registers
# stating less. The negative side stays with
# negative_measure, whose ``_m`` suffix claims each
# spelling; this family judges the top a chainage
# board plots.
METRE_CEILINGS = {
    "length_m": 500000,
    "position_m": 500000,
}

_is_metre_count = core._named(*METRE_CEILINGS)


def metre_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Lengths and positions past the widest ceiling declared.

    A section's length is CHECKed to 500000 metres at
    its widest and a signal's position the same, the
    extents route boards plot a line against. A stored
    length past the widest ceiling is millimetres in a
    metre column, yet a route board reading the figure
    paths trains over a section longer than the network
    while the register counts it surveyed. Warning
    beside the measure: the asset stays addressable,
    only its stated extent cannot be plotted.
    """
    return _family(
        store, schema, _is_metre_count, core._past_named_ceilings(METRE_CEILINGS)
    )


# Pass freeze days: a season-pass freeze is CHECKed
# 1..90 days. No suffix family claims the bare
# spelling -- ``_days`` judges longer names only -- so
# the whole declared span is judged here, negative
# side included.
FREEZE_DAYS_SPAN = (1, 90)

_is_freeze_days = core._named("days")


def freeze_days_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Pass freeze lengths outside the declared span.

    A season-pass freeze's days are CHECKed 1..90, the
    window pass boards extend a validity by. A stored
    freeze past the ceiling is a year written as one
    freeze, yet a pass board reading the figure extends
    a ticket past its own expiry while the register
    counts the freeze granted; a zero freeze extends
    nothing it claims to extend. Warning beside the
    advance days: the freeze stays addressable, only
    its stated length cannot be extended by.
    """
    return _family(
        store, schema, _is_freeze_days, core._outside_span(*FREEZE_DAYS_SPAN)
    )


# Expected consumption: an energy rate's expected
# milli-units per service-kilometre, CHECKed
# 1..1000000. No suffix family claims the spelling --
# it ends in neither ``_milli`` nor a measure suffix --
# so the whole declared span is judged here.
CONSUMPTION_SPAN = (1, 1000000)

_is_consumption = core._named("expected_milli_per_km")


def consumption_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Expected consumption outside the declared span.

    An energy rate's expected consumption is CHECKed
    1..1000000 milli-units per service-kilometre, the
    rate consumption boards cost a service against. A
    stored rate past the ceiling is whole units in a
    milli column, yet a costing board reading the
    figure prices one trip as a fleet's year while the
    register counts the rate stated; a zero rate costs
    traction at nothing. Warning beside the carbon:
    the rate stays addressable, only its stated
    consumption cannot be costed against.
    """
    return _family(
        store, schema, _is_consumption, core._outside_span(*CONSUMPTION_SPAN)
    )


# Path and leg allowances, by the ceiling each column
# declares: added paths per hour 1..120 in an
# enhancement proposal, extra minutes per leg 0..120
# in a weather plan. The negative side stays with
# negative_quantity, whose ``_per_hour`` and
# ``_per_leg`` suffixes claim each spelling.
ALLOWANCE_CEILINGS = {
    "added_paths_per_hour": 120,
    "extra_minutes_per_leg": 120,
}

_is_allowance = core._named(*ALLOWANCE_CEILINGS)


def allowance_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Allowances of zero added paths, or past the ceiling.

    An enhancement proposal's added paths are CHECKed
    1..120 per hour and a weather plan's extra minutes
    0..120 per leg, the allowances capacity and
    timetable boards appraise against. A stored
    allowance past its ceiling is a day written as one
    hour, yet a capacity board reading the figure
    appraises paths no section can carry while the
    register counts the proposal stated; zero added
    paths appraises an enhancement that adds nothing.
    Warning beside the quantity: the proposal stays
    addressable, only its stated allowance cannot be
    appraised against.
    """
    return _family(
        store,
        schema,
        _is_allowance,
        core._zero_or_past_named_ceilings(
            ALLOWANCE_CEILINGS, ("added_paths_per_hour",)
        ),
    )


_is_scenario = core._named("scenario")


def blank_scenario_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Scenario columns filled in with blank text.

    A weather drill states its scenario -- leaf fall,
    winter, heat, flood, fog, wind -- from a CHECK
    vocabulary with no blank member, and preparedness
    boards group exercises by exactly that word. A
    blank scenario claims a drill was exercised and
    records none of what was rehearsed, so the playbook
    reads as proved while no flood, frost or leaf fall
    was ever named. Warning beside the blank
    phenomenon: the drill is readable, only its stated
    rehearsal is missing.
    """
    return _family(store, schema, _is_scenario, core._blank_text)


def padded_scenario_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Scenario spellings padded with whitespace.

    A ``' fog'`` drill passes presence, yet no board
    filtering on ``fog`` will ever list it, and the
    playbook is replanned as if fog were unrehearsed
    while the register counts the scenario stated. The
    vocabulary is CHECKed exact, so a padded spelling
    arrived after the checks were dropped. Error beside
    the padded phenomenon: scenario-based reports lose
    the drill while totals keep counting it exercised,
    the grouping lie at preparedness scale.
    """
    return _family(store, schema, _is_scenario, core._padded_text)


# (family name, severity, runner) for the count
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
COUNT_FAMILIES = (
    ("capacity_out_of_range", "warning", capacity_checks),
    ("crowd_out_of_range", "warning", crowd_checks),
    ("expected_tickets_out_of_range", "warning", expected_tickets_checks),
    ("survey_count_out_of_range", "warning", survey_count_checks),
    ("metre_out_of_range", "warning", metre_checks),
    ("freeze_days_out_of_range", "warning", freeze_days_checks),
    ("consumption_out_of_range", "warning", consumption_checks),
    ("allowance_out_of_range", "warning", allowance_checks),
    ("blank_scenario", "warning", blank_scenario_checks),
    ("padded_scenario", "error", padded_scenario_checks),
)

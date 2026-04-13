"""Magnitude families: stored values past the magnitude declared.

Beside the extent families: a timetable minute past the
second day, a feeder claiming more power than any supply
declares, a wagon heavier than every register's widest
span, a unit rate no tariff can mean. Each column here
carries a CHECK magnitude in its migration, so a stored
value outside it arrived after the checks were dropped --
declared over the column shapes the live schema exposes,
counting only, in a module sized under the guard from the
start. Where one spelling is declared at different spans
in different registers, the widest declared span judges
it: a value honest in one register must never be counted
corrupt in another.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Service minutes, by the span each column declares: the
# timetable's two-day clock, 0..2879, for arrivals,
# departures and the instants a diagram is planned,
# predicted, published and repaired against. The negative
# side stays with negative_minutes, whose ``_min`` suffix
# judges each below zero; this family judges the top, and
# the zero an end minute may not state.
SERVICE_MINUTE_SPANS = {
    "actual_min": (0, 2879),
    "arrival_min": (0, 2879),
    "closed_min": (0, 2879),
    "completed_end_min": (0, 2879),
    "corrected_min": (0, 2879),
    "departure_min": (0, 2879),
    "dispatched_min": (0, 2879),
    "end_min": (0, 2879),
    "expected_end_min": (0, 2879),
    "found_min": (0, 2879),
    "generated_min": (0, 2879),
    "planned_min": (0, 2879),
    "predicted_min": (0, 2879),
    "published_min": (0, 2879),
    "ready_min": (0, 2879),
    "repaired_min": (0, 2879),
    "valid_from_min": (0, 2879),
    "valid_to_min": (1, 2879),
}

_is_service_minute = core._named(*SERVICE_MINUTE_SPANS)


def service_minute_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Service minutes outside the declared two-day clock.

    A stop's arrival is CHECKed 0..2879, the minute of a
    two-day timetable, and a validity end 1..2879. A
    stored 28800 is seconds in a minute column, or a
    duration written as an instant, yet a punctuality
    board subtracting the figure files the service as a
    day late while the register counts it timetabled.
    Warning beside the clock minute: the row stays
    addressable, only its stated instant cannot be read
    against the diagram, and only the timetable register
    can say whether the unit or the instant was wrong.
    """
    return core._shaped_family(
        store, schema, _is_service_minute, core._outside_named_spans(SERVICE_MINUTE_SPANS)
    )


# Closing minutes, by the span each column declares: when
# a facility closes and when staffing ends, 1..1440, the
# end of the day stated as its last minute rather than
# the zero the clock family would read as midnight.
CLOSING_MINUTE_SPANS = {
    "closes_min": (1, 1440),
    "staffed_to_min": (1, 1440),
}

_is_closing_minute = core._named(*CLOSING_MINUTE_SPANS)


def closing_minute_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Closing minutes outside the declared 1..1440 span.

    A facility's closing minute is CHECKed 1..1440 and a
    staffing end the same, so midnight closing is stated
    as the day's last minute, never as zero. A stored
    zero reads as closing at the day's first instant and
    one past 1440 names no time at all, yet an opening
    board pairing the figure with its opening minute
    either bars passengers from an open facility or
    promises one long shut. Warning beside the service
    minute: the facility stays addressable, only its
    stated closing cannot be read.
    """
    return core._shaped_family(
        store, schema, _is_closing_minute, core._outside_named_spans(CLOSING_MINUTE_SPANS)
    )


# Power capacities, by the span each column declares: a
# feeder's capacity and firm capacity, a unit's rated
# power. The negative side stays with negative_quantity,
# whose ``_kw`` suffix judges each below zero.
POWER_SPANS = {
    "capacity_kw": (1, 500000),
    "firm_capacity_kw": (0, 500000),
    "rated_power_kw": (0, 20000),
}

_is_power = core._named(*POWER_SPANS)


def power_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Power capacities outside the span each column declares.

    A feeder's capacity is CHECKed 1..500000 kW and a
    unit's rated power 0..20000, the spans load boards
    allocate against. A capacity of zero offers a feeder
    that can carry nothing and one of 5000000 is watts in
    a kilowatt column, yet a load board summing
    capacities routes demand to a feeder that cannot
    carry it while the register counts it available.
    Warning beside the voltage: the feeder stays
    addressable, only its stated capacity cannot be
    allocated against.
    """
    return core._shaped_family(store, schema, _is_power, core._outside_named_spans(POWER_SPANS))


# (family name, severity, runner) for the magnitude
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
MAGNITUDE_FAMILIES = (
    ("service_minute_out_of_range", "warning", service_minute_checks),
    ("closing_minute_out_of_range", "warning", closing_minute_checks),
    ("power_out_of_range", "warning", power_checks),
)

"""Correspondence families: two stated facts that must agree.

Beside the implication families: where those judge one
direction -- an escalated case owes its reason -- these
judge correspondences a single register declares between
two of its own columns. A valid ticket result is exactly
a none outcome, a neutral section exactly zero volts, a
turnaround leg leaves from the station it arrives at, a
delivery moves stock in and an issue moves it out. Each
correspondence here is a CHECK in its migration, so a
stored breach arrived after the checks were dropped --
declared over the column pairs the live schema exposes,
counting only, in a module sized under the guard from
the start. A pair is claimed only where every register
holding both columns declares the same correspondence,
so an honest register whose writer states the pair
differently -- a restored power event closed with its
restored date kept, a retail lease ended beside its end
date, a completed record whose completion another
register spells as open and done -- is never flagged by
a neighbour's rule.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# A declared correspondence: the pair it judges and the
# predicate stating their disagreement, spelled in the
# register's own columns. The runner is stated once, so
# a family is its table and its reasons, not a restated
# walk over the schema.
Correspondence = dict[tuple[str, str], str]


def _correspondence_runner(stated: Correspondence) -> core.Runner:
    return core._paired_runner(stated, lambda word, companion: stated[(word, companion)])


# Stated words, by the spelling each register uses: a
# gateline failure repaired at a minute, a ticket result
# valid exactly when its outcome is none, an equipment
# check passed exactly when its defect is blank, a
# lineside inspection graded good exactly when its
# defects are blank. Each migration CHECKs the word
# against its companion in both directions, so a breach
# is a verdict one board reads as repaired, valid,
# passed or good while the companion beside it states
# the opposite.
STATED_WORDS: Correspondence = {
    ("status", "repaired_min"): '("status" = \'repaired\') <> ("repaired_min" IS NOT NULL)',
    ("result", "outcome"): "(\"result\" = 'valid') <> (\"outcome\" = 'none')",
    ("result", "defect"): "(\"result\" = 'pass') <> (\"defect\" = '')",
    ("condition_grade", "defects"): "(\"condition_grade\" = 'good') <> (\"defects\" = '')",
}


# Companion presence, by the spelling each register
# uses: a notice published by somebody at a minute, an
# invoice line's lease beside its rent period, a tunnel
# measurement beside the unit it is measured in, an
# accurate information check beside no correction. Each
# migration CHECKs the pair stated together, or the
# correction stated only where accuracy failed, so a
# lone half is a publication nobody made, rent with no
# lease to charge it to, a number with no unit, or a
# correction of a check that was right.
COMPANION_PRESENCE: Correspondence = {
    ("published_by", "published_min"): core._presence_mismatch("published_by", "published_min"),
    ("lease_id", "rent_period"): core._presence_mismatch("lease_id", "rent_period"),
    ("measured_value", "measured_unit"): ('("measured_value" IS NULL) <> ("measured_unit" = \'\')'),
    ("accurate", "corrected_min"): '"accurate" = 1 AND "corrected_min" IS NOT NULL',
}


# Publication state, by the spelling the feed register
# uses: a publication valid exactly when it is
# published, and valid exactly when its problem count
# is zero. The migration CHECKs both equivalences, so
# a breach is a feed every consumer reads as valid
# while the register counts it unpublished, or one
# carrying problems it declares sound.
PUBLICATION_STATE: Correspondence = {
    ("valid", "status"): '("valid" = 1) <> ("status" = \'published\')',
    ("valid", "problem_count"): '("valid" = 1) <> ("problem_count" = 0)',
}


# Neutral voltage, by the spelling the electrical
# register uses: a neutral section carries no voltage,
# and a section at zero volts is the neutral one. The
# migration CHECKs the kind against the voltage, so a
# breach is a section drivers are told is dead while
# it states a supply, or a live section stated at the
# voltage of a dead one. The current beside it stays
# out: stock units hold a kind and a current under a
# different declaration.
NEUTRAL_VOLTAGE: Correspondence = {
    ("kind", "voltage_v"): '("kind" = \'neutral\') <> ("voltage_v" = 0)',
}


# Sighting links, by the spelling the lineside register
# uses: an obstructed sighting names the crossing it
# obstructs. The migration CHECKs the flag against the
# link, so a breach is a sighting a driver cannot see
# through, recorded against no crossing anyone can
# visit to clear it.
SIGHTING_LINKS: Correspondence = {
    ("sighting_obstructed", "crossing_code"): (
        "\"sighting_obstructed\" = 1 AND trim(coalesce(\"crossing_code\", '')) = ''"
    ),
}


# Vegetation measures, by the spelling the lineside
# register uses: only a vegetation inspection states a
# vegetation height. The migration CHECKs every other
# kind against an absent height, so a breach is growth
# measured on an inspection that never looked at it,
# ageing in every vegetation report beside the real
# readings.
VEGETATION_MEASURES: Correspondence = {
    ("kind", "vegetation_height_cm"): (
        '"kind" <> \'vegetation\' AND "vegetation_height_cm" IS NOT NULL'
    ),
}


# Turnaround stations, by the spelling the diagram
# register uses: a turnaround leg ends at the station
# it starts from. The migration CHECKs the two ends
# the same, so a breach is a leg diagrammed to turn
# round somewhere it never arrives, and the unit it
# carries is planned from two places at once.
TURNAROUND_STATIONS: Correspondence = {
    ("leg_kind", "from_station"): (
        '"leg_kind" = \'turnaround\' AND "from_station" IS NOT "to_station"'
    ),
}


# Delay statements, by the spelling each register
# uses: a running delay of five minutes or more states
# a reason that is not none, and a timetable-basis
# prediction states no delay at all. Each migration
# CHECKs the figure against its statement, so a breach
# is lateness every board publishes with no cause
# recorded, or a forecast delay against the timetable
# it claims merely to repeat.
DELAY_STATEMENTS: Correspondence = {
    ("delay_min", "reason"): (
        "\"delay_min\" >= 5 AND trim(coalesce(\"reason\", '')) IN ('', 'none')"
    ),
    ("basis", "delay_min"): '"basis" = \'timetable\' AND "delay_min" <> 0',
}


# Shortfall explanations, by the spelling each register
# uses: a cleaning score below seventy states its
# defects, an inaccurate information check states its
# discrepancy. Each migration CHECKs the shortfall
# against a non-blank explanation, so a breach is a
# failure recorded with nothing said about what fell
# short, and the remedy has nowhere to start.
SHORTFALL_EXPLANATIONS: Correspondence = {
    ("score", "defects"): "\"score\" < 70 AND trim(coalesce(\"defects\", '')) = ''",
    ("accurate", "discrepancy"): ("\"accurate\" = 0 AND trim(coalesce(\"discrepancy\", '')) = ''"),
}


# Movement signs, by the spelling the sand register
# uses: a delivery moves a positive quantity in, an
# issue moves a negative quantity out. The migration
# CHECKs the kind against the sign, so a breach is
# stock counted in by a movement that took it out, or
# issued by one that brought it in, and every balance
# after it is wrong by twice the load.
MOVEMENT_SIGNS: Correspondence = {
    ("kind", "quantity_kg"): (
        '("kind" = \'delivery\' AND "quantity_kg" <= 0) '
        'OR ("kind" = \'issue\' AND "quantity_kg" >= 0)'
    ),
}


stated_word_checks = _correspondence_runner(STATED_WORDS)
companion_presence_checks = _correspondence_runner(COMPANION_PRESENCE)
publication_state_checks = _correspondence_runner(PUBLICATION_STATE)
neutral_voltage_checks = _correspondence_runner(NEUTRAL_VOLTAGE)
sighting_link_checks = _correspondence_runner(SIGHTING_LINKS)
vegetation_measure_checks = _correspondence_runner(VEGETATION_MEASURES)
delay_statement_checks = _correspondence_runner(DELAY_STATEMENTS)
shortfall_explanation_checks = _correspondence_runner(SHORTFALL_EXPLANATIONS)
movement_sign_checks = _correspondence_runner(MOVEMENT_SIGNS)


def turnaround_station_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Turnaround legs ending away from their start.

    The one correspondence over three columns -- the
    leg kind and both station ends -- so its walk
    matches only registers holding all three, beside
    the pair walk the other families share. A stored
    turnaround away from its start is a unit planned
    from two places at once. Warning beside the
    companion pair: the leg stays addressable, only
    its stated turn cannot be read as drawn, so the
    answer is partial beside the identical pair.
    """
    stated = TURNAROUND_STATIONS[("leg_kind", "from_station")]
    return core._count_family(
        store,
        [
            (table, "leg_kind..from_station..to_station", stated)
            for table, columns in schema.items()
            if {"leg_kind", "from_station", "to_station"} <= set(columns)
        ],
    )


# (family name, severity, runner) for the correspondence
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the implication runners. The sighting link, the
# turnaround station and the movement sign are errors:
# a safety obstruction with no crossing, a unit planned
# from two places and a stock movement against its sign
# cannot be read as the row they claim to be, so the
# answer is partial. The rest stay warnings, where the
# row is addressable and only its two stated facts
# disagree.
CORRESPONDENCE_FAMILIES = (
    ("stated_word_mismatch", "warning", stated_word_checks),
    ("companion_presence_mismatch", "warning", companion_presence_checks),
    ("publication_state_mismatch", "warning", publication_state_checks),
    ("neutral_voltage_mismatch", "warning", neutral_voltage_checks),
    ("sighting_link_missing", "error", sighting_link_checks),
    ("vegetation_measure_mismatch", "warning", vegetation_measure_checks),
    ("turnaround_station_mismatch", "error", turnaround_station_checks),
    ("delay_statement_mismatch", "warning", delay_statement_checks),
    ("shortfall_explanation_missing", "warning", shortfall_explanation_checks),
    ("movement_sign_mismatch", "error", movement_sign_checks),
)


def correspondence_tables() -> tuple[Correspondence, ...]:
    """Every declared correspondence table, in family order.

    A contract suite judges the tables disjoint and
    declared without restating their names, so a table
    added here is judged the day it lands.
    """
    return (
        STATED_WORDS,
        COMPANION_PRESENCE,
        PUBLICATION_STATE,
        NEUTRAL_VOLTAGE,
        SIGHTING_LINKS,
        VEGETATION_MEASURES,
        TURNAROUND_STATIONS,
        DELAY_STATEMENTS,
        SHORTFALL_EXPLANATIONS,
        MOVEMENT_SIGNS,
    )


def report_tables(store: Store, schema: core.Schema) -> list[values.Report]:
    """Findings of every correspondence family, in order.

    Stated beside the family tuple so a caller judging
    this leaf alone runs the same runners the catalogue
    runs, never a second list.
    """
    findings: list[values.Report] = []
    for _family_name, _severity, runner in CORRESPONDENCE_FAMILIES:
        findings.extend(runner(store, schema))
    return findings

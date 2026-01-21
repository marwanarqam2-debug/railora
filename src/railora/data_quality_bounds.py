"""Bounds families: values past the bound their column declares.

Beside the declared families: a clock minute past the last
minute of the day its register can state, a signal aspect
count outside the heads the signalling register declares, an
actor padded away from the name every attribution board
groups by. Each column here carries a CHECK bound or a
written-without-padding rule in its migration or writer, so
a stored value outside it arrived after the checks were
dropped -- declared over the column shapes the live schema
exposes, counting only, in a module sized under the guard
from the start.
"""

from __future__ import annotations

from railora import values
from railora.data_quality_core import _blank_text, _padded_text, _shaped_family
from railora.store import Store

Schema = dict[str, list[str]]

# Clock minutes: the minute-of-day columns whose migration
# CHECKs 0..1439. Duration minutes (a buffer, a weekly cap)
# and timetable minutes that run past midnight (an arrival
# at 25:10 is a stated fact) are deliberately absent: only
# a wall-clock minute past 23:59 names no time at all. The
# negative side stays with negative_minutes, which judges
# every *_min below zero; this family judges the top.
CLOCK_MINUTE_COLUMNS = (
    "activated_min",
    "checked_min",
    "cleared_min",
    "counted_min",
    "declared_min",
    "departed_min",
    "ended_min",
    "ends_min",
    "failed_min",
    "imposed_min",
    "isolated_min",
    "issued_min",
    "lifted_min",
    "occurred_min",
    "opens_min",
    "planned_out_min",
    "reported_min",
    "resolved_min",
    "restored_min",
    "staffed_from_min",
    "start_min",
    "starts_min",
    "surrendered_min",
)


def _is_clock_minute(column: str) -> bool:
    return column in CLOCK_MINUTE_COLUMNS


def _past_last_minute(column: str) -> str:
    """Past 23:59, the last minute a clock column can state."""
    return f'"{column}" > 1439'


def clock_minute_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Clock minutes past the end of the day they name.

    An ``occurred_min`` of 1500 is not a late incident, it
    is no incident time at all: every board that renders
    the minute as a clock, or buckets it by hour, either
    drops the row or files it under an hour that does not
    exist, while the register still counts it timed. The
    migration CHECKs each of these columns 0..1439, so a
    stored value past the bound arrived after the checks
    were dropped. Warning beside the negative minutes:
    the row stays addressable, only its stated time cannot
    be read, and only the owning register can say whether
    a duration was written into a clock column by mistake.
    """
    return _shaped_family(store, schema, matches=_is_clock_minute, predicate=_past_last_minute)


def _is_aspects(column: str) -> bool:
    return column == "aspects"


def _outside_aspects(column: str) -> str:
    """Below one head or above the six the register declares."""
    return f'"{column}" NOT BETWEEN 1 AND 6'


def signal_aspects_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Signal aspect counts outside the declared 1..6.

    A signal's aspects are CHECKed 1..6 where the register
    declares it -- no head at all, or a seventh lamp no
    driver was ever shown, is not a signal the route can
    be set over. Every signalling board that splits the
    estate by aspect count files such a row in a bucket of
    its own while the totals count it as a working head.
    Warning beside the structure grades: the signal stays
    addressable by its code, only its stated capability
    cannot be read, and only the signalling register can
    say whether the count was a survey error.
    """
    return _shaped_family(store, schema, matches=_is_aspects, predicate=_outside_aspects)


def _is_actor(column: str) -> bool:
    return column.endswith("_by")


def padded_actor_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Actor columns padded with surrounding whitespace.

    The blank-actor family judges an ``approved_by``
    recorded as nothing; this is its subtler neighbour --
    ``' marwan'`` passes presence, yet every attribution
    board grouping by actor files the approval under a
    second person who does not exist, and a lookup spelled
    without the padding never finds the act. Actor names
    are written without padding by every mutation path, so
    a stored padded one arrived by hand edit or a damaged
    restore. Warning beside the blank actor, whose
    unattributable row this repeats with the name present
    but unmatchable.
    """
    return _shaped_family(store, schema, matches=_is_actor, predicate=_padded_text)


def _is_area(column: str) -> bool:
    return column == "area"


def blank_area_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Station-area columns filled in with blank text.

    A crowd count, a crowd control and a cleaning
    inspection each state which part of the station they
    judge -- concourse, platform, gateline -- from a CHECK
    vocabulary with no blank member. A blank area claims
    the place was recorded and records none of it, so the
    count groups apart from every area the station board
    splits by while the station total still includes it.
    Warning beside the blank classification: the row stays
    addressable, only its stated place is missing.
    """
    return _shaped_family(store, schema, matches=_is_area, predicate=_blank_text)


def padded_area_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Station-area spellings padded with whitespace.

    A ``' platform'`` crowd count is not blank, so it
    passes the blank family beside this one, yet no board
    filtering on ``platform`` will ever list it, and the
    platform crowd figure understates itself while the
    station total counts the heads. The vocabularies are
    CHECKed exact spellings, so a padded value could only
    be stored after the checks were dropped. Error beside
    the padded classification, whose grouping lie this
    repeats one vocabulary over.
    """
    return _shaped_family(store, schema, matches=_is_area, predicate=_padded_text)


def _is_verdict(column: str) -> bool:
    return column == "verdict"


def blank_verdict_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Candidate verdicts filled in with blank text.

    An assessment freezes its scoring with a verdict --
    fund, consider or defer -- CHECKed in its migration
    with no blank member, and the funding board splits the
    pipeline by exactly that word. A blank verdict claims
    the judgement was made and records none of it, so the
    candidate falls out of every funding list while the
    register counts it assessed. Warning beside the blank
    declared spelling: the assessment is readable, only
    its decision is missing, and only the assessor can say
    whether the blank was a redaction.
    """
    return _shaped_family(store, schema, matches=_is_verdict, predicate=_blank_text)


def padded_verdict_checks(store: Store, schema: Schema) -> list[values.Report]:
    """Candidate verdicts padded with whitespace.

    A ``' fund'`` verdict passes presence, yet the funding
    board filtering on ``fund`` never lists the candidate,
    and the programme total understates what its own
    assessments decided. The vocabulary is CHECKed exact,
    so a padded spelling arrived after the checks were
    dropped. Error beside the padded declared spelling:
    decision-based reports lose the row while totals keep
    counting it assessed.
    """
    return _shaped_family(store, schema, matches=_is_verdict, predicate=_padded_text)


# (family name, severity, runner) for the bounds families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
BOUNDS_FAMILIES = (
    ("clock_minute_out_of_range", "warning", clock_minute_checks),
    ("signal_aspects_out_of_range", "warning", signal_aspects_checks),
    ("padded_actor", "warning", padded_actor_checks),
    ("blank_area", "warning", blank_area_checks),
    ("padded_area", "error", padded_area_checks),
    ("blank_verdict", "warning", blank_verdict_checks),
    ("padded_verdict", "error", padded_verdict_checks),
)

"""Form families: stored values outside their declared form.

Beside the shape and spelling families: a boolean flag holding
neither 0 nor 1, a score outside its hundred, a risk rating
outside its five, a weekday list no calendar can read, a notice
published with no words, a label padded away from its list, a
named person recorded as blank. Each is declared over column
shapes the live schema exposes and counts only, like every
coherence family, in a module sized under the guard from the
start so no split commit is ever needed.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Columns the migrations declare boolean, CHECK (col IN (0, 1)):
# a step-free station, an electrified section, a refundable fare,
# a crossing's barriers, bells and lights. SQLite stores them as
# integers, so a hand edit or damaged restore can leave a 2 or a
# -1 that every ``WHERE step_free = 1`` filter silently treats as
# false while the register still claims the fact was recorded.
# The tally family judges some of these below zero; this judges
# the whole declared form. Null stays unflagged: an unrecorded
# flag is a stated absence, not a third truth value.
BOOLEAN_COLUMNS = (
    "accurate",
    "active",
    "accessible_toilets",
    "barriers",
    "bells",
    "doors_checked",
    "electrified",
    "hearing_loops",
    "lights",
    "manual_gate_opened",
    "notice_issued",
    "platform_clear",
    "refundable",
    "regenerative",
    "require_certificates",
    "road_closed",
    "safeguarding_referral",
    "sighting_obstructed",
    "signal_observed",
    "step_free",
    "tactile_paving",
    "valid",
)


def _is_boolean(column: str) -> bool:
    return column in BOOLEAN_COLUMNS


def _not_boolean(column: str) -> str:
    """Neither of the two values the column declares."""
    return f'"{column}" NOT IN (0, 1)'


def invalid_boolean_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Declared boolean flags holding neither 0 nor 1.

    No domain path writes a third value -- the writers store
    Python bools and the migrations check the pair -- so a
    stored 2 arrived after the checks were dropped, and every
    board that splits on the flag now disagrees with every
    board that merely counts the register. Error, like the
    padded status: state-based reports silently lose the row.
    """
    return core._shaped_family(store, schema, matches=_is_boolean, predicate=_not_boolean)


# Scores are hundredths by declaration: an accessibility audit
# score and a crossing risk score, each CHECKed 0..100 in the
# migrations. The percent family bounds score_percent; the plain
# score spellings are the same judgement one suffix over, and a
# stored 140 quietly outranks every honest audit on the board
# that sorts by it. Warning beside the percents: only the owning
# register can say whether a bonus scale was intended.
SCORE_COLUMNS = ("score", "risk_score")


def _is_score(column: str) -> bool:
    return column in SCORE_COLUMNS


def _outside_hundred(column: str) -> str:
    """Below nothing or above the whole hundred."""
    return f'"{column}" < 0 OR "{column}" > 100'


def score_out_of_range_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Audit and risk scores outside the declared 0..100."""
    return core._shaped_family(store, schema, matches=_is_score, predicate=_outside_hundred)


# Risk ratings are fifths: likelihood and the residual pair,
# each CHECKed 1..5 where the safety registers declare them.
# The plain severity spelling stays out -- most registers spell
# severity as text, and a numeric predicate over text would flag
# every honest word -- so only the columns that are ratings in
# every register that carries them are judged. A residual
# likelihood of 9 multiplies into a risk product no matrix cell
# can hold, and the heat map either clamps it or drops the row.
RISK_RATING_COLUMNS = ("likelihood", "residual_likelihood", "residual_severity")


def _is_risk_rating(column: str) -> bool:
    return column in RISK_RATING_COLUMNS


def _outside_five(column: str) -> str:
    """Below the first rating or above the fifth."""
    return f'"{column}" < 1 OR "{column}" > 5'


def risk_rating_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Likelihood and residual ratings outside the declared 1..5."""
    return core._shaped_family(store, schema, matches=_is_risk_rating, predicate=_outside_five)


def _malformed_weekdays(column: str) -> str:
    """Blank, or holding anything but comma-joined days 0..6."""
    trimmed = f'trim("{column}")'
    return (
        f'"{column}" IS NOT NULL AND ({trimmed} = ' + "'' "
        f"OR {trimmed} GLOB '*[^0-6,]*' "
        f"OR {trimmed} LIKE ',%' OR {trimmed} LIKE '%,' "
        f"OR {trimmed} LIKE '%,,%')"
    )


def _is_weekdays(column: str) -> bool:
    return column == "weekdays"


def malformed_weekdays_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Service-pattern weekday lists no calendar can read.

    A pattern stores its running days comma-joined, 0 for
    Monday to 6 for Sunday, normalised by the one writer. A
    stored ``'7'``, ``'mon,wed'`` or empty list is a pattern
    whose running days cannot be stated: expansion either
    raises on the cast or silently runs on no day at all, and
    the timetable board shows a service that never runs while
    the register counts it. Error, like the invalid date
    beside it: the value is not a spelling of anything.
    """
    return core._shaped_family(store, schema, matches=_is_weekdays, predicate=_malformed_weekdays)


# The words a notice is published with: a passenger or weather
# notice's headline and body, a disruption notice's message.
# The annotation family judges notes and descriptions -- words
# about a row; these are the row's whole public content, so a
# blank one publishes an announcement that announces nothing
# while every board counts it as issued. Warning: the notice
# stays addressable and its window still judges, only the
# passengers it was issued for read an empty board.
NOTICE_TEXT_COLUMNS = ("headline", "body", "message")


def _is_notice_text(column: str) -> bool:
    return column in NOTICE_TEXT_COLUMNS


def blank_notice_text_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Headline, body and message columns blank but present."""
    return core._shaped_family(store, schema, matches=_is_notice_text, predicate=core._blank_text)


def _is_label(column: str) -> bool:
    return column in ("name", "title")


def padded_label_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Name and title labels padded with surrounding whitespace.

    The blank-label family judges a label recorded as nothing;
    this is its subtler neighbour, beside the padded status.
    ``' Alpine Central'`` renders on every board, yet sorts
    before every unpadded neighbour, groups apart from the same
    station spelled honestly, and defeats every exact-name
    search an operator types. Warning rather than the padded
    status's error: the row is addressed by code, so only its
    reading order and grouping lie, never its reachability.
    """
    return core._shaped_family(store, schema, matches=_is_label, predicate=core._padded_text)


# Named-person columns the actor family does not spell: it
# claims the ``*_by`` suffix, while these registers name the
# person outright -- an audit actor, a note author, an assessor,
# an auditor, the staff a booking or complaint is assigned to.
# A null assignee is work awaiting a person, stated honestly; a
# blank one claims a person and names nobody, so the work falls
# out of every per-person queue while looking assigned.
PERSON_COLUMNS = ("actor", "author", "assessor", "auditor", "assigned_to", "assigned_staff")


def _is_person(column: str) -> bool:
    return column in PERSON_COLUMNS


def blank_person_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Actor, author, assessor and assignee columns blank but present."""
    return core._shaped_family(store, schema, matches=_is_person, predicate=core._blank_text)


# (family name, severity, runner) for the form families, in
# catalogue order, extended into FAMILIES by
# railora.data_quality beside the shape runners.
FORM_FAMILIES = (
    ("invalid_boolean", "error", invalid_boolean_checks),
    ("score_out_of_range", "warning", score_out_of_range_checks),
    ("risk_rating_out_of_range", "warning", risk_rating_checks),
    ("malformed_weekdays", "error", malformed_weekdays_checks),
    ("blank_notice_text", "warning", blank_notice_text_checks),
    ("padded_label", "warning", padded_label_checks),
    ("blank_person", "warning", blank_person_checks),
)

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


# (family name, severity, runner) for the form families, in
# catalogue order, extended into FAMILIES by
# railora.data_quality beside the shape runners.
FORM_FAMILIES = (("invalid_boolean", "error", invalid_boolean_checks),)

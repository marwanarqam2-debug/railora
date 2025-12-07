"""Link families: references and bounds no lookup can follow.

Beside the shape, spelling and form families: a code reference
padded away from the register it names, a linked reference
recorded as blank, an escalation level outside its four, a
priority outside every register's span, a checksum that is not
the digest it claims to be. Each is declared over column
shapes the live schema exposes and counts only, like every
coherence family, in a module sized under the guard from the
start so no split commit is ever needed.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

def _is_code_reference(column: str) -> bool:
    return column.endswith("_code")


def padded_code_reference_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """``*_code`` references padded with surrounding whitespace.

    The padded-identifier family judges a register's own ``code``
    and ``reference``; this judges the references other registers
    hold to it -- a ``station_code`` of ``' ALP'``, an
    ``asset_code`` of ``'AST-9 '``. Neither is blank, so both
    pass presence, and the orphan families trim before they
    judge, so a padded reference to a real station reads as
    resolving there while every exact join, filter and lookup
    spelled ``ALP`` silently misses the row. No domain path
    writes a padded reference -- codes are stripped on the way
    in -- so a stored one arrived by hand edit or a damaged
    restore, and it is an error for the same reason a padded
    status is: reports lose the row while totals count it.
    """
    return core._shaped_family(
        store, schema, matches=_is_code_reference, predicate=core._padded_text
    )


def blank_code_reference_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """``*_code`` references filled in with blank text.

    A null ``station_code`` is a stated fact: the work is not
    tied to a station yet. A blank-string one claims a link
    and names nothing, so the row groups apart from both the
    linked rows and the honestly unlinked ones on every board
    that splits by station, asset or crew, and the orphan
    families deliberately leave it to this judgement. Warning,
    like the blank owner: the row stays addressable by its own
    key, only its place in the network is a lie.
    """
    return core._shaped_family(
        store, schema, matches=_is_code_reference, predicate=core._blank_text
    )


def _is_linked_reference(column: str) -> bool:
    return column.endswith("_reference")


def padded_linked_reference_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """``*_reference`` links padded with surrounding whitespace.

    A register's own ``reference`` is judged by the padded-
    identifier family; this is the reference another register
    holds to it -- a ``ticket_reference`` on an exchange, an
    ``invoice_reference`` on a payment. Padded, it names the
    row in no exact lookup, so the exchange cannot find the
    ticket it exchanged and the payment cannot settle the
    invoice it paid, while both registers still count the
    work as linked. Error, beside the padded code reference:
    the link exists in the totals and nowhere else.
    """
    return core._shaped_family(
        store, schema, matches=_is_linked_reference, predicate=core._padded_text
    )


def blank_linked_reference_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """``*_reference`` links filled in with blank text.

    A null ``ticket_reference`` says the exchange stands alone,
    stated honestly. A blank one claims the link was recorded
    and records none of it, so reconciliation lists group it
    apart from both the linked rows and the honestly unlinked
    ones, and an operator chasing the missing ticket is sent
    to a reference that cannot be typed. Warning, like the
    blank code reference beside it: only the owning register
    can say whether the blank was a redaction.
    """
    return core._shaped_family(
        store, schema, matches=_is_linked_reference, predicate=core._blank_text
    )


# Levels with a declared four-step span: a complaint's
# escalation level and a signalling section's protection
# level, each CHECKed 0..3 where the registers declare them.
# The plain ``level`` spelling stays out -- one register
# spells it as a word (normal, watch, warning, alarm) and a
# numeric predicate over words would flag every honest one --
# so only the columns that are levels in every register that
# carries them are judged. An escalation level of 7 pages a
# rota that has no seventh step; a protection level of -1
# reads as less protected than none.
LEVEL_COLUMNS = ("escalation_level", "protection_level")


def _is_level(column: str) -> bool:
    return column in LEVEL_COLUMNS


def _outside_four(column: str) -> str:
    """Below the resting level or above the third step."""
    return f'"{column}" < 0 OR "{column}" > 3'


def level_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Escalation and protection levels outside the declared 0..3."""
    return core._shaped_family(store, schema, matches=_is_level, predicate=_outside_four)


def _is_priority(column: str) -> bool:
    return column == "priority"


def _outside_priority(column: str) -> str:
    """Below the first priority or above the widest span."""
    return f'"{column}" < 1 OR "{column}" > 999'


def priority_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Priorities outside every span the registers declare.

    Two registers order work by priority and bound it
    differently -- path requests 1..9, pricing rules 1..999 --
    so this family judges only what no register can mean: a
    priority below one, which sorts before the most urgent
    work while claiming a place in the queue, or above the
    widest declared span. The narrower register's own bound
    stays its writer's judgement; a stored 50 in path
    requests is that register's repair, not a shape lie.
    Warning beside the other bounds: the row is readable,
    only its place in the order cannot be stated.
    """
    return core._shaped_family(
        store, schema, matches=_is_priority, predicate=_outside_priority
    )


def _malformed_checksum(column: str) -> str:
    """Present, yet not the digest shape every writer stores."""
    return (
        f'"{column}" IS NOT NULL AND (length("{column}") <> 64 '
        f'OR "{column}" GLOB '*[^0-9a-f]*')'
    )


def _is_checksum(column: str) -> bool:
    return column == "checksum"


def malformed_checksum_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Checksums that cannot be the digest they claim to be.

    A feed export and a frozen performance submission each
    store the SHA-256 of what they froze, sixty-four lowercase
    hex digits, so a later reader can prove the frozen bytes
    are the ones that were sent. A stored checksum of any
    other length, or holding a character no hex digest holds,
    proves nothing: verification either fails on honest data
    or is skipped as broken, and the freeze it guards might
    as well not exist. Warning: the frozen rows stay readable,
    only their proof is missing, and only the owning register
    can say whether a different digest was ever intended.
    """
    return core._shaped_family(
        store, schema, matches=_is_checksum, predicate=_malformed_checksum
    )


# (family name, severity, runner) for the link families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
LINK_FAMILIES = (
    ("padded_code_reference", "error", padded_code_reference_checks),
    ("blank_code_reference", "warning", blank_code_reference_checks),
    ("padded_linked_reference", "error", padded_linked_reference_checks),
    ("blank_linked_reference", "warning", blank_linked_reference_checks),
    ("level_out_of_range", "warning", level_checks),
    ("priority_out_of_range", "warning", priority_checks),
    ("malformed_checksum", "warning", malformed_checksum_checks),
)

"""Spelling families: enum, tally, position and contact shapes.

Split from :mod:`railora.data_quality_shapes` at the spelling
seam when that module outgrew the size guard: the families
here judge how a value is spelled or counted -- an enum
vocabulary recorded as blank or padded text, a tally below
zero, a platform or rank naming no place, a contact that
cannot be reached. Declared over column shapes the live
schema exposes and counts only, like every coherence family.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Enum spellings beyond kind/category/severity: the column
# names under which a register states a role, a channel, a
# travel class, a condition grade or an outcome. Each is an
# enum spelling written from a fixed vocabulary, so a blank
# one groups apart from both the classified rows and the
# honestly unclassified (null) ones on every board that
# splits by it -- the blank-classification corruption, one
# vocabulary over. Warning for the same reason: the row is
# addressable, only its grouping is a lie.
ENUM_SPELLING_COLUMNS = (
    "role",
    "channel",
    "travel_class",
    "condition_grade",
    "hazard_class",
    "outcome",
    "result",
    "source",
    "direction",
    "mode",
    "power",
    "basis",
    "method",
)


_is_enum_spelling = core._named(*ENUM_SPELLING_COLUMNS)


def blank_enum_spelling_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Role, channel, class and outcome columns blank but present."""
    return core._shaped_family(store, schema, _is_enum_spelling, core._blank_text)


def padded_enum_spelling_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Enum spellings padded with surrounding whitespace.

    The blank-enum family judges a spelling recorded as
    nothing; this is its subtler neighbour, beside the padded
    classification. ``' driver'`` passes presence, yet no
    roster filter, channel report or class-based fare rule
    spelled ``driver`` will ever match it, so the row is
    classified in a vocabulary of one while register totals
    still count it. Enum spellings are written without padding
    by every domain path, so a stored padded one arrived by
    hand edit or a damaged restore, and it is an error for the
    same reason a padded status is.
    """
    return core._shaped_family(store, schema, _is_enum_spelling, core._padded_text)


# Tallies the measure family does not spell: gateline entries
# and exits, crossing barriers, bells and lights, bike spaces,
# drill participants, catering quantities, paths through a
# section, a pack's services, cancellations and measured
# arrivals, an overbook allowance. Each is a headcount or
# a fitting count by name -- a negative entry count or
# barrier count names nothing a
# register can hold. Warning beside the other measure
# families: only the owning register can say whether a signed
# correction was intended. ``*_paths`` is judged here; the
# per-hour path rate stays with the quantity family.
TALLY_COLUMNS = (
    "entries",
    "exits",
    "rejected",
    "barriers",
    "bells",
    "lights",
    "spaces",
    "headcount",
    "participants",
    "evacuated",
    "qty",
    "passengers_affected",
    "expected_tickets",
    "prior_offences",
    "doors_checked",
    "accessible_toilets",
    "hearing_loops",
    "aspects",
    "booking_limit",
    "remaining",
    "paths_displaced",
    "services",
    "cancelled",
    "measured_arrivals",
    "overbook_allowance",
)


def _is_tally(column: str) -> bool:
    return column in TALLY_COLUMNS or column.endswith("_paths")


def negative_tally_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Negative headcounts, fitting counts and path tallies."""
    return core._shaped_family(store, schema, _is_tally, core._below_zero)


_is_position = core._named("platform", "rank")


def non_positive_position_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Platform and fare-bucket rank numbers at or below zero.

    Platforms are numbered from one in every station plan and
    fare buckets rank from one in every catalogue, so a stored
    zero or negative position names a place no passenger can
    be sent to and a rank no sale can take. The sequence
    family judges ordering keys; this judges named positions,
    which boards and departure screens print as facts. A null
    platform stays unflagged -- a stop whose platform is not
    yet allocated is a stated fact -- but a platform zero is a
    claim about a place that cannot exist, so it is an error.
    """
    return core._shaped_family(store, schema, _is_position, core._at_or_below_zero)


_is_contact = core._named("email", "contact", "complainant_contact")


def blank_contact_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Contact columns filled in with blank text.

    A null contact is a stated fact: nobody left a way to be
    reached. A blank-string contact claims reachability and
    records none of it, so a complaint reply, a loyalty
    statement or a tenant notice is addressed to nobody while
    the register looks complete. Warning, like the blank
    owner: the row stays addressable by its own key, only the
    person behind it cannot be reached.
    """
    return core._shaped_family(store, schema, _is_contact, core._blank_text)


def _malformed_email(column: str) -> str:
    """Present, non-blank, yet not addressable as an email."""
    trimmed = f'trim("{column}")'
    return (
        f'"{column}" IS NOT NULL AND {trimmed} <> ' + "'' AND ("
        f"instr({trimmed}, '@') <= 1 "
        f"OR instr(substr({trimmed}, instr({trimmed}, '@') + 1), '.') = 0 "
        f"OR {trimmed} LIKE '% %' "
        f"OR substr({trimmed}, -1) = '.')"
    )


_is_email = core._named("email")


def malformed_email_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Stored email addresses no mail system could deliver to.

    The blank-contact family judges an address recorded as
    nothing; this judges one recorded as something that is not
    an address -- no ``@``, no dotted domain, a space inside.
    Every writer validates the shape on the way in, so a
    malformed stored address arrived by hand edit or a damaged
    restore, and every statement or notice sent to it fails
    silently at the mail layer rather than in the register.
    Warning: only the owning register can say whether the
    value was a placeholder for a member reached another way.
    """
    return core._shaped_family(store, schema, _is_email, _malformed_email)


# (family name, severity, runner) for the spelling families,
# in catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
SPELLING_FAMILIES = (
    ("blank_enum_spelling", "warning", blank_enum_spelling_checks),
    ("padded_enum_spelling", "error", padded_enum_spelling_checks),
    ("negative_tally", "warning", negative_tally_checks),
    ("non_positive_position", "error", non_positive_position_checks),
    ("blank_contact", "warning", blank_contact_checks),
    ("malformed_email", "warning", malformed_email_checks),
)

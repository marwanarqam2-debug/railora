"""Shape families: stored values whose spelling breaks their role.

Split from :mod:`railora.data_quality` at the shape seam, beside
the reference families in :mod:`railora.data_quality_refs`. The
families here judge how a value is spelled, not what it points
at: an identifier padded with whitespace no lookup will ever
match, an actor column that was filled in with nothing, a
classification left blank where the register bothered to state
one. Each is declared over column shapes the live schema
exposes, so a new register is covered the day its migration
lands, and each counts only -- never row contents -- like every
other coherence family.
"""

from __future__ import annotations

from railora import values
from railora.data_quality_core import _count_family, _shaped_family
from railora.store import Store


def padded_identifier_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Codes and references padded with surrounding whitespace.

    A blank identifier is the blank families' business; this is
    the subtler corruption beside it. ``' IC1'`` is not blank,
    so it passes every presence check, yet no CLI leaf, audit
    line or cross-register reference spelled ``IC1`` will ever
    address the row: the register holds work that exists but
    cannot be named. No domain path writes a padded code --
    identifiers are stripped on the way in -- so a stored one
    arrived by hand edit or a damaged restore, and it is an
    error wherever it sits.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column in ("code", "reference"),
        predicate=lambda column: (
            f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' '
            f'AND "{column}" <> trim("{column}")'
        ),
    )


def _blank_text(column: str) -> str:
    """Present but blank: the spelling both blank families judge."""
    return f'"{column}" IS NOT NULL AND trim("{column}") = \'\''


def blank_actor_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Actor columns filled in with blank text.

    A null ``approved_by`` is a stated fact: the approval has
    not happened yet. A blank-string ``approved_by`` is a
    different claim -- somebody acted, and the record refuses
    to say who -- which breaks the attribution every mutation
    in this system is supposed to carry. Warning rather than
    error: the row itself is still addressable and coherent,
    and only its register can say whether the blank was a
    redaction rather than corruption.
    """
    return _shaped_family(
        store, schema, matches=lambda column: column.endswith("_by"), predicate=_blank_text
    )


# Classification spellings: the column names under which a
# register states what kind of thing a row is. A null
# classification can be an honest "not yet triaged"; a blank
# one is a classification that was recorded as nothing, which
# every board grouping by kind silently buckets apart from
# both the classified rows and the honestly unclassified ones.
CLASSIFICATION_SUFFIXES = ("_kind", "_category", "_severity")


def _is_classification(column: str) -> bool:
    return column in ("kind", "category", "severity") or column.endswith(CLASSIFICATION_SUFFIXES)


def blank_classification_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Kind, category and severity columns blank but present."""
    return _shaped_family(store, schema, matches=_is_classification, predicate=_blank_text)


def duplicate_key_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Rows sharing a natural key with another row in its register.

    The schema declares most codes and references unique, so a
    duplicate can only exist where a restore dropped the index
    or a hand edit rebuilt the table without it -- precisely
    the state where every lookup by that key starts answering
    with whichever row SQLite visits first. The count is rows
    sharing a key, not surplus rows: both twins are equally
    unaddressable. Blank keys stay with the blank families.
    """
    specs = [
        (
            table,
            column,
            f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' '  # noqa: S608
            f'AND "{column}" IN (SELECT "{column}" FROM "{table}" '
            f'WHERE "{column}" IS NOT NULL GROUP BY "{column}" HAVING COUNT(*) > 1)',
        )
        for table, columns in schema.items()
        for column in columns
        if column in ("code", "reference")
    ]
    return _count_family(store, specs)


# Instant pairs, by the spellings the registers use: a report
# and its resolution, a creation and its last update. Both ends
# are written as ISO timestamps through the same parser, so a
# stored pair whose end precedes its start was inverted by hand
# edit or clock damage, and every duration judged over it comes
# out negative. An unset end is a stated fact, not inversion.
TIMESTAMP_RANGE_PAIRS = (
    ("reported_at", "resolved_at"),
    ("created_at", "updated_at"),
    ("opened_at", "closed_at"),
    ("submitted_at", "decided_at"),
    ("requested_at", "decided_at"),
    ("filed_at", "closed_at"),
    ("issued_at", "paid_at"),
    ("booked_at", "cancelled_at"),
)


def inverted_timestamp_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Stored instant pairs whose end precedes their start."""
    specs = [
        (
            table,
            f"{start}..{end}",
            f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL '
            f'AND datetime("{start}") IS NOT NULL '
            f'AND datetime("{end}") IS NOT NULL '
            f'AND datetime("{start}") > datetime("{end}")',
        )
        for start, end in TIMESTAMP_RANGE_PAIRS
        for table, columns in schema.items()
        if start in columns and end in columns
    ]
    return _count_family(store, specs)


def sequence_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Non-positive sequence numbers in ordered registers.

    A ``stop_seq`` orders a service's calls and a ``from_seq`` /
    ``to_seq`` pair bounds a span of them; every writer numbers
    from one, so a zero or negative sequence is a row no
    ordering can place -- it sorts before the first stop while
    claiming to be part of the sequence. Warning: the row is
    still readable, only its place in the order is a lie.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column == "seq" or column.endswith("_seq"),
        predicate=_at_or_below_zero,
    )


# Tenths are scaled measures: punctuality in tenths of a
# percent, mean delay in tenths of a minute, a benefit-cost
# ratio in tenths. Temperature tenths are the signed exception
# -- a frost threshold below zero is the whole point of the
# column -- so they are excluded by prefix, as the signed
# minute and basis-point columns are excluded by name in the
# families beside this one. Punctuality shares are bounded
# above as well: 1000 tenths is the whole service on time.
SIGNED_TENTHS_PREFIX = "temp_"
WHOLE_SHARE_TENTHS = (
    "ppm_tenths",
    "right_time_tenths",
    "target_ppm_tenths",
    "target_right_time_tenths",
)


def _is_scaled_tenths(column: str) -> bool:
    return column.endswith("_tenths") and not column.startswith(SIGNED_TENTHS_PREFIX)


def _tenths_bound(column: str) -> str:
    if column in WHOLE_SHARE_TENTHS:
        return f'"{column}" < 0 OR "{column}" > 1000'
    return f'"{column}" < 0'


def tenths_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative scaled tenths, and punctuality shares over whole."""
    return _shaped_family(
        store,
        schema,
        matches=lambda column: (
            column.endswith("_tenths") and not column.startswith(SIGNED_TENTHS_PREFIX)
        ),
        predicate=lambda column: (
            f'"{column}" < 0 OR "{column}" > 1000'
            if column in WHOLE_SHARE_TENTHS
            else f'"{column}" < 0'
        ),
    )


def blank_reason_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Reason columns filled in with blank text.

    A null ``void_reason`` beside a live row is a stated fact:
    nothing was voided. A blank-string reason beside a voided
    row is a decision whose justification was recorded as
    nothing, and every later audit of why the work stopped
    reads an empty answer. Warning, like the blank actor: the
    row is addressable, only its justification is missing.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column == "reason" or column.endswith("_reason"),
        predicate=_blank_text,
    )


def blank_owner_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Owner columns filled in with blank text.

    An unowned register row (null owner) is work awaiting an
    owner, stated honestly. A blank owner claims ownership by
    nobody: escalation lists group it apart from both the owned
    rows and the honestly unowned ones, so it falls out of
    every queue an operator actually reads. Warning for the
    same reason as the blank actor beside it.
    """
    return _shaped_family(
        store, schema, matches=lambda column: column == "owner", predicate=_blank_text
    )


def padded_status_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Lifecycle statuses padded with surrounding whitespace.

    A blank status is the blank family's error; this is its
    subtler neighbour. ``' published'`` is not blank, so it
    passes presence, yet no status filter, board grouping or
    lifecycle transition spelled ``published`` will ever match
    it: the row vanishes from every state-based report while
    still counting in the register total. No domain path writes
    a padded status -- statuses are enum spellings -- so a
    stored one arrived by hand edit, and it is an error.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column == "status",
        predicate=lambda column: (
            f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' '
            f'AND "{column}" <> trim("{column}")'
        ),
    )


# Quantities and rates the measure family does not spell: a
# scaled quantity, a per-day or per-hour rate, a power rating, a
# component life in kilometres. Each is a magnitude by name -- a
# negative trains-per-day or feeder capacity names nothing a
# register can hold -- judged at warning severity beside the
# measures, because only the owning register can say whether a
# signed correction was intended. ``quantity_kg`` and
# ``quantity_milli_litres`` stay with the measure family, whose
# ``_kg``/``_litres`` suffixes already cover them exactly once.
QUANTITY_SUFFIXES = ("_per_day", "_per_hour", "_per_leg", "_kw")
QUANTITY_COLUMNS = ("life_km", "planned_units", "separation_wagons")


def _is_quantity(column: str) -> bool:
    return (
        column.startswith("quantity_")
        or column.endswith(QUANTITY_SUFFIXES)
        or column in QUANTITY_COLUMNS
    ) and not column.endswith(("_kg", "_litres"))


def negative_quantity_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative quantities, rates and power ratings."""
    return _shaped_family(
        store, schema, matches=_is_quantity, predicate=lambda column: f'"{column}" < 0'
    )


# Register dimensions with declared bounds: a station's
# platform count and fare zone, a section's track count. The
# writers bound each (platforms 1..40, zone 1..99, tracks
# 1..4), so a stored value outside its span -- zero platforms,
# a three-digit zone, nine tracks -- arrived by hand edit and
# silently breaks every capacity and fare judgement that reads
# it. Warning: the row is addressable, its shape is the lie.
DIMENSION_BOUNDS = {"platforms": (1, 40), "zone": (1, 99), "tracks": (1, 4)}


def dimension_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Platform, zone and track counts outside declared bounds."""
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column in DIMENSION_BOUNDS,
        predicate=lambda column: (
            f'"{column}" < {DIMENSION_BOUNDS[column][0]} '
            f'OR "{column}" > {DIMENSION_BOUNDS[column][1]}'
        ),
    )


def _padded_text(column: str) -> str:
    """Present, non-blank, yet padded: the spelling padded families judge."""
    return f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' AND "{column}" <> trim("{column}")'


def _below_zero(column: str) -> str:
    """A magnitude below zero, for the scaled-measure family."""
    return f'"{column}" < 0'


def _at_or_below_zero(column: str) -> str:
    """An id naming no row, for the non-positive-id family."""
    return f'"{column}" <= 0'


def blank_annotation_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Note and description columns filled in with blank text.

    A null note is a stated fact: nothing needed annotating. A
    blank-string note claims an annotation was made and records
    none of it, so the next operator reads a register that looks
    explained and is not -- the same quiet corruption as a blank
    reason, one register over. Descriptions are judged with the
    notes because they play the same role at catalogue scale: a
    fare or facility described as blank text is listed beside
    described neighbours as if its description were merely short.
    Warning, like the blank reason: the row stays addressable,
    only its explanation is missing.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: (
            column in ("note", "notes", "description") or column.endswith("_note")
        ),
        predicate=_blank_text,
    )


def padded_classification_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Kind, category and severity spellings padded with whitespace.

    The blank-classification family judges a classification
    recorded as nothing; this is its subtler neighbour, beside
    the padded status. ``' urgent'`` is not blank, so it passes
    presence, yet no board grouping by severity, no filter
    spelled ``urgent`` and no escalation rule keyed on the word
    will ever match it: the row is classified in a vocabulary
    of one. Classifications are enum spellings written without
    padding by every domain path, so a stored padded one arrived
    by hand edit or a damaged restore, and it is an error for
    the same reason a padded status is: state-based reports
    silently lose the row while register totals still count it.
    """
    return _shaped_family(
        store,
        schema,
        matches=_is_classification,
        predicate=_padded_text,
    )


# Span pairs that are not dates, instants or clock minutes: a
# crew link covering diagram stops, a lineside inspection
# covering metres, an electrical section covering chainage, a
# deferral or programme covering calendar years. The migrations
# check each pair in the same direction, so a stored span whose
# end precedes its start was inverted after the checks were
# dropped. Clock-minute pairs stay out: a window may legitimately
# run past midnight in next-day minutes, so their order is the
# owning register's judgement, not a shape judgement.
SPAN_PAIRS = (
    ("from_seq", "to_seq"),
    ("from_m", "to_m"),
    ("start_chainage_m", "end_chainage_m"),
    ("from_year", "to_year"),
    ("starts_year", "ends_year"),
)


def inverted_span_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Stored stop, metre, chainage and year spans running backwards.

    Every span report -- stops covered, metres inspected, years
    deferred -- subtracts start from end, so an inverted span
    yields a negative length that boards either clamp to zero,
    hiding the work, or publish as a negative quantity. Equality
    is not judged: a single-stop crew link is a span of one,
    stated honestly. An unset end is likewise a stated fact in
    registers whose span is still open.
    """
    specs = [
        (
            table,
            f"{start}..{end}",
            f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL AND "{end}" < "{start}"',
        )
        for start, end in SPAN_PAIRS
        for table, columns in schema.items()
        if start in columns and end in columns
    ]
    return _count_family(store, specs)


def non_positive_id_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Surrogate and reference ids at or below zero.

    Every register's ``id`` is minted by SQLite from one upward,
    and every ``*_id`` reference copies such an id, so a stored
    zero or negative id names no row that ever existed. Declared
    foreign keys catch some of these under the foreign-key
    family, but polymorphic references -- an audit ``entity_id``,
    a link's target -- declare no foreign key by design, and a
    non-positive value there silently joins to nothing in every
    report that follows it. A null reference stays unflagged:
    an unlinked row is a stated fact, a row linked to id zero
    is a claim about a row that cannot exist, so this is an
    error wherever it sits.
    """
    return _shaped_family(
        store,
        schema,
        matches=lambda column: column == "id" or column.endswith("_id"),
        predicate=_at_or_below_zero,
    )


# Scaled measures the measure family does not spell: energy in
# milli-kilowatt-hours, carbon in grams, areas in square metres,
# snow and vegetation in centimetres, brake force in kilonewtons,
# and the electrical magnitudes named outright. Each is a
# magnitude by unit -- a negative feeder energy or snow depth
# names nothing a register can hold. ``quantity_milli`` stays
# with the quantity family, whose prefix already covers it
# exactly once, so the milli suffix excludes that prefix here.
SCALED_MEASURE_SUFFIXES = ("_milli_kwh", "_grams", "_sqm", "_cm", "_kn", "_milli")
ELECTRICAL_MAGNITUDES = ("voltage_v", "supply_voltage_v", "max_current_a", "uplift_force_n")


def _is_scaled_measure(column: str) -> bool:
    return column in ELECTRICAL_MAGNITUDES or (
        column.endswith(SCALED_MEASURE_SUFFIXES) and not column.startswith("quantity_")
    )


def negative_scaled_measure_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Negative scaled energy, carbon, area and electrical measures.

    Warning beside the other measure families: only the owning
    register can say whether a signed correction was intended,
    but a settlement or safety judgement reading a negative
    milli-kilowatt-hour total will quietly net it against real
    generation until somebody asks why the feeder ran backwards.
    """
    return _shaped_family(
        store,
        schema,
        matches=_is_scaled_measure,
        predicate=_below_zero,
    )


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


def _is_enum_spelling(column: str) -> bool:
    return column in ENUM_SPELLING_COLUMNS


def blank_enum_spelling_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Role, channel, class and outcome columns blank but present."""
    return _shaped_family(store, schema, matches=_is_enum_spelling, predicate=_blank_text)


def padded_enum_spelling_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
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
    return _shaped_family(store, schema, matches=_is_enum_spelling, predicate=_padded_text)


# Tallies the measure family does not spell: gateline entries
# and exits, crossing barriers, bells and lights, bike spaces,
# drill participants, catering quantities, paths through a
# section. Each is a headcount or a fitting count by name -- a
# negative entry count or barrier count names nothing a
# register can hold. Warning beside the other measure
# families: only the owning register can say whether a signed
# correction was intended. ``*_paths`` is judged here; the
# per-hour path rate stays with the quantity family.
TALLY_COLUMNS = (
    "entries",
    "exits",
    "barriers",
    "bells",
    "lights",
    "spaces",
    "headcount",
    "participants",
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
)


def _is_tally(column: str) -> bool:
    return column in TALLY_COLUMNS or column.endswith("_paths")


def negative_tally_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Negative headcounts, fitting counts and path tallies."""
    return _shaped_family(store, schema, matches=_is_tally, predicate=_below_zero)


def _is_position(column: str) -> bool:
    return column in ("platform", "rank")


def non_positive_position_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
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
    return _shaped_family(store, schema, matches=_is_position, predicate=_at_or_below_zero)


def _is_contact(column: str) -> bool:
    return column in ("email", "contact", "complainant_contact")


def blank_contact_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Contact columns filled in with blank text.

    A null contact is a stated fact: nobody left a way to be
    reached. A blank-string contact claims reachability and
    records none of it, so a complaint reply, a loyalty
    statement or a tenant notice is addressed to nobody while
    the register looks complete. Warning, like the blank
    owner: the row stays addressable by its own key, only the
    person behind it cannot be reached.
    """
    return _shaped_family(store, schema, matches=_is_contact, predicate=_blank_text)


def _malformed_email(column: str) -> str:
    """Present, non-blank, yet not addressable as an email."""
    trimmed = f'trim("{column}")'
    return (
        f'"{column}" IS NOT NULL AND {trimmed} <> '
        " AND ("
        f"instr({trimmed}, '@') <= 1 "
        f"OR instr(substr({trimmed}, instr({trimmed}, '@') + 1), '.') = 0 "
        f"OR {trimmed} LIKE '% %' "
        f"OR substr({trimmed}, -1) = '.')"
    )


def _is_email(column: str) -> bool:
    return column == "email"


def malformed_email_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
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
    return _shaped_family(store, schema, matches=_is_email, predicate=_malformed_email)


# (family name, severity, runner) for the shape families, in
# catalogue order. Declared here, beside the runners, so the
# family table in railora.data_quality states the original
# families and extends itself with these in one line.
SHAPE_FAMILIES = (
    ("padded_identifier", "error", padded_identifier_checks),
    ("blank_actor", "warning", blank_actor_checks),
    ("blank_classification", "warning", blank_classification_checks),
    ("duplicate_key", "error", duplicate_key_checks),
    ("inverted_timestamp_range", "error", inverted_timestamp_checks),
    ("non_positive_sequence", "warning", sequence_checks),
    ("tenths_out_of_range", "warning", tenths_checks),
    ("blank_reason", "warning", blank_reason_checks),
    ("blank_owner", "warning", blank_owner_checks),
    ("padded_status", "error", padded_status_checks),
    ("negative_quantity", "warning", negative_quantity_checks),
    ("dimension_out_of_range", "warning", dimension_checks),
    ("blank_annotation", "warning", blank_annotation_checks),
    ("padded_classification", "error", padded_classification_checks),
    ("inverted_span", "error", inverted_span_checks),
    ("non_positive_id", "error", non_positive_id_checks),
    ("negative_scaled_measure", "warning", negative_scaled_measure_checks),
    ("blank_enum_spelling", "warning", blank_enum_spelling_checks),
    ("padded_enum_spelling", "error", padded_enum_spelling_checks),
    ("negative_tally", "warning", negative_tally_checks),
    ("non_positive_position", "error", non_positive_position_checks),
    ("blank_contact", "warning", blank_contact_checks),
    ("malformed_email", "warning", malformed_email_checks),
)

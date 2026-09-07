"""Shared machinery for the coherence check families.

Split from :mod:`railora.data_quality` at the machinery seam:
the schema reader, the UNION ALL count runner and the
column-shape walk every family is declared through. Families
state what to judge; this module states how a judgement is
run, once, so a new family cannot quietly count differently.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from railora import values
from railora.store import Store

SEVERITIES = ("error", "warning")

# The live-schema shape every family is declared over: table
# name to its column names, read from the database itself.
Schema = dict[str, list[str]]

# One coherence family runner: store and live schema in,
# findings out, stated once for every leaf family tuple.
Runner = Callable[[Store, Schema], list[values.Report]]


def _issues(finding: values.Report) -> int:
    """A finding's issue count, typed at the one place it is read."""
    issues = finding["issues"]
    return issues if isinstance(issues, int) else 0


def _schema(store: Store) -> dict[str, list[str]]:
    """Table name to column names, from the live schema only."""
    tables = store.table_names()
    return {
        table: [str(col["name"]) for col in store.fetchall(f'PRAGMA table_info("{table}")')]
        for table in tables
    }


def _count_family(store: Store, specs: list[tuple[str, str, str]]) -> list[values.Report]:
    """Run one UNION ALL count query for a family of checks.

    Each spec is ``(table, column, predicate_sql)``; the predicate
    is a literal fragment from this module and the identifiers
    come from the schema, so nothing caller-supplied reaches SQL.
    Only tables with findings are returned, worst first.
    """
    if not specs:
        return []
    query = " UNION ALL ".join(
        f'SELECT ? AS tbl, ? AS col, COUNT(*) AS issues FROM "{table}" WHERE {predicate}'  # noqa: S608
        for table, _column, predicate in specs
    )
    params = tuple(part for table, column, _p in specs for part in (table, column))
    findings = [
        {"table": str(row["tbl"]), "column": str(row["col"]), "issues": int(row["issues"])}
        for row in store.fetchall(query, params)
        if int(row["issues"]) > 0
    ]
    return sorted(findings, key=lambda f: (-_issues(f), str(f["table"])))


def _shaped_family(
    store: Store,
    schema: Schema,
    matches: Callable[[str], bool],
    predicate: Callable[[str], str],
) -> list[values.Report]:
    """One check family over every column of a declared shape.

    The value-shape families differ only in which column names
    they claim and what predicate judges them; stating that
    walk once keeps each family a declaration rather than a
    restated comprehension.
    """
    return _count_family(
        store,
        [
            (table, column, predicate(column))
            for table, columns in schema.items()
            for column in columns
            if matches(column)
        ],
    )


def _blank_text(column: str) -> str:
    """Present but blank: the spelling the blank families judge."""
    return f'"{column}" IS NOT NULL AND trim("{column}") = \'\''


def _blank_or_absent(column: str) -> str:
    """Blank or null: the spelling the key and label families judge.

    Unlike the blank-text families, where a null is a stated
    absence, a natural key or a human label has no honest
    null: absent and blank are the same unaddressable row,
    stated once here for both families.
    """
    return f"trim(coalesce({column}, '')) = ''"


def _padded_text(column: str) -> str:
    """Present, non-blank, yet padded: the spelling padded families judge."""
    return f'"{column}" IS NOT NULL AND trim("{column}") <> \'\' AND "{column}" <> trim("{column}")'


def _below_zero(column: str) -> str:
    """A magnitude below zero, for the measure and tally families."""
    return f'"{column}" < 0'


def _at_or_below_zero(column: str) -> str:
    """A number naming nothing, for the sequence, id and position families."""
    return f'"{column}" <= 0'


def _outside_span(low: int, high: int) -> Callable[[str], str]:
    """The predicate for a declared span, stated once.

    Aspect counts, grades, ratings, levels, priorities,
    gauges and order quantities each declare a span in
    their migration and differ only in its ends; stating
    the outside-span predicate here keeps each family a
    declaration of its ends rather than a restated
    comparison. Null stays unjudged: absence is a stated
    scope, not a value outside the span.
    """

    def predicate(column: str) -> str:
        return f'"{column}" NOT BETWEEN {low} AND {high}'

    return predicate


def _below_floor(floor: int) -> Callable[[str], str]:
    """Below a signed floor: how early is too early, stated once.

    A signed delay and a signed mean delay each declare how
    far below zero an honest early running may state; the
    families beside them judge the top, and this judges the
    bottom no register declares. Null stays unjudged, as
    absence is a stated scope.
    """

    def predicate(column: str) -> str:
        return f'"{column}" < {floor}'

    return predicate


def _outside_span_or_zero(low: int, high: int) -> Callable[[str], str]:
    """Outside a signed span, or zero where zero states nothing.

    A pricing adjustment declares a signed span and forbids
    the zero inside it -- an adjustment of nothing is a rule
    that adjusts nothing -- stated here beside the span
    predicate so the family declares only its ends.
    """

    def predicate(column: str) -> str:
        return f'"{column}" NOT BETWEEN {low} AND {high} OR "{column}" = 0'

    return predicate


def _not_in_values(values: tuple[int, ...]) -> Callable[[str], str]:
    """Outside a declared set of values, stated once.

    A compensation tier declares its percents as a set, not
    a span: 40 lies between 25 and 50 yet no tier states
    it. The family declares the set and this states the
    membership test. Null stays unjudged.
    """
    stated = ", ".join(str(value) for value in values)

    def predicate(column: str) -> str:
        return f'"{column}" NOT IN ({stated})'

    return predicate


def _past_ceiling(ceiling: int) -> Callable[[str], str]:
    """The predicate for a declared ceiling, stated once.

    A clock minute past 1439, a voltage past 50000, a sight
    distance past 5000: each family judges only the top of
    its span, because the negative side belongs to the
    measure or minute family that already claims the
    column. Stating the ceiling predicate here keeps each
    family a declaration of its ceiling rather than a
    restated comparison. Null stays unjudged, as absence
    is a stated scope.
    """

    def predicate(column: str) -> str:
        return f'"{column}" > {ceiling}'

    return predicate


def _zero_or_past(ceiling: int) -> Callable[[str], str]:
    """Zero, or past the ceiling: the span with no floor but one.

    A headway, an inspection interval and a planned consist
    each declare 1..ceiling, with the negative side already
    judged by the minute, measure or quantity family that
    claims the column. What remains is the zero that names
    nothing and the figure past every declared span,
    stated once here beside the ceiling predicate.
    """

    def predicate(column: str) -> str:
        return f'"{column}" = 0 OR "{column}" > {ceiling}'

    return predicate


def _below_floor_or_past(floor: int, ceiling: int) -> Callable[[str], str]:
    """Present yet below the floor, or past the ceiling.

    A declared speed, a structure clearance and a contact
    height each declare floor..ceiling, with the negative
    side already judged by the measure family that claims
    the column. What remains is the present value under
    the floor no register declares and the figure past
    the ceiling, stated once here so a family declares
    only its ends.
    """

    def predicate(column: str) -> str:
        return f'("{column}" BETWEEN 0 AND {floor - 1}) OR "{column}" > {ceiling}'

    return predicate


def _past_named_ceilings(ceilings: dict[str, int]) -> Callable[[str], str]:
    """Past the ceiling each named column declares, stated once.

    Traffic volumes, seat counts and buffers each declare a
    different ceiling per column spelling; the family states
    the table and this states the comparison, so a ceiling
    cannot be judged two ways in two leaves. Null stays
    unjudged, as absence is a stated scope.
    """

    def predicate(column: str) -> str:
        return f'"{column}" > {ceilings[column]}'

    return predicate


def _zero_or_past_named_ceilings(
    ceilings: dict[str, int], zero_columns: tuple[str, ...]
) -> Callable[[str], str]:
    """Zero where named, or past the ceiling each column declares.

    A fare-evasion survey checks at least one ticket and
    an enhancement adds at least one path, while the
    invalid count and extra minutes beside them may
    honestly be zero; each family states its ceilings
    and which spellings forbid zero, and this states
    the comparison once. Null stays unjudged, as
    absence is a stated scope.
    """
    forbidden_zero = frozenset(zero_columns)

    def predicate(column: str) -> str:
        past = f'"{column}" > {ceilings[column]}'
        return f'"{column}" = 0 OR {past}' if column in forbidden_zero else past

    return predicate


def _below_named_floors(floors: dict[str, int]) -> Callable[[str], str]:
    """Present yet below the floor each named column declares.

    A group request seats at least two and a component
    life at least one day, with the negative side already
    judged by the measure family that claims the column.
    What remains is the present value under its floor,
    stated here beside the ceiling table so each family
    declares only its floors. Null stays unjudged, as
    absence is a stated scope.
    """

    def predicate(column: str) -> str:
        return f'"{column}" >= 0 AND "{column}" < {floors[column]}'

    return predicate


def _outside_named_spans(spans: dict[str, tuple[int, int]]) -> Callable[[str], str]:
    """Outside the span each named column declares, stated once.

    Axle loads and heights declare a different floor and
    ceiling per spelling, with the negative side already
    judged by the measure family that claims the column.
    What remains is the present value under its floor or
    past its ceiling, stated here beside the ceiling table
    so each family declares only its spans.
    """

    def predicate(column: str) -> str:
        floor, ceiling = spans[column]
        return _below_floor_or_past(floor, ceiling)(column)

    return predicate


def _named(*names: str) -> Callable[[str], bool]:
    """The matcher for columns claimed by name, stated once.

    Most families claim their columns by exact name -- a
    verdict, a gauge, a declared spelling tuple -- and
    differ only in the names; stating the membership test
    here keeps each family a declaration of its names
    beside the comment that justifies them, rather than a
    restated comparison per family.
    """
    claimed = frozenset(names)

    def matches(column: str) -> bool:
        return column in claimed

    return matches


def _suffixed(*suffixes: str, exact: tuple[str, ...] = ()) -> Callable[[str], bool]:
    """The matcher for columns claimed by suffix, stated once.

    Actor, classification, sequence, reason, annotation and
    id columns are claimed by how their name ends, sometimes
    beside the bare spelling itself; stating the suffix test
    here keeps each family a declaration of its endings
    rather than a restated lambda per family.
    """
    claimed = frozenset(exact)

    def matches(column: str) -> bool:
        return column in claimed or column.endswith(suffixes)

    return matches


def _paired_family(
    store: Store,
    schema: Schema,
    pairs: tuple[tuple[str, str], ...],
    condition: Callable[[str, str], str],
) -> list[values.Report]:
    """One check family over declared column pairs, stated once.

    Instant pairs and span pairs differ only in the pairs
    they declare and the condition that judges them; the
    walk over tables holding both ends, and the
    ``start..end`` column spelling findings carry, are
    stated here so a pair family cannot count differently.
    """
    return _count_family(
        store,
        [
            (table, f"{start}..{end}", condition(start, end))
            for start, end in pairs
            for table, columns in schema.items()
            if start in columns and end in columns
        ],
    )


def _inverted_date_pair(start: str, end: str) -> str:
    """A date pair whose end precedes its start, stated once.

    Validity windows and deadlines differ only in the
    pairs they declare; both judge a stored end before
    its start, with an unset end a stated fact and an
    unreal date left to the invalid-date family. Equal
    dates are not inversion: a same-day window or
    deadline is stated honestly.
    """
    return (
        f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL '
        f'AND "{start}" = date("{start}") AND "{end}" = date("{end}") '
        f'AND "{end}" < "{start}"'
    )


def _value_equivalence(
    stated: dict[tuple[str, str], tuple[str, bool]],
) -> Callable[[str, str], str]:
    """A word stated exactly when its companion is, stated once.

    A closed status with its closed date, a network scope
    with no scope code, a valid result with no reason:
    each family declares its pairs and the word each pair
    states, and whether that word means the companion is
    present or absent. This states the mismatch -- word
    without companion, or companion without word -- so a
    conditional family cannot judge one direction only.
    """

    def condition(word: str, companion: str) -> str:
        value, present = stated[(word, companion)]
        stated_word = f"\"{word}\" = '{value}'"
        stated_companion = f'"{companion}" IS NOT NULL'
        if not present:
            stated_companion = f'"{companion}" IS NULL'
        return f"({stated_word}) <> ({stated_companion})"

    return condition


def _presence_mismatch(start: str, end: str) -> str:
    """Companions stated one without the other, stated once.

    An opening minute without its closing, an actor
    without the stamp of their action: the pair is
    declared together or not at all, so exactly one
    present is the mismatch, whichever half survived.
    """
    return f'("{start}" IS NULL) <> ("{end}" IS NULL)'


def _both_absent(start: str, end: str) -> str:
    """Either-or companions stated as neither, stated once.

    A stop with no arrival and no departure, a life with
    no kilometres and no days: at least one is declared,
    so both absent is the mismatch. Both present is a
    stated fact, never judged here.
    """
    return f'"{start}" IS NULL AND "{end}" IS NULL'


def _word_requires(
    stated: dict[tuple[str, str], tuple[tuple[str, ...], str, bool]],
) -> Callable[[str, str], str]:
    """A stated word requiring its companion, stated once.

    Where the conditional families judge an equivalence --
    word exactly when companion -- an implication judges
    one direction only: an escalated case owes its reason,
    a neutral section owes no feeder, a result that is not
    a pass owes its findings. Each family declares its
    pairs, the words that trigger the requirement (or, with
    the negate flag, the one word that excuses it) and
    what the companion must be -- present, absent or
    non-blank -- and this states the breach, so an
    implication cannot quietly judge the converse a
    neighbouring register states honestly.
    """

    def condition(word: str, companion: str) -> str:
        values, requirement, negate = stated[(word, companion)]
        listed = ", ".join(f"'{value}'" for value in values)
        trigger = f'"{word}" NOT IN ({listed})' if negate else f'"{word}" IN ({listed})'
        breach = {
            "present": f'"{companion}" IS NULL',
            "absent": f'"{companion}" IS NOT NULL',
            "nonblank": f"trim(coalesce(\"{companion}\", '')) = ''",
        }[requirement]
        return f"({trigger}) AND ({breach})"

    return condition


def _group_family(
    store: Store,
    schema: Schema,
    groups: tuple[tuple[str, ...], ...],
    condition: Callable[[tuple[str, ...]], str],
) -> list[values.Report]:
    """One check family over declared column groups, stated once.

    An invoice line naming exactly one of consignment,
    flow or lease, an action naming at least one of its
    hazard, incident or review: the group is the unit,
    not the pair, so the walk matches tables holding
    every column of a group and findings spell the group
    joined, beside the pair spelling.
    """
    return _count_family(
        store,
        [
            (table, "+".join(group), condition(group))
            for group in groups
            for table, columns in schema.items()
            if all(column in columns for column in group)
        ],
    )


def _present_count(group: tuple[str, ...]) -> str:
    """How many of a group are stated, as a SQL sum."""
    return " + ".join(f'("{column}" IS NOT NULL)' for column in group)


def _not_exactly_one(group: tuple[str, ...]) -> str:
    """A group stated as none, or as more than one."""
    return f"({_present_count(group)}) <> 1"


def _none_present(group: tuple[str, ...]) -> str:
    """A group stated as none of its members."""
    return f"({_present_count(group)}) = 0"


def _ordered_pair(*, strict: bool) -> Callable[[str, str], str]:
    """An ordered pair stated backwards, stated once.

    A facility window closes after it opens, a gust is at
    least its wind, an advance window's maximum is at
    least its minimum: each family declares its pairs and
    whether equality is a stated fact or a window with no
    width, and this states the inversion. An unset end
    stays unjudged, as absence is a stated scope.
    """
    operator = "<=" if strict else "<"

    def condition(start: str, end: str) -> str:
        return f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL AND "{end}" {operator} "{start}"'

    return condition


def _paired_runner(
    stated: Mapping[tuple[str, str], object],
    condition: Callable[[str, str], str],
) -> Runner:
    """One paired family over its declared pairs, stated once.

    The equivalence and implication families differ only
    in the pairs they declare and the condition judging
    them; stating the runner here keeps each leaf its
    tables and the comments justifying them, rather than
    a restated factory per leaf.
    """

    def runner(store: Store, schema: Schema) -> list[values.Report]:
        return _paired_family(store, schema, tuple(stated), condition)

    return runner


def _equal_pair(start: str, end: str) -> str:
    """Pair ends stated as the same end twice, stated once.

    A journey's origin and destination, a requester and
    authoriser: equal non-blank ends state the movement
    or check to itself. An unset end stays unjudged.
    """
    return (
        f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL '
        f'AND trim("{start}") <> \'\' AND "{start}" = "{end}"'
    )

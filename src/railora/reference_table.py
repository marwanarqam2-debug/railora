"""Serving for reference tables: handbook and glossary entries as data.

Crossings and structures both carry an operator handbook and a
glossary as dictionaries of entries, served whole, by key, or by
searching a word across named fields. That serving shape is stated
once here; each domain keeps only its table and the field names its
entries use, so guidance text can grow without the plumbing around
it being restated per domain.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from railora import values
from railora.errors import ValidationError

Table = dict[str, values.Report]

ShelfValue = TypeVar("ShelfValue")


def merge_shelves(*shelves: dict[str, ShelfValue]) -> dict[str, ShelfValue]:
    """One reference table from its shelves, refusing duplicate keys.

    Handbook and glossary tables grow shelf by shelf (a ``*_more``
    module, then one per desk), and the merges used to be a chain
    of ``dict.update`` calls: a key restated on a later shelf
    silently replaced the earlier entry, so guidance could change
    meaning with no diff naming the loss. Merging through here
    keeps shelf order and refuses a duplicate key by name at
    import, where the clash is still cheap to fix.
    """
    merged: dict[str, ShelfValue] = {}
    for shelf in shelves:
        for key, entry_value in shelf.items():
            if key in merged:
                raise ValueError(f"reference shelf key {key!r} is stated twice")
            merged[key] = entry_value
    return merged


def handbook_table(
    spec: dict[str, tuple[str, str, str]],
) -> Table:
    """A handbook declared as (title, guidance, command) tuples.

    The dict-of-dicts shape restated the same three keys per
    topic; declaring each topic as one tuple states the guidance
    once and derives the served shape here.
    """
    return {
        key: {"title": title, "guidance": guidance, "command": command}
        for key, (title, guidance, command) in spec.items()
    }


def glossary_table(spec: dict[str, tuple[str, str]]) -> Table:
    """A glossary declared as (term, definition) tuples."""
    return {
        key: {"term": term, "definition": definition}
        for key, (term, definition) in spec.items()
    }


def standards_table(spec: dict[str, tuple[str, object, str, str]]) -> Table:
    """Standards declared as (standard, value, unit, note) tuples.

    Standards shelves restated those four keys for every entry --
    over a hundred times in the revenue shelves alone -- so the
    repeated keys, not the guidance, dominated the files and the
    duplication measure. Declaring each standard as one tuple
    states the judgement once and derives the served shape here,
    beside the handbook and glossary tuple tables. The value stays
    an object: most standards quote a limit, some count a shelf.
    """
    return {
        key: {"standard": standard, "value": value, "unit": unit, "note": note}
        for key, (standard, value, unit, note) in spec.items()
    }


def entry(table: Table, key: str, *, field: str, key_name: str) -> values.Report:
    """One entry by key, refusing an unknown key by name."""
    chosen = values.require_choice(key, tuple(table), field=field)
    return {key_name: chosen, **table[chosen]}


def whole(table: Table, *, field: str, key_name: str, list_name: str) -> values.Report:
    """The whole table: key list plus every entry in table order."""
    return {
        list_name: list(table),
        "entries": [entry(table, key, field=field, key_name=key_name) for key in table],
    }


def search(
    table: Table,
    word: str,
    *,
    field: str,
    key_name: str,
    search_fields: tuple[str, ...],
    noun: str,
) -> values.Report:
    """Entries mentioning a word in any of the named text fields."""
    needle = values.require_text(word, field="word", max_length=80).lower()
    matches = [
        entry(table, key, field=field, key_name=key_name)
        for key, row in table.items()
        if any(needle in str(row[name]).lower() for name in search_fields)
    ]
    if not matches:
        raise ValidationError(
            f"no {noun} entry mentions {word!r}", code=f"{noun}_search"
        )
    return {"word": needle, "matches": matches, "match_count": len(matches)}


def handbook_search(table: Table, word: str) -> values.Report:
    """Handbook entries mentioning a word in title or guidance."""
    return search(
        table,
        word,
        field="topic",
        key_name="topic",
        search_fields=("title", "guidance"),
        noun="handbook",
    )


def glossary_search(table: Table, word: str) -> values.Report:
    """Glossary entries mentioning a word in term or definition."""
    return search(
        table,
        word,
        field="term",
        key_name="key",
        search_fields=("term", "definition"),
        noun="glossary",
    )


Serving = tuple[
    Callable[[], list[str]],
    Callable[[str], values.Report],
    Callable[[], values.Report],
    Callable[[str], values.Report],
]


def handbook_serving(table: Table) -> Serving:
    """The four handbook leaves for one table: topics, entry, whole, search.

    Every domain handbook was restating the same four wrappers over
    its table; stating the serving once here keeps each domain to
    its guidance text.
    """
    return (
        lambda: list(table),
        lambda topic: entry(table, topic, field="topic", key_name="topic"),
        lambda: whole(table, field="topic", key_name="topic", list_name="topics"),
        lambda word: handbook_search(table, word),
    )


def glossary_serving(table: Table) -> Serving:
    """The four glossary leaves for one table: terms, entry, whole, search."""
    return (
        lambda: list(table),
        lambda term: entry(table, term, field="term", key_name="key"),
        lambda: whole(table, field="term", key_name="key", list_name="terms"),
        lambda word: glossary_search(table, word),
    )


def standards_serving(table_fn: Callable[[], Table]) -> Serving:
    """The four standards leaves over a table built from live constants.

    Standards tables are functions, not data, because they read the
    enforced constants back out of the domain modules; the serving
    shape -- names, one entry, whole table, search -- is the same
    for every domain that publishes standards.
    """
    return (
        lambda: list(table_fn()),
        lambda name: entry(table_fn(), name, field="standard", key_name="key"),
        lambda: whole(
            table_fn(), field="standard", key_name="key", list_name="standards"
        ),
        lambda word: search(
            table_fn(),
            word,
            field="standard",
            key_name="key",
            search_fields=("standard", "note"),
            noun="standard",
        ),
    )


class ReferenceServing:
    """Handbook, glossary and standards serving for one domain.

    Domains publish all three tables together; stating the trio
    once keeps each reference module to its guidance text and its
    standards table, with the leaf names handlers and tests read
    as attributes.
    """

    def __init__(
        self,
        handbook_table: Table,
        glossary_table: Table,
        standards_table: Callable[[], Table],
    ) -> None:
        (
            self.handbook_topics,
            self.handbook_entry,
            self.handbook,
            self.handbook_search,
        ) = handbook_serving(handbook_table)
        (
            self.glossary_terms,
            self.glossary_entry,
            self.glossary,
            self.glossary_search,
        ) = glossary_serving(glossary_table)
        (
            self.standard_names,
            self.standard,
            self.standards,
            self.standard_search,
        ) = standards_serving(standards_table)

    def install(self, namespace: dict[str, object]) -> None:
        """Publish the leaf names into a reference module's namespace."""
        for leaf_name in (
            "handbook_topics",
            "handbook_entry",
            "handbook",
            "handbook_search",
            "glossary_terms",
            "glossary_entry",
            "glossary",
            "glossary_search",
            "standard_names",
            "standard",
            "standards",
            "standard_search",
        ):
            namespace[leaf_name] = getattr(self, leaf_name)

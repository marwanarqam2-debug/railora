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

from railora import values
from railora.errors import ValidationError

Table = dict[str, values.Report]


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
        raise ValidationError(f"no {noun} entry mentions {word!r}", code=f"{noun}_search")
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

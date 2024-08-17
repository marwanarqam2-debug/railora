"""Storage shape for the diagnostics bundle.

The bundle already states what the data is (counts, fingerprint)
and whether it is sound (integrity, audit shape). What it could
not answer is how the file itself is doing: how large it is, how
much of it is freelist waiting for a VACUUM, which tables carry
the rows, and how many schema objects the build is maintaining.
Those are the first questions when a database "feels slow" or a
backup grows, and they are all answerable from pragmas and the
counts the bundle already gathered -- no row contents, so the
answer stays safe to paste into a bug report.

Split from :mod:`railora.diagnostics` at the storage seam so the
bundle file stays readable whole; the report there composes this
summary in as one key.
"""

from __future__ import annotations

from railora import values
from railora.store import Store

# Text pragmas stated in the summary, as data; the page pragmas
# are read in page_summary. A pragma SQLite does not know answers
# no row, which is reported as None rather than guessed.
_TEXT_PRAGMAS = ("journal_mode", "encoding")


def _pragma(store: Store, name: str) -> object:
    row = store.fetchone(f"PRAGMA {name}")  # literal pragma names only, see callers
    if row is None:
        return None
    return row[0]


def _pragma_int(store: Store, name: str) -> int:
    value = _pragma(store, name)
    return value if isinstance(value, int) else 0


def page_summary(store: Store) -> values.Report:
    """File size and freelist share, from page pragmas.

    ``free_percent`` is the share of the file a VACUUM would
    reclaim; it is stated to one decimal and is 0.0 for an empty
    (zero-page) database rather than a division by zero.
    """
    page_size = _pragma_int(store, "page_size")
    page_count = _pragma_int(store, "page_count")
    freelist = _pragma_int(store, "freelist_count")
    return {
        "page_size": page_size,
        "page_count": page_count,
        "freelist_pages": freelist,
        "database_bytes": page_size * page_count,
        "free_bytes": page_size * freelist,
        "free_percent": round(100.0 * freelist / page_count, 1) if page_count else 0.0,
    }


def schema_objects(store: Store) -> dict[str, int]:
    """How many tables, indexes, views and triggers exist.

    Internal SQLite objects are excluded for the same reason the
    bundle excludes internal tables: they are storage, not the
    registers and indexes this build maintains.
    """
    return {
        str(row["type"]): int(row["objects"])
        for row in store.fetchall(
            "SELECT type, COUNT(*) AS objects FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' GROUP BY type ORDER BY type"
        )
    }


def index_summary(store: Store) -> values.Report:
    """The index estate: how many, of what kind, concentrated where.

    A slow register is often an unindexed lookup, and a bloated
    file is often indexes nobody remembers adding; both answers
    start from the estate's shape. Explicit indexes (declared in
    migrations, with SQL) are told apart from the autoindexes
    SQLite maintains for UNIQUE constraints, because only the
    former are a choice this build made. Names stay out -- the
    counts and the most-indexed tables are enough to judge.
    """
    rows = store.fetchall(
        "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%'"
    )
    per_table: dict[str, int] = {}
    for row in rows:
        per_table[str(row["tbl_name"])] = per_table.get(str(row["tbl_name"]), 0) + 1
    explicit = [str(row["sql"]) for row in rows if row["sql"] is not None]
    ranked = sorted(per_table.items(), key=lambda item: (-item[1], item[0]))[:5]
    return {
        "indexes": len(rows),
        "explicit_indexes": len(explicit),
        "autoindexes": len(rows) - len(explicit),
        "unique_indexes": sum(1 for sql in explicit if "UNIQUE" in sql.upper()),
        "partial_indexes": sum(1 for sql in explicit if " WHERE " in sql.upper()),
        "indexed_tables": len(per_table),
        "most_indexed": [{"table": table, "indexes": count} for table, count in ranked],
    }


def schema_shape(store: Store) -> values.Report:
    """How the schema itself is shaped, register by register.

    Table counts say how much data there is; this says what kind
    of registers hold it -- how many columns the build maintains,
    how many tables carry a natural ``code`` key, a public
    ``reference`` or a lifecycle ``status``, and which tables are
    widest. A bundle from a different build generation differs
    here first, before any row count does, which is exactly the
    comparison a support paste is usually making.
    """
    widths: dict[str, int] = {}
    keyed = {"code": 0, "reference": 0, "status": 0}
    for table in store.table_names():
        columns = [
            str(col["name"]) for col in store.fetchall(f'PRAGMA table_info("{table}")')
        ]
        widths[table] = len(columns)
        for marker in keyed:
            if marker in columns:
                keyed[marker] += 1
    widest = sorted(widths.items(), key=lambda item: (-item[1], item[0]))[:5]
    return {
        "tables": len(widths),
        "columns": sum(widths.values()),
        "tables_with_code": keyed["code"],
        "tables_with_reference": keyed["reference"],
        "tables_with_status": keyed["status"],
        "widest_tables": [
            {"table": table, "columns": count} for table, count in widest
        ],
    }


def foreign_key_estate(store: Store) -> values.Report:
    """How the registers are wired together, declaration by declaration.

    Schema shape counts columns; this counts the references
    between registers -- how many foreign keys the build
    declares, how many tables carry one, which registers are
    pointed at most, and how the delete rules fall. A restore
    that rebuilt tables without their references answers
    differently here while every row count still matches, and
    that difference is the first thing a support paste should
    show. Declarations only: whether the stored rows honour
    them is the coherence report's foreign-key family.
    """
    declarations = 0
    children: set[str] = set()
    parents: dict[str, int] = {}
    delete_rules: dict[str, int] = {}
    for table in store.table_names():
        for row in store.fetchall(f'PRAGMA foreign_key_list("{table}")'):
            declarations += 1
            children.add(table)
            parent = str(row["table"])
            parents[parent] = parents.get(parent, 0) + 1
            rule = str(row["on_delete"]).lower()
            delete_rules[rule] = delete_rules.get(rule, 0) + 1
    most_referenced = sorted(parents.items(), key=lambda item: (-item[1], item[0]))[:5]
    return {
        "declarations": declarations,
        "child_tables": len(children),
        "parent_tables": len(parents),
        "most_referenced": [
            {"table": table, "references": count} for table, count in most_referenced
        ],
        "on_delete": dict(sorted(delete_rules.items())),
    }


def largest_tables(counts: dict[str, int], *, limit: int = 10) -> list[values.Report]:
    """The tables carrying the most rows, with their share.

    Ties break by name so two bundles of the same database state
    the same order; ``share_percent`` is of all counted rows and
    is 0.0 when nothing is counted yet.
    """
    total = sum(counts.values())
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return [
        {
            "table": table,
            "rows": rows,
            "share_percent": round(100.0 * rows / total, 1) if total else 0.0,
        }
        for table, rows in ranked
    ]


def empty_tables(counts: dict[str, int]) -> list[str]:
    """Registers holding no rows yet, in name order.

    On a fresh install this is most of the schema, which is
    itself the answer to "did the import land?"; on a mature
    install a suddenly-empty register is the finding.
    """
    return sorted(table for table, rows in counts.items() if rows == 0)


def summary(store: Store, counts: dict[str, int]) -> values.Report:
    """The whole storage section of the diagnostics bundle."""
    pages = page_summary(store)
    empty = empty_tables(counts)
    return {
        **pages,
        **{name: _pragma(store, name) for name in (*_TEXT_PRAGMAS, "user_version")},
        "schema_objects": schema_objects(store),
        "indexes": index_summary(store),
        "schema_shape": schema_shape(store),
        "foreign_keys": foreign_key_estate(store),
        "largest_tables": largest_tables(counts),
        "empty_tables": empty,
        "empty_table_count": len(empty),
    }

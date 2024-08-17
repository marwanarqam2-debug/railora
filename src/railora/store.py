"""SQLite persistence: connection, append-only migrations, audit trail.

One database file is the whole deployment. Migrations are append-only and
contiguity-checked: a database that claims a version this build does not
know, or a gap in the migration list, is refused rather than guessed at.
Every multi-row write runs inside ``BEGIN IMMEDIATE`` so check-then-write
rules re-read under the write lock; nested calls join the outer transaction.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

from railora import values
from railora.errors import (
    IntegrityConflictError,
    StorageError,
    ValidationError,
    require_actor,
)
from railora.migrations import MIGRATIONS

_T = TypeVar("_T")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """A single SQLite database with migrations and an audit choke point."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._depth = 0
        self._table_columns: dict[str, frozenset[str]] = {}
        existed = self.path.exists()
        try:
            self._conn = sqlite3.connect(str(self.path), isolation_level=None)
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database {self.path}: {exc}") from exc
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        if not existed and str(self.path) != ":memory:":
            # The database holds operational and sales records; it is created
            # owner-only rather than relying on the process umask.
            try:
                self.path.chmod(0o600)
            except OSError as exc:
                raise StorageError(
                    f"cannot restrict database permissions: {exc}"
                ) from exc
        self._migrate()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def schema_version(self) -> int:
        row = self._conn.execute("PRAGMA user_version").fetchone()
        return int(row[0])

    def _migrate(self) -> None:
        versions = [version for version, _ in MIGRATIONS]
        if versions != list(range(1, len(versions) + 1)):
            raise StorageError("migration list is not contiguous from 1")
        current = self.schema_version
        if current > len(MIGRATIONS):
            raise StorageError(
                f"database schema version {current} is newer than this build "
                f"({len(MIGRATIONS)}); refusing to guess"
            )
        for version, statements in MIGRATIONS:
            if version <= current:
                continue
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in statements:
                    self._conn.execute(statement)
                self._conn.execute(f"PRAGMA user_version = {int(version)}")
            except sqlite3.Error as exc:
                self._conn.execute("ROLLBACK")
                raise StorageError(f"migration {version} failed: {exc}") from exc
            self._conn.execute("COMMIT")

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """One write transaction; nested calls join the outer one."""
        if self._depth > 0:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self._conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")
        finally:
            self._depth = 0

    def setting(self, key: str) -> str | None:
        row = self.fetchone("SELECT value FROM settings WHERE key = ?", (key,))
        return str(row["value"]) if row is not None else None

    @contextmanager
    def mutation(self, actor: str | None) -> Iterator[str]:
        """A write transaction with a validated actor: the one choke point
        every domain mutation goes through, so attribution and atomicity
        cannot be forgotten independently.

        With strict actors enabled, the actor must be registered and not a
        viewer. This is attribution hardening, not authentication: anyone
        with file access can still claim a name (see SECURITY.md).
        """
        who = require_actor(actor)
        with self.transaction():
            if self.setting("strict_actors") == "1":
                row = self.fetchone("SELECT role FROM actors WHERE name = ?", (who,))
                if row is None:
                    raise ValidationError(
                        f"actor {who!r} is not registered (strict actors is on)",
                        code="actor_not_registered",
                    )
                if row["role"] == "viewer":
                    raise ValidationError(
                        f"actor {who!r} is a viewer and cannot make changes",
                        code="actor_read_only",
                    )
            yield who

    @contextmanager
    def savepoint(self, name: str) -> Iterator[None]:
        """A savepoint inside the current transaction, for per-row imports."""
        if not name.isidentifier():
            raise ValidationError(f"invalid savepoint name {name!r}")
        self._conn.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self._conn.execute(f"ROLLBACK TO {name}")
            self._conn.execute(f"RELEASE {name}")
            raise
        else:
            self._conn.execute(f"RELEASE {name}")

    def require_table_columns(self, table: str, columns: Sequence[str]) -> None:
        """Runtime allowlist for identifiers assembled into SQL text.

        Values are always bound parameters, but table and column
        names cannot be. The allowlist is the live schema itself:
        the table must exist and every column must be a column of
        it, checked before any SQL text is built, so a caller
        passing a non-identifier -- or a real column of the wrong
        table -- is refused with a typed error instead of reaching
        the database. Results are cached per store; migrations run
        before any domain call, so the schema cannot change under
        the cache within one connection's life.
        """
        if not re.fullmatch(r"[a-z][a-z0-9_]*", table):
            raise ValidationError(
                f"SQL table {table!r} is not an allowed identifier",
                code="sql_identifier_not_allowed",
            )
        known = self._table_columns.get(table)
        if known is None:
            row = self.fetchone(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            )
            if row is None:
                raise ValidationError(
                    f"SQL table {table!r} is not in the schema allowlist",
                    code="sql_identifier_not_allowed",
                )
            # ``table`` is regex-checked and proven to exist above;
            # PRAGMA cannot bind its argument as a parameter.
            known = frozenset(
                str(info[1]) for info in self.fetchall(f"PRAGMA table_info({table})")
            )
            self._table_columns[table] = known
        for column in columns:
            if column not in known:
                raise ValidationError(
                    f"SQL column {column!r} is not a column of {table}",
                    code="sql_identifier_not_allowed",
                )

    def execute(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        try:
            return self._conn.execute(sql, params)
        except sqlite3.IntegrityError as exc:
            raise IntegrityConflictError(
                f"database integrity rule refused the change: {exc}"
            ) from exc
        except sqlite3.Error as exc:
            raise StorageError(f"database operation failed: {exc}") from exc

    def insert_id(self, sql: str, params: Sequence[object] = ()) -> int:
        """Insert one row and return its id, refusing a missing rowid."""
        cursor = self.execute(sql, params)
        if cursor.lastrowid is None:
            raise StorageError("insert did not produce a row id")
        return int(cursor.lastrowid)

    def insert_audited(
        self,
        who: str,
        sql: str,
        params: Sequence[object],
        audit: tuple[str, str, str | Callable[[int], str], str],
    ) -> int:
        """Insert a created-by/at row and its audit entry as one step.

        Register creations all end their parameter tuple with the actor
        and the clock, then audit the new row under the same actor;
        stating that tail once here keeps the attribution pair from
        drifting between registers. ``params`` therefore excludes the
        trailing created-by/at pair, which this appends. The audit
        entity id may be a callable of the new row id for registers
        addressed by id rather than by a minted reference.
        """
        row_id = self.insert_id(sql, (*params, who, utc_now_iso()))
        action, entity, entity_id, detail = audit
        self.audit(
            who,
            action,
            entity,
            entity_id(row_id) if callable(entity_id) else entity_id,
            detail,
        )
        return row_id

    def delete_count(self, sql: str, params: Sequence[object] = ()) -> int:
        """Delete rows and return how many went, for not-found checks."""
        return self.execute(sql, params).rowcount

    def fetchone(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self.execute(sql, params).fetchone()
        return row

    def fetchall(self, sql: str, params: Sequence[object] = ()) -> list[sqlite3.Row]:
        return self.execute(sql, params).fetchall()

    def query(
        self, sql: str, params: Sequence[object], factory: Callable[[sqlite3.Row], _T]
    ) -> list[_T]:
        """Fetch rows and map each through ``factory`` in one expression."""
        return [factory(row) for row in self.fetchall(sql, params)]

    def optional(
        self, sql: str, params: Sequence[object], factory: Callable[[sqlite3.Row], _T]
    ) -> _T | None:
        """Fetch at most one row and map it, or None when absent."""
        row = self.fetchone(sql, params)
        return factory(row) if row is not None else None

    def scalar_int(self, sql: str, params: Sequence[object], column: str) -> int:
        """One aggregate integer, treating a missing aggregate row as zero."""
        row = self.fetchone(sql, params)
        return int(row[column]) if row is not None and row[column] is not None else 0

    def audit(
        self, actor: str, action: str, entity: str, entity_id: str, detail: str = ""
    ) -> None:
        """Record a mutation. Must be called inside the mutation's transaction
        so the change and its audit row commit or roll back together."""
        if self._depth == 0:
            raise StorageError("audit rows must be written inside a transaction")
        self.execute(
            "INSERT INTO audit_log(actor, action, entity, entity_id, detail, at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (actor, action, entity, entity_id, detail, utc_now_iso()),
        )

    def audit_entries(
        self, entity: str | None = None, limit: int = 100
    ) -> list[values.Report]:
        if limit < 1 or limit > 10000:
            raise ValidationError("limit must be between 1 and 10000")
        # The ordering is a literal, never assembled: identifiers cannot be
        # bound parameters, so no caller input reaches the SQL text at all.
        if entity is None:
            rows = self.fetchall(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            )
        else:
            rows = self.fetchall(
                "SELECT * FROM audit_log WHERE entity = ? ORDER BY id DESC LIMIT ?",
                (entity, limit),
            )
        return [dict(row) for row in rows]

    def backup_to(self, destination: sqlite3.Connection) -> None:
        """Online-backup this database into an open destination connection."""
        self._conn.backup(destination)

    def table_names(self) -> list[str]:
        """Register table names from the live schema, in name order.

        Internal SQLite tables are excluded: they are storage, not
        registers. Schema-driven readers (diagnostics counts,
        data-quality checks) share this one statement of which
        tables exist instead of restating the sqlite_master query.
        """
        return [
            str(row["name"])
            for row in self.fetchall(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]

    def integrity_check(self) -> str:
        row = self.fetchone("PRAGMA integrity_check")
        return str(row[0]) if row else "unknown"

"""SQLite persistence: connection, append-only migrations, audit trail.

One database file is the whole deployment. Migrations are append-only and
contiguity-checked: a database that claims a version this build does not
know, or a gap in the migration list, is refused rather than guessed at.
Every multi-row write runs inside ``BEGIN IMMEDIATE`` so check-then-write
rules re-read under the write lock; nested calls join the outer transaction.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

from railora.errors import StorageError, ValidationError, require_actor

# Each migration is applied atomically, statement by statement, exactly once.
# Never edit a shipped migration; append the next one.
MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        1,
        (
            """
            CREATE TABLE stations (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                platforms INTEGER NOT NULL CHECK (platforms BETWEEN 1 AND 40),
                zone INTEGER NOT NULL CHECK (zone BETWEEN 1 AND 99),
                step_free INTEGER NOT NULL DEFAULT 0 CHECK (step_free IN (0, 1)),
                opened_on TEXT,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE sections (
                id INTEGER PRIMARY KEY,
                from_code TEXT NOT NULL REFERENCES stations(code),
                to_code TEXT NOT NULL REFERENCES stations(code),
                length_m INTEGER NOT NULL CHECK (length_m BETWEEN 100 AND 500000),
                tracks INTEGER NOT NULL CHECK (tracks BETWEEN 1 AND 4),
                max_speed_kmh INTEGER NOT NULL CHECK (max_speed_kmh BETWEEN 10 AND 350),
                electrified INTEGER NOT NULL DEFAULT 0 CHECK (electrified IN (0, 1)),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK (from_code <> to_code),
                UNIQUE (from_code, to_code)
            )
            """,
            """
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                entity TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                at TEXT NOT NULL
            )
            """,
            "CREATE INDEX audit_log_entity_idx ON audit_log(entity, entity_id)",
            "CREATE INDEX sections_from_idx ON sections(from_code)",
            "CREATE INDEX sections_to_idx ON sections(to_code)",
        ),
    ),
    (
        2,
        (
            """
            CREATE TABLE services (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL,
                service_date TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('passenger', 'freight', 'empty')),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'published', 'completed', 'cancelled')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (code, service_date)
            )
            """,
            """
            CREATE TABLE stops (
                id INTEGER PRIMARY KEY,
                service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL CHECK (seq >= 1),
                station_code TEXT NOT NULL REFERENCES stations(code),
                arrival_min INTEGER CHECK (arrival_min BETWEEN 0 AND 2879),
                departure_min INTEGER CHECK (departure_min BETWEEN 0 AND 2879),
                platform INTEGER NOT NULL CHECK (platform >= 1),
                UNIQUE (service_id, seq),
                CHECK (arrival_min IS NOT NULL OR departure_min IS NOT NULL)
            )
            """,
            "CREATE INDEX stops_service_idx ON stops(service_id, seq)",
            "CREATE INDEX stops_station_idx ON stops(station_code)",
            "CREATE INDEX services_date_idx ON services(service_date, status)",
        ),
    ),
    (
        3,
        (
            """
            CREATE TABLE stock_units (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL CHECK (kind IN ('locomotive', 'dmu', 'emu', 'coach', 'wagon')),
                power TEXT NOT NULL CHECK (power IN ('diesel', 'electric', 'none')),
                seats INTEGER NOT NULL DEFAULT 0 CHECK (seats BETWEEN 0 AND 1000),
                max_speed_kmh INTEGER NOT NULL CHECK (max_speed_kmh BETWEEN 10 AND 350),
                home_station TEXT NOT NULL REFERENCES stations(code),
                status TEXT NOT NULL DEFAULT 'available'
                    CHECK (status IN ('available', 'maintenance', 'failed', 'withdrawn')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE formations (
                service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                PRIMARY KEY (service_id, unit_id)
            )
            """,
            """
            CREATE TABLE crew_members (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('driver', 'conductor', 'shunter')),
                home_station TEXT NOT NULL REFERENCES stations(code),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE crew_qualifications (
                crew_id INTEGER NOT NULL REFERENCES crew_members(id) ON DELETE CASCADE,
                station_code TEXT NOT NULL REFERENCES stations(code),
                PRIMARY KEY (crew_id, station_code)
            )
            """,
            """
            CREATE TABLE roster (
                service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
                crew_id INTEGER NOT NULL REFERENCES crew_members(id),
                PRIMARY KEY (service_id, crew_id)
            )
            """,
            "CREATE INDEX formations_unit_idx ON formations(unit_id)",
            "CREATE INDEX roster_crew_idx ON roster(crew_id)",
        ),
    ),
    (
        4,
        (
            "ALTER TABLE stock_units ADD COLUMN capacity_kg INTEGER NOT NULL DEFAULT 0 "
            "CHECK (capacity_kg BETWEEN 0 AND 200000)",
            """
            CREATE TABLE fare_products (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                base_cents INTEGER NOT NULL CHECK (base_cents >= 0),
                per_zone_cents INTEGER NOT NULL CHECK (per_zone_cents >= 0),
                first_class_percent INTEGER NOT NULL DEFAULT 150
                    CHECK (first_class_percent BETWEEN 100 AND 400),
                refundable INTEGER NOT NULL DEFAULT 1 CHECK (refundable IN (0, 1)),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE tickets (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                travel_class TEXT NOT NULL CHECK (travel_class IN ('standard', 'first')),
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                status TEXT NOT NULL DEFAULT 'sold'
                    CHECK (status IN ('sold', 'refunded', 'used')),
                sold_by TEXT NOT NULL,
                sold_at TEXT NOT NULL,
                refund_cents INTEGER CHECK (refund_cents IS NULL OR refund_cents >= 0),
                refunded_by TEXT,
                refunded_at TEXT
            )
            """,
            """
            CREATE TABLE consignments (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                commodity TEXT NOT NULL,
                weight_kg INTEGER NOT NULL CHECK (weight_kg BETWEEN 1 AND 200000),
                rate_cents_per_kg INTEGER NOT NULL CHECK (rate_cents_per_kg >= 0),
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                status TEXT NOT NULL DEFAULT 'booked'
                    CHECK (status IN ('booked', 'loaded', 'in_transit', 'delivered', 'cancelled')),
                booked_by TEXT NOT NULL,
                booked_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX tickets_service_idx ON tickets(service_id, status)",
            "CREATE INDEX consignments_service_idx ON consignments(service_id, status)",
        ),
    ),
    (
        5,
        (
            """
            CREATE TABLE possessions (
                id INTEGER PRIMARY KEY,
                section_id INTEGER NOT NULL REFERENCES sections(id),
                possession_date TEXT NOT NULL,
                start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 2879),
                end_min INTEGER NOT NULL CHECK (end_min BETWEEN 0 AND 2879),
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'proposed'
                    CHECK (status IN ('proposed', 'approved', 'active', 'completed', 'cancelled')),
                created_by TEXT NOT NULL,
                approved_by TEXT,
                created_at TEXT NOT NULL,
                CHECK (end_min > start_min)
            )
            """,
            """
            CREATE TABLE incidents (
                id INTEGER PRIMARY KEY,
                service_id INTEGER NOT NULL REFERENCES services(id),
                category TEXT NOT NULL
                    CHECK (category IN ('signal', 'track', 'stock', 'crew', 'weather', 'other')),
                severity TEXT NOT NULL CHECK (severity IN ('minor', 'major', 'critical')),
                delay_min INTEGER NOT NULL DEFAULT 0 CHECK (delay_min BETWEEN 0 AND 10000),
                at_station TEXT REFERENCES stations(code),
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'investigating', 'resolved')),
                reported_by TEXT NOT NULL,
                reported_at TEXT NOT NULL,
                resolved_by TEXT,
                resolved_at TEXT
            )
            """,
            "CREATE INDEX possessions_section_idx ON possessions(section_id, possession_date)",
            "CREATE INDEX incidents_service_idx ON incidents(service_id, status)",
        ),
    ),
    (
        6,
        (
            """
            CREATE TABLE actors (
                name TEXT PRIMARY KEY,
                role TEXT NOT NULL CHECK (role IN ('admin', 'operator', 'viewer')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """,
        ),
    ),
)

_T = TypeVar('_T')

_ORDERABLE = frozenset({"code", "name", "id", "at", "service_date", "starts_min"})


def order_by(column: str, *, descending: bool = False) -> str:
    """Return a safe ORDER BY fragment from a closed allowlist.

    Identifiers cannot be bound parameters, so the only way one reaches SQL
    text is through this helper, and anything outside the allowlist is a
    typed error rather than string interpolation.
    """
    if column not in _ORDERABLE:
        raise ValidationError(f"cannot order by {column!r}")
    return f"ORDER BY {column} {'DESC' if descending else 'ASC'}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """A single SQLite database with migrations and an audit choke point."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._depth = 0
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
                os.chmod(self.path, 0o600)
            except OSError as exc:
                raise StorageError(f"cannot restrict database permissions: {exc}") from exc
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

    def execute(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        try:
            return self._conn.execute(sql, params)
        except sqlite3.IntegrityError:
            raise
        except sqlite3.Error as exc:
            raise StorageError(f"database operation failed: {exc}") from exc

    def fetchone(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Row | None:
        return self.execute(sql, params).fetchone()

    def fetchall(self, sql: str, params: Sequence[object] = ()) -> list[sqlite3.Row]:
        return self.execute(sql, params).fetchall()

    def query(
        self, sql: str, params: Sequence[object], factory: Callable[[sqlite3.Row], _T]
    ) -> list[_T]:
        """Fetch rows and map each through ``factory`` in one expression."""
        return [factory(row) for row in self.fetchall(sql, params)]

    def audit(self, actor: str, action: str, entity: str, entity_id: str, detail: str = "") -> None:
        """Record a mutation. Must be called inside the mutation's transaction
        so the change and its audit row commit or roll back together."""
        if self._depth == 0:
            raise StorageError("audit rows must be written inside a transaction")
        self.execute(
            "INSERT INTO audit_log(actor, action, entity, entity_id, detail, at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (actor, action, entity, entity_id, detail, utc_now_iso()),
        )

    def audit_entries(self, entity: str | None = None, limit: int = 100) -> list[dict[str, object]]:
        if limit < 1 or limit > 10000:
            raise ValidationError("limit must be between 1 and 10000")
        ordering = order_by("id", descending=True)
        if entity is None:
            rows = self.fetchall(f"SELECT * FROM audit_log {ordering} LIMIT ?", (limit,))
        else:
            rows = self.fetchall(
                f"SELECT * FROM audit_log WHERE entity = ? {ordering} LIMIT ?",
                (entity, limit),
            )
        return [dict(row) for row in rows]

    def backup_to(self, destination: sqlite3.Connection) -> None:
        """Online-backup this database into an open destination connection."""
        self._conn.backup(destination)

    def integrity_check(self) -> str:
        row = self.fetchone("PRAGMA integrity_check")
        return str(row[0]) if row else "unknown"

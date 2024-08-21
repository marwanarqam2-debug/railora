"""Shared SQL column fragments for schema migrations.

Most registers share the same identity and audit columns: an
integer id with a unique reference, and created-by/at stamps.
Stating those columns once here keeps each migration table to
the columns that make it distinct, and a fragment change is
reviewed in one place. Fragments are interpolated into the
CREATE TABLE strings, so the applied SQL is unchanged.
"""

from __future__ import annotations

REFERENCE_ID = "id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,"
ID_PK = "id INTEGER PRIMARY KEY,"
REFERENCE = "reference TEXT NOT NULL UNIQUE,"
CREATED_BY_AT = "created_by TEXT NOT NULL, created_at TEXT NOT NULL,"
CREATED_END = "created_by TEXT NOT NULL, created_at TEXT NOT NULL"
CREATED_AT = "created_at TEXT NOT NULL,"
STATION_FK = "station_code TEXT NOT NULL REFERENCES stations(code),"
STATION_FK_NULL = "station_code TEXT REFERENCES stations(code),"
SERVICE_FK = "service_id INTEGER NOT NULL REFERENCES services(id),"
SECTION_FK = "section_id INTEGER NOT NULL REFERENCES sections(id),"
CREW_FK = "crew_id INTEGER NOT NULL REFERENCES crew_members(id),"
INCIDENT_FK_NULL = "incident_id INTEGER REFERENCES incidents(id),"
SPAD_FK_NULL = "spad_id INTEGER REFERENCES spad_events(id),"
SERVICE_FK_NULL = "service_id INTEGER REFERENCES services(id),"


def checked(column: str, values: str, default: str | None = None) -> str:
    """One closed-vocabulary TEXT column, as migrations state it.

    Kind/status/category columns all read ``column TEXT NOT NULL
    [DEFAULT ...] CHECK (column IN (...)),``; stating the shape
    once keeps each table to its vocabulary. The interpolated SQL
    is the same column definition the migration always applied.
    """
    stated = f" DEFAULT '{default}'" if default else ""
    return f"{column} TEXT NOT NULL{stated} CHECK ({column} IN ({values})),"


NOTE = "note TEXT NOT NULL DEFAULT '',"
DESCRIPTION = "description TEXT NOT NULL,"
CLOSED = "closed_by TEXT, closed_at TEXT,"

SERVICE_DAY = "service_code TEXT NOT NULL, service_date TEXT NOT NULL,"
REASON = "reason TEXT NOT NULL,"
TITLE = "title TEXT NOT NULL,"
CODE_PK = "code TEXT PRIMARY KEY,"
WINDOW_START = "starts_min INTEGER NOT NULL CHECK (starts_min BETWEEN 0 AND 1439),"
WINDOW_END = "ends_min INTEGER NOT NULL CHECK (ends_min BETWEEN 1 AND 1440),"
RECORDED_BY_AT = "recorded_by TEXT NOT NULL, created_at TEXT NOT NULL,"
REPORTED_BY_AT = "reported_by TEXT NOT NULL, created_at TEXT NOT NULL,"
FINDINGS = "findings TEXT NOT NULL DEFAULT '',"
INSPECTED_BY = "inspected_on TEXT NOT NULL, inspector TEXT NOT NULL,"
DUE_ON = "due_on TEXT NOT NULL,"
AMOUNT_NONNEG = "amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),"
AMOUNT_POSITIVE = "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),"
PRICE_NONNEG = "price_cents INTEGER NOT NULL CHECK (price_cents >= 0),"
TRAVEL_CLASS = checked("travel_class", "'standard', 'first'")
SEVERITY = checked("severity", "'minor', 'major', 'critical'")

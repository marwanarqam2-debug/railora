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

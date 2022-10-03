"""Schema migrations from version 29 onward (append-only; see migrations.py)."""

from __future__ import annotations

LATEST_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        29,
        (
            """
            CREATE TABLE crew_certifications (
                id INTEGER PRIMARY KEY, crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN (
                    'medical', 'traction', 'route', 'safety', 'first_aid')),
                issued_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                issuer TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'live'
                    CHECK (status IN ('live', 'revoked')),
                revoked_by TEXT, revoke_reason TEXT, created_at TEXT NOT NULL,
                CHECK (expires_on > issued_on)
            )
            """,
            "CREATE INDEX crew_certifications_member_idx "
            "ON crew_certifications(crew_id, kind, status)",
            "CREATE INDEX crew_certifications_expiry_idx "
            "ON crew_certifications(status, expires_on)",
        ),
    ),
)

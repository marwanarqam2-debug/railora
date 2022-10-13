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
    (
        30,
        (
            """
            CREATE TABLE loyalty_members (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL, email TEXT NOT NULL,
                joined_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'suspended')),
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE loyalty_lots (
                id INTEGER PRIMARY KEY, member_id INTEGER NOT NULL
                    REFERENCES loyalty_members(id) ON DELETE CASCADE,
                ticket_reference TEXT NOT NULL UNIQUE,
                points INTEGER NOT NULL CHECK (points > 0),
                remaining INTEGER NOT NULL CHECK (remaining >= 0),
                earned_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                CHECK (remaining <= points), CHECK (expires_on > earned_on)
            )
            """,
            """
            CREATE TABLE loyalty_vouchers (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                member_id INTEGER NOT NULL
                    REFERENCES loyalty_members(id) ON DELETE CASCADE,
                value_cents INTEGER NOT NULL CHECK (value_cents > 0),
                issued_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'live'
                    CHECK (status IN ('live', 'applied')),
                applied_ticket TEXT, applied_on TEXT, created_at TEXT NOT NULL,
                CHECK (expires_on > issued_on)
            )
            """,
            "CREATE INDEX loyalty_lots_member_idx ON loyalty_lots(member_id, expires_on)",
            "CREATE INDEX loyalty_vouchers_member_idx ON loyalty_vouchers(member_id, status)",
        ),
    ),
)

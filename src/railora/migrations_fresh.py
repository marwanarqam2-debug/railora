"""Schema migrations from version 49 onward (append-only; see migrations.py)."""

from __future__ import annotations

FRESH_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        49,
        (
            # Sand stock: treatment material held at stations, with
            # an append-only movement ledger. Deliveries add, issues
            # (optionally against a completed treatment run) draw,
            # adjustments correct a counted balance and need a note.
            """
            CREATE TABLE sand_stores (
                station_code TEXT PRIMARY KEY REFERENCES stations(code),
                capacity_kg INTEGER NOT NULL CHECK (capacity_kg BETWEEN 100 AND 1000000),
                reorder_kg INTEGER NOT NULL CHECK (reorder_kg >= 0),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (reorder_kg < capacity_kg)
            )
            """,
            """
            CREATE TABLE sand_movements (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                station_code TEXT NOT NULL REFERENCES sand_stores(station_code),
                kind TEXT NOT NULL CHECK (kind IN ('delivery', 'issue', 'adjustment')),
                quantity_kg INTEGER NOT NULL CHECK (quantity_kg != 0),
                run_reference TEXT REFERENCES treatment_runs(reference),
                moved_on TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (kind != 'delivery' OR quantity_kg > 0),
                CHECK (kind != 'issue' OR quantity_kg < 0),
                CHECK (run_reference IS NULL OR kind = 'issue')
            )
            """,
            "CREATE INDEX sand_movements_station_idx "
            "ON sand_movements(station_code, moved_on, kind)",
        ),
    ),
    (
        50,
        (
            # Passenger weather notices: published advice tied to a
            # reading, restriction or seasonal activation, with a
            # validity window and a withdrawal that needs a reason.
            """
            CREATE TABLE weather_notices (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                headline TEXT NOT NULL,
                body TEXT NOT NULL,
                channel TEXT NOT NULL CHECK (channel IN (
                    'station', 'onboard', 'website', 'app', 'all')),
                station_code TEXT REFERENCES stations(code),
                reading_reference TEXT REFERENCES weather_readings(reference),
                restriction_reference TEXT REFERENCES weather_restrictions(reference),
                valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft' CHECK (
                    status IN ('draft', 'published', 'withdrawn', 'expired')),
                published_by TEXT, published_on TEXT,
                withdrawn_by TEXT, withdraw_reason TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (valid_to >= valid_from),
                CHECK ((status != 'draft') = (published_by IS NOT NULL)),
                CHECK ((status = 'withdrawn') = (withdrawn_by IS NOT NULL))
            )
            """,
            "CREATE INDEX weather_notices_status_idx "
            "ON weather_notices(status, valid_from, valid_to)",
            "CREATE INDEX weather_notices_station_idx ON weather_notices(station_code, status)",
        ),
    ),
    (
        51,
        (
            # Weather drills: tabletop and live exercises rehearsing
            # the seasonal playbooks, with findings tracked to close.
            """
            CREATE TABLE weather_drills (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                scenario TEXT NOT NULL CHECK (scenario IN (
                    'leaf_fall', 'winter', 'heat', 'flood', 'fog', 'wind')),
                kind TEXT NOT NULL CHECK (kind IN ('tabletop', 'live')),
                scheduled_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled' CHECK (
                    status IN ('scheduled', 'completed', 'cancelled')),
                lead TEXT NOT NULL,
                participants INTEGER NOT NULL DEFAULT 0 CHECK (participants >= 0),
                findings TEXT NOT NULL DEFAULT '',
                completed_on TEXT, completed_by TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((status = 'completed') = (completed_on IS NOT NULL))
            )
            """,
            "CREATE INDEX weather_drills_status_idx ON weather_drills(status, scheduled_on)",
        ),
    ),
    (
        52,
        (
            # Weather equipment checks: each powered unit's sanders,
            # wipers, demisters, heating, cooling and de-icing kit,
            # with a result, a defect where it fell short, and an
            # expiry after which the check stops speaking.
            """
            CREATE TABLE weather_equipment_checks (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                unit_code TEXT NOT NULL REFERENCES stock_units(code),
                kind TEXT NOT NULL CHECK (kind IN (
                    'sander', 'wiper', 'demister', 'heating', 'cooling', 'de_icer')),
                result TEXT NOT NULL CHECK (result IN ('pass', 'conditional', 'fail')),
                checked_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                defect TEXT NOT NULL DEFAULT '',
                checked_by TEXT NOT NULL,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (expires_on > checked_on),
                CHECK ((result = 'pass') = (defect = ''))
            )
            """,
            "CREATE INDEX weather_equipment_unit_idx "
            "ON weather_equipment_checks(unit_code, kind, checked_on)",
        ),
    ),
)

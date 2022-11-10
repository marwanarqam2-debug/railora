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
    (
        31,
        (
            """
            CREATE TABLE catering_items (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                category TEXT NOT NULL CHECK (category IN (
                    'drink', 'food', 'snack', 'meal')),
                price_cents INTEGER NOT NULL CHECK (price_cents > 0),
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE catering_orders (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                ticket_reference TEXT NOT NULL,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'placed' CHECK (status IN (
                    'placed', 'prepared', 'delivered', 'cancelled')),
                placed_on TEXT NOT NULL, placed_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE catering_lines (
                id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL
                    REFERENCES catering_orders(id) ON DELETE CASCADE,
                item_code TEXT NOT NULL REFERENCES catering_items(code),
                qty INTEGER NOT NULL CHECK (qty BETWEEN 1 AND 10),
                unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
                UNIQUE (order_id, item_code)
            )
            """,
            "CREATE INDEX catering_orders_service_idx "
            "ON catering_orders(service_code, service_date, status)",
        ),
    ),
    (
        32,
        (
            """
            CREATE TABLE lost_property (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL CHECK (category IN (
                    'bag', 'clothing', 'electronics', 'documents',
                    'keys', 'umbrella', 'jewellery', 'other')),
                description TEXT NOT NULL,
                found_at_station TEXT NOT NULL REFERENCES stations(code),
                found_on TEXT NOT NULL, service_code TEXT,
                estimated_value_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (estimated_value_cents >= 0),
                status TEXT NOT NULL DEFAULT 'stored' CHECK (status IN (
                    'stored', 'claim_pending', 'returned', 'disposed')),
                registered_by TEXT NOT NULL, claimed_by TEXT, claim_proof TEXT,
                returned_on TEXT, identification TEXT,
                disposed_on TEXT, disposal_method TEXT,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX lost_property_status_idx ON lost_property(status, found_on)",
            "CREATE INDEX lost_property_station_idx ON lost_property(found_at_station, category)",
        ),
    ),
    (
        33,
        (
            """
            CREATE TABLE assistance_bookings (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                ticket_reference TEXT NOT NULL,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN (
                    'ramp', 'wheelchair_space', 'guidance', 'luggage', 'boarding')),
                from_station TEXT NOT NULL REFERENCES stations(code),
                to_station TEXT NOT NULL REFERENCES stations(code),
                passenger_name TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'requested' CHECK (status IN (
                    'requested', 'confirmed', 'completed', 'cancelled', 'no_show')),
                requested_on TEXT NOT NULL, assigned_staff TEXT,
                completed_by TEXT, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX assistance_day_idx ON assistance_bookings(service_date, status)",
            "CREATE INDEX assistance_ticket_idx ON assistance_bookings(ticket_reference, kind)",
        ),
    ),
    (
        34,
        (
            """
            CREATE TABLE bike_capacity (
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                spaces INTEGER NOT NULL CHECK (spaces BETWEEN 0 AND 100),
                PRIMARY KEY (service_code, service_date)
            )
            """,
            """
            CREATE TABLE bike_reservations (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                ticket_reference TEXT NOT NULL,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                origin_code TEXT NOT NULL, destination_code TEXT NOT NULL,
                fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
                status TEXT NOT NULL DEFAULT 'reserved' CHECK (status IN (
                    'reserved', 'checked_in', 'cancelled', 'no_show')),
                booked_on TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX bike_reservations_service_idx "
            "ON bike_reservations(service_code, service_date, status)",
        ),
    ),
)

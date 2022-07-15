"""Append-only schema migrations.

Each migration is applied atomically, statement by statement, exactly once,
in version order. Never edit a shipped migration; append the next one.
Splitting this declaration out of the store keeps the store focused on
connection, transaction and audit behaviour.
"""

from __future__ import annotations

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
    (
        7,
        (
            "ALTER TABLE tickets ADD COLUMN checked_in_by TEXT",
            "ALTER TABLE tickets ADD COLUMN checked_in_at TEXT",
            """
            CREATE TABLE season_passes (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                travel_class TEXT NOT NULL CHECK (travel_class IN ('standard', 'first')),
                valid_from TEXT NOT NULL,
                valid_to TEXT NOT NULL,
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'refunded')),
                sold_by TEXT NOT NULL,
                sold_at TEXT NOT NULL,
                refund_cents INTEGER CHECK (refund_cents IS NULL OR refund_cents >= 0),
                refunded_by TEXT,
                refunded_at TEXT,
                CHECK (valid_to >= valid_from),
                CHECK (origin_code <> destination_code)
            )
            """,
            "CREATE INDEX season_passes_validity_idx "
            "ON season_passes(status, valid_from, valid_to)",
        ),
    ),
    (
        8,
        (
            """
            CREATE TABLE consignment_events (
                id INTEGER PRIMARY KEY,
                consignment_id INTEGER NOT NULL
                    REFERENCES consignments(id) ON DELETE CASCADE,
                status TEXT NOT NULL
                    CHECK (status IN ('booked', 'loaded', 'in_transit', 'delivered',
                                      'cancelled', 'amended')),
                actor TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX consignment_events_idx ON consignment_events(consignment_id, id)",
            "INSERT INTO consignment_events"
            "(consignment_id, status, actor, note, created_at) "
            "SELECT id, 'booked', booked_by, 'backfilled at migration 8', booked_at "
            "FROM consignments",
            "INSERT INTO consignment_events"
            "(consignment_id, status, actor, note, created_at) "
            "SELECT id, status, booked_by, "
            "'current status backfilled at migration 8', booked_at "
            "FROM consignments WHERE status <> 'booked'",
        ),
    ),
    (
        9,
        (
            """
            CREATE TABLE incident_actions (
                id INTEGER PRIMARY KEY,
                incident_id INTEGER NOT NULL
                    REFERENCES incidents(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                owner TEXT NOT NULL,
                due_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'done', 'cancelled')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                closed_by TEXT,
                closed_at TEXT
            )
            """,
            "CREATE INDEX incident_actions_idx ON incident_actions(incident_id, status, due_date)",
        ),
    ),
    (
        10,
        (
            """
            CREATE TABLE maintenance_records (
                id INTEGER PRIMARY KEY,
                unit_id INTEGER NOT NULL
                    REFERENCES stock_units(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('scheduled', 'unscheduled')),
                description TEXT NOT NULL,
                due_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK (status IN ('scheduled', 'in_progress',
                                      'completed', 'cancelled')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                started_on TEXT,
                completed_on TEXT,
                closed_by TEXT,
                closed_at TEXT
            )
            """,
            "CREATE INDEX maintenance_records_idx "
            "ON maintenance_records(unit_id, status, due_date)",
        ),
    ),
    (
        11,
        (
            """
            CREATE TABLE crew_unavailability (
                id INTEGER PRIMARY KEY,
                crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                kind TEXT NOT NULL
                    CHECK (kind IN ('leave', 'sick', 'training', 'other')),
                from_date TEXT NOT NULL,
                to_date TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'cancelled')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                cancelled_by TEXT,
                cancelled_at TEXT,
                CHECK (to_date >= from_date)
            )
            """,
            "CREATE INDEX crew_unavailability_idx "
            "ON crew_unavailability(crew_id, status, from_date, to_date)",
        ),
    ),
    (
        12,
        (
            "ALTER TABLE tickets ADD COLUMN class_change_cents INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE tickets ADD COLUMN class_changed_by TEXT",
            "ALTER TABLE tickets ADD COLUMN class_changed_at TEXT",
        ),
    ),
    (
        13,
        (
            """
            CREATE TABLE unit_defects (
                id INTEGER PRIMARY KEY,
                unit_id INTEGER NOT NULL
                    REFERENCES stock_units(id) ON DELETE CASCADE,
                severity TEXT NOT NULL
                    CHECK (severity IN ('minor', 'major', 'critical')),
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'resolved')),
                reported_by TEXT NOT NULL,
                reported_at TEXT NOT NULL,
                resolved_by TEXT,
                resolved_at TEXT,
                resolution TEXT
            )
            """,
            "CREATE INDEX unit_defects_idx ON unit_defects(unit_id, status, severity)",
        ),
    ),
    (
        14,
        (
            "ALTER TABLE maintenance_records ADD COLUMN estimated_cents"
            " INTEGER NOT NULL DEFAULT 0 CHECK (estimated_cents >= 0)",
            "ALTER TABLE maintenance_records ADD COLUMN actual_cents"
            " INTEGER CHECK (actual_cents IS NULL OR actual_cents >= 0)",
            "ALTER TABLE maintenance_records ADD COLUMN parts_cents"
            " INTEGER NOT NULL DEFAULT 0 CHECK (parts_cents >= 0)",
        ),
    ),
    (
        15,
        (
            """
            CREATE TABLE compensation_claims (
                id INTEGER PRIMARY KEY,
                incident_id INTEGER NOT NULL
                    REFERENCES incidents(id) ON DELETE CASCADE,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id),
                delay_min INTEGER NOT NULL CHECK (delay_min >= 30),
                percent INTEGER NOT NULL CHECK (percent IN (25, 50, 100)),
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                status TEXT NOT NULL DEFAULT 'filed'
                    CHECK (status IN ('filed', 'approved', 'rejected', 'paid')),
                filed_by TEXT NOT NULL,
                filed_at TEXT NOT NULL,
                decided_by TEXT,
                decided_at TEXT,
                decision_note TEXT NOT NULL DEFAULT '',
                paid_by TEXT,
                paid_at TEXT
            )
            """,
            "CREATE INDEX compensation_claims_idx ON compensation_claims(incident_id, status)",
            "CREATE UNIQUE INDEX compensation_live_ticket_idx "
            "ON compensation_claims(ticket_id) WHERE status <> 'rejected'",
        ),
    ),
    (
        16,
        (
            """
            CREATE TABLE pass_freezes (
                id INTEGER PRIMARY KEY,
                pass_id INTEGER NOT NULL
                    REFERENCES season_passes(id) ON DELETE CASCADE,
                from_date TEXT NOT NULL,
                to_date TEXT NOT NULL,
                days INTEGER NOT NULL CHECK (days BETWEEN 1 AND 90),
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK (to_date >= from_date)
            )
            """,
            "CREATE INDEX pass_freezes_idx ON pass_freezes(pass_id, from_date, to_date)",
            "ALTER TABLE season_passes ADD COLUMN extension_cents"
            " INTEGER NOT NULL DEFAULT 0 CHECK (extension_cents >= 0)",
            "ALTER TABLE season_passes ADD COLUMN extended_days"
            " INTEGER NOT NULL DEFAULT 0 CHECK (extended_days >= 0)",
        ),
    ),
    (
        17,
        (
            "ALTER TABLE consignments ADD COLUMN delivered_on TEXT",
            "ALTER TABLE consignments ADD COLUMN delivered_to TEXT",
            "ALTER TABLE consignments ADD COLUMN delivery_proof TEXT",
            "ALTER TABLE consignments ADD COLUMN demurrage_cents"
            " INTEGER NOT NULL DEFAULT 0 CHECK (demurrage_cents >= 0)",
        ),
    ),
)

"""Append-only schema migrations.

Each migration is applied atomically, statement by statement, exactly once,
in version order. Never edit a shipped migration; append the next one.
Splitting this declaration out of the store keeps the store focused on
connection, transaction and audit behaviour. Later migrations live in
sibling modules by version range -- late (10-24), middle (25-28),
latest (29-37), recent (38-41), current (42-44), newest (45-48)
fresh (49-53), station (54, station operations), structures
(55, tunnels/bridges/structures), power (56, electrification
and traction power), diagrams (57, train planning and unit
diagramming) and passenger (58, passenger information and
real-time running), performance (59, performance and
punctuality management), welfare (60, crew fatigue,
welfare and competence), wagon (61, wagon fleet and
freight terminal operations) and capital (62, asset renewal
and capital planning), revenue (63, revenue management
and fare products) and capacity (64, network capacity and
timetable planning) -- so no file grows
into a god file; the combined tuple is still applied in version order.
"""

from __future__ import annotations

from railora import migrations_sql as ms
from railora.migrations_capacity import CAPACITY_MIGRATIONS
from railora.migrations_capital import CAPITAL_MIGRATIONS
from railora.migrations_current import CURRENT_MIGRATIONS
from railora.migrations_diagrams import DIAGRAM_MIGRATIONS
from railora.migrations_fresh import FRESH_MIGRATIONS
from railora.migrations_late import LATE_MIGRATIONS
from railora.migrations_latest import LATEST_MIGRATIONS
from railora.migrations_middle import MIDDLE_MIGRATIONS
from railora.migrations_newest import NEWEST_MIGRATIONS
from railora.migrations_passenger import PASSENGER_MIGRATIONS
from railora.migrations_performance import PERFORMANCE_MIGRATIONS
from railora.migrations_power import POWER_MIGRATIONS
from railora.migrations_recent import RECENT_MIGRATIONS
from railora.migrations_revenue import REVENUE_MIGRATIONS
from railora.migrations_station import STATION_MIGRATIONS
from railora.migrations_structures import STRUCTURE_MIGRATIONS
from railora.migrations_wagon import WAGON_MIGRATIONS
from railora.migrations_welfare import WELFARE_MIGRATIONS

# Each migration is applied atomically, statement by statement, exactly once.
# Never edit a shipped migration; append the next one.
MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        1,
        (
            f"""
            CREATE TABLE stations (
                {ms.CODE_PK}
                name TEXT NOT NULL,
                platforms INTEGER NOT NULL CHECK (platforms BETWEEN 1 AND 40),
                zone INTEGER NOT NULL CHECK (zone BETWEEN 1 AND 99),
                step_free INTEGER NOT NULL DEFAULT 0 CHECK (step_free IN (0, 1)),
                opened_on TEXT,
                {ms.CREATED_END}
            )
            """,
            f"""
            CREATE TABLE sections (
                {ms.ID_PK}
                from_code TEXT NOT NULL REFERENCES stations(code),
                to_code TEXT NOT NULL REFERENCES stations(code),
                length_m INTEGER NOT NULL CHECK (length_m BETWEEN 100 AND 500000),
                tracks INTEGER NOT NULL CHECK (tracks BETWEEN 1 AND 4),
                max_speed_kmh INTEGER NOT NULL CHECK (max_speed_kmh BETWEEN 10 AND 350),
                electrified INTEGER NOT NULL DEFAULT 0 CHECK (electrified IN (0, 1)),
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                CHECK (from_code <> to_code),
                UNIQUE (from_code, to_code)
            )
            """,
            f"""
            CREATE TABLE audit_log (
                {ms.ID_PK}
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
            f"""
            CREATE TABLE services (
                {ms.ID_PK}
                code TEXT NOT NULL,
                service_date TEXT NOT NULL,
                {ms.checked("kind", "'passenger', 'freight', 'empty'")}
                {ms.checked("status", "'draft', 'published', 'completed', 'cancelled'", "draft")}
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                UNIQUE (code, service_date)
            )
            """,
            f"""
            CREATE TABLE stops (
                {ms.ID_PK}
                service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL CHECK (seq >= 1),
                {ms.STATION_FK}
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
            f"""
            CREATE TABLE stock_units (
                {ms.ID_PK}
                code TEXT NOT NULL UNIQUE,
                {ms.checked("kind", "'locomotive', 'dmu', 'emu', 'coach', 'wagon'")}
                {ms.checked("power", "'diesel', 'electric', 'none'")}
                seats INTEGER NOT NULL DEFAULT 0 CHECK (seats BETWEEN 0 AND 1000),
                max_speed_kmh INTEGER NOT NULL CHECK (max_speed_kmh BETWEEN 10 AND 350),
                home_station TEXT NOT NULL REFERENCES stations(code),
                {
                ms.checked(
                    "status",
                    "'available', 'maintenance', 'failed', 'withdrawn'",
                    "available",
                )
            }
                {ms.CREATED_END}
            )
            """,
            """
            CREATE TABLE formations (
                service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                PRIMARY KEY (service_id, unit_id)
            )
            """,
            f"""
            CREATE TABLE crew_members (
                {ms.ID_PK}
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                {ms.checked("role", "'driver', 'conductor', 'shunter'")}
                home_station TEXT NOT NULL REFERENCES stations(code),
                {ms.CREATED_END}
            )
            """,
            f"""
            CREATE TABLE crew_qualifications (
                crew_id INTEGER NOT NULL REFERENCES crew_members(id) ON DELETE CASCADE,
                {ms.STATION_FK}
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
            (
                "ALTER TABLE stock_units ADD COLUMN capacity_kg INTEGER NOT NULL DEFAULT 0 "
                "CHECK (capacity_kg BETWEEN 0 AND 200000)"
            ),
            f"""
            CREATE TABLE fare_products (
                {ms.ID_PK}
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                base_cents INTEGER NOT NULL CHECK (base_cents >= 0),
                per_zone_cents INTEGER NOT NULL CHECK (per_zone_cents >= 0),
                first_class_percent INTEGER NOT NULL DEFAULT 150
                    CHECK (first_class_percent BETWEEN 100 AND 400),
                refundable INTEGER NOT NULL DEFAULT 1 CHECK (refundable IN (0, 1)),
                {ms.CREATED_END}
            )
            """,
            f"""
            CREATE TABLE tickets (
                {ms.ID_PK}
                {ms.REFERENCE}
                {ms.SERVICE_FK}
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                {ms.TRAVEL_CLASS}
                {ms.PRICE_NONNEG}
                {ms.checked("status", "'sold', 'refunded', 'used'", "sold")}
                sold_by TEXT NOT NULL,
                sold_at TEXT NOT NULL,
                refund_cents INTEGER CHECK (refund_cents IS NULL OR refund_cents >= 0),
                refunded_by TEXT,
                refunded_at TEXT
            )
            """,
            f"""
            CREATE TABLE consignments (
                {ms.ID_PK}
                {ms.REFERENCE}
                {ms.SERVICE_FK}
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                commodity TEXT NOT NULL,
                weight_kg INTEGER NOT NULL CHECK (weight_kg BETWEEN 1 AND 200000),
                rate_cents_per_kg INTEGER NOT NULL CHECK (rate_cents_per_kg >= 0),
                {ms.PRICE_NONNEG}
                {
                ms.checked(
                    "status",
                    "'booked', 'loaded', 'in_transit', 'delivered', 'cancelled'",
                    "booked",
                )
            }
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
            f"""
            CREATE TABLE possessions (
                {ms.ID_PK}
                {ms.SECTION_FK}
                possession_date TEXT NOT NULL,
                start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 2879),
                end_min INTEGER NOT NULL CHECK (end_min BETWEEN 0 AND 2879),
                {ms.REASON}
                {
                ms.checked(
                    "status",
                    "'proposed', 'approved', 'active', 'completed', 'cancelled'",
                    "proposed",
                )
            }
                created_by TEXT NOT NULL,
                approved_by TEXT,
                {ms.CREATED_AT}
                CHECK (end_min > start_min)
            )
            """,
            f"""
            CREATE TABLE incidents (
                {ms.ID_PK}
                {ms.SERVICE_FK}
                {ms.checked("category", "'signal', 'track', 'stock', 'crew', 'weather', 'other'")}
                {ms.SEVERITY}
                delay_min INTEGER NOT NULL DEFAULT 0 CHECK (delay_min BETWEEN 0 AND 10000),
                at_station TEXT REFERENCES stations(code),
                {ms.DESCRIPTION}
                {ms.checked("status", "'open', 'investigating', 'resolved'", "open")}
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
            f"""
            CREATE TABLE actors (
                name TEXT PRIMARY KEY,
                {ms.checked("role", "'admin', 'operator', 'viewer'")}
                {ms.CREATED_END}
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
            f"""
            CREATE TABLE season_passes (
                {ms.ID_PK}
                {ms.REFERENCE}
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                {ms.TRAVEL_CLASS}
                valid_from TEXT NOT NULL,
                valid_to TEXT NOT NULL,
                {ms.PRICE_NONNEG}
                {ms.checked("status", "'active', 'refunded'", "active")}
                sold_by TEXT NOT NULL,
                sold_at TEXT NOT NULL,
                refund_cents INTEGER CHECK (refund_cents IS NULL OR refund_cents >= 0),
                refunded_by TEXT,
                refunded_at TEXT,
                CHECK (valid_to >= valid_from),
                CHECK (origin_code <> destination_code)
            )
            """,
            (
                "CREATE INDEX season_passes_validity_idx "
                "ON season_passes(status, valid_from, valid_to)"
            ),
        ),
    ),
    (
        8,
        (
            f"""
            CREATE TABLE consignment_events (
                {ms.ID_PK}
                consignment_id INTEGER NOT NULL
                    REFERENCES consignments(id) ON DELETE CASCADE,
                {
                ms.checked(
                    "status",
                    "'booked', 'loaded', 'in_transit', 'delivered', 'cancelled', 'amended'",
                )
            }
                actor TEXT NOT NULL,
                {ms.NOTE}
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX consignment_events_idx ON consignment_events(consignment_id, id)",
            (
                "INSERT INTO consignment_events"
                "(consignment_id, status, actor, note, created_at) "
                "SELECT id, 'booked', booked_by, 'backfilled at migration 8', booked_at "
                "FROM consignments"
            ),
            (
                "INSERT INTO consignment_events"
                "(consignment_id, status, actor, note, created_at) "
                "SELECT id, status, booked_by, "
                "'current status backfilled at migration 8', booked_at "
                "FROM consignments WHERE status <> 'booked'"
            ),
        ),
    ),
    (
        9,
        (
            f"""
            CREATE TABLE incident_actions (
                {ms.ID_PK}
                incident_id INTEGER NOT NULL
                    REFERENCES incidents(id) ON DELETE CASCADE,
                {ms.TITLE}
                owner TEXT NOT NULL,
                due_date TEXT NOT NULL,
                {ms.checked("status", "'open', 'done', 'cancelled'", "open")}
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                closed_by TEXT,
                closed_at TEXT
            )
            """,
            "CREATE INDEX incident_actions_idx ON incident_actions(incident_id, status, due_date)",
        ),
    ),
)

MIGRATIONS = (
    MIGRATIONS
    + LATE_MIGRATIONS
    + MIDDLE_MIGRATIONS
    + LATEST_MIGRATIONS
    + RECENT_MIGRATIONS
    + CURRENT_MIGRATIONS
    + NEWEST_MIGRATIONS
    + FRESH_MIGRATIONS
    + STATION_MIGRATIONS
    + STRUCTURE_MIGRATIONS
    + POWER_MIGRATIONS
    + DIAGRAM_MIGRATIONS
    + PASSENGER_MIGRATIONS
    + PERFORMANCE_MIGRATIONS
    + WELFARE_MIGRATIONS
    + WAGON_MIGRATIONS
    + CAPITAL_MIGRATIONS
    + REVENUE_MIGRATIONS
    + CAPACITY_MIGRATIONS
)

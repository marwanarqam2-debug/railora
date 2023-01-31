"""Schema migrations 25-28 (append-only; see migrations.py)."""

from __future__ import annotations

MIDDLE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        25,
        (
            """
            CREATE TABLE crew_pay_rates (
                id INTEGER PRIMARY KEY, role TEXT NOT NULL
                    CHECK (role IN ('driver', 'conductor', 'shunter')),
                hourly_cents INTEGER NOT NULL CHECK (hourly_cents > 0),
                overtime_percent INTEGER NOT NULL DEFAULT 150
                    CHECK (overtime_percent BETWEEN 100 AND 400),
                effective_from TEXT NOT NULL,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (role, effective_from)
            )
            """,
            """
            CREATE TABLE crew_payslips (
                id INTEGER PRIMARY KEY, crew_code TEXT NOT NULL
                    REFERENCES crew_members(code),
                role TEXT NOT NULL,
                period_start TEXT NOT NULL, period_end TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'approved', 'paid', 'void')),
                duty_minutes INTEGER NOT NULL CHECK (duty_minutes >= 0),
                overtime_minutes INTEGER NOT NULL CHECK (overtime_minutes >= 0),
                gross_cents INTEGER NOT NULL CHECK (gross_cents >= 0),
                generated_by TEXT NOT NULL, generated_at TEXT NOT NULL,
                approved_by TEXT, paid_by TEXT, voided_by TEXT,
                UNIQUE (crew_code, period_start, period_end),
                CHECK (period_end >= period_start)
            )
            """,
            """
            CREATE TABLE crew_payslip_lines (
                id INTEGER PRIMARY KEY, payslip_id INTEGER NOT NULL
                    REFERENCES crew_payslips(id) ON DELETE CASCADE,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                minutes INTEGER NOT NULL CHECK (minutes > 0),
                base_minutes INTEGER NOT NULL CHECK (base_minutes >= 0),
                overtime_minutes INTEGER NOT NULL CHECK (overtime_minutes >= 0),
                hourly_cents INTEGER NOT NULL CHECK (hourly_cents > 0),
                overtime_percent INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0)
            )
            """,
            "CREATE INDEX crew_payslips_period_idx ON crew_payslips(period_start, status)",
        ),
    ),
    (
        26,
        (
            """
            CREATE TABLE service_patterns (
                code TEXT PRIMARY KEY,
                kind TEXT NOT NULL DEFAULT 'passenger'
                    CHECK (kind IN ('passenger', 'freight', 'empty')),
                weekdays TEXT NOT NULL,
                valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'inactive')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (valid_to >= valid_from)
            )
            """,
            """
            CREATE TABLE pattern_stops (
                pattern_code TEXT NOT NULL
                    REFERENCES service_patterns(code) ON DELETE CASCADE,
                seq INTEGER NOT NULL CHECK (seq >= 1),
                station_code TEXT NOT NULL REFERENCES stations(code),
                arrival_min INTEGER, departure_min INTEGER,
                platform INTEGER NOT NULL DEFAULT 1 CHECK (platform >= 1),
                PRIMARY KEY (pattern_code, seq),
                CHECK (arrival_min IS NOT NULL OR departure_min IS NOT NULL)
            )
            """,
        ),
    ),
    (
        27,
        (
            """
            CREATE TABLE group_bookings (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                travel_class TEXT NOT NULL CHECK (travel_class IN ('standard', 'first')),
                organiser TEXT NOT NULL, group_name TEXT NOT NULL,
                seats_requested INTEGER NOT NULL CHECK (seats_requested >= 2),
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                discount_percent INTEGER NOT NULL DEFAULT 0
                    CHECK (discount_percent BETWEEN 0 AND 90),
                status TEXT NOT NULL DEFAULT 'enquiry' CHECK (
                    status IN ('enquiry', 'confirmed', 'paid', 'cancelled')),
                hold_expires_on TEXT, paid_cents INTEGER, paid_by TEXT, paid_at TEXT,
                cancelled_by TEXT, cancelled_at TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE group_members (
                id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL
                    REFERENCES group_bookings(id) ON DELETE CASCADE,
                passenger_name TEXT NOT NULL, ticket_reference TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX group_bookings_service_idx ON group_bookings(service_id, status)",
            "CREATE INDEX group_members_group_idx ON group_members(group_id)",
        ),
    ),
    (
        28,
        (
            """
            CREATE TABLE unit_components (
                id INTEGER PRIMARY KEY, unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                kind TEXT NOT NULL CHECK (kind IN (
                    'engine', 'bogie', 'brake', 'wheelset', 'door', 'hvac', 'battery')),
                serial TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'installed'
                    CHECK (status IN ('installed', 'removed')),
                installed_on TEXT NOT NULL, removed_on TEXT, life_km INTEGER
                    CHECK (life_km IS NULL OR life_km > 0),
                life_days INTEGER CHECK (life_days IS NULL OR life_days > 0),
                inspected_on TEXT, removed_by TEXT,
                installed_by TEXT NOT NULL, installed_at TEXT NOT NULL,
                CHECK (life_km IS NOT NULL OR life_days IS NOT NULL),
                CHECK (removed_on IS NULL OR removed_on >= installed_on)
            )
            """,
            "CREATE INDEX unit_components_unit_idx ON unit_components(unit_id, status)",
            "CREATE INDEX unit_components_serial_idx ON unit_components(serial, status)",
        ),
    ),
)

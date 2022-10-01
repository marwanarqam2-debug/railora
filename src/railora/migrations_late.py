"""Schema migrations from version 10 onward.

Append-only, exactly like the early migrations in
:mod:`railora.migrations`: never edit a shipped migration, append the
next one here. The split exists only to keep each declaration file
readable; application order is the combined tuple in migrations.py.
"""

from __future__ import annotations

LATE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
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
    (
        18,
        (
            "ALTER TABLE tickets ADD COLUMN exchange_fee_cents"
            " INTEGER NOT NULL DEFAULT 0 CHECK (exchange_fee_cents >= 0)",
            "ALTER TABLE tickets ADD COLUMN exchanged_from TEXT",
            "ALTER TABLE tickets ADD COLUMN exchanged_by TEXT",
            "ALTER TABLE tickets ADD COLUMN exchanged_at TEXT",
            "CREATE VIEW ticket_paid AS SELECT id, "
            "price_cents + class_change_cents + exchange_fee_cents AS paid_cents "
            "FROM tickets",
        ),
    ),
    (
        19,
        (
            """
            CREATE TABLE station_facilities (
                id INTEGER PRIMARY KEY,
                station_code TEXT NOT NULL REFERENCES stations(code),
                code TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('lift', 'ramp', 'waiting_room',
                    'toilets', 'cafe', 'ticket_office', 'parking',
                    'cycle_storage', 'help_point', 'left_luggage')),
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'closed', 'maintenance')),
                capacity INTEGER NOT NULL DEFAULT 0 CHECK (capacity >= 0),
                step_free INTEGER NOT NULL DEFAULT 0 CHECK (step_free IN (0, 1)),
                opens_min INTEGER CHECK (opens_min IS NULL
                    OR opens_min BETWEEN 0 AND 1439),
                closes_min INTEGER CHECK (closes_min IS NULL
                    OR closes_min BETWEEN 1 AND 1440),
                inspection_interval_days INTEGER NOT NULL DEFAULT 90
                    CHECK (inspection_interval_days BETWEEN 1 AND 3650),
                last_inspected_on TEXT,
                next_inspection_due TEXT,
                closure_reason TEXT,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (station_code, code),
                CHECK ((opens_min IS NULL) = (closes_min IS NULL)),
                CHECK (closes_min IS NULL OR closes_min > opens_min)
            )
            """,
            "CREATE INDEX station_facilities_idx ON station_facilities(station_code, status, kind)",
            "CREATE INDEX station_facilities_due_idx "
            "ON station_facilities(next_inspection_due, status)",
        ),
    ),
    (
        20,
        (
            """
            CREATE TABLE penalty_notices (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                station_code TEXT NOT NULL REFERENCES stations(code),
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                travel_class TEXT NOT NULL CHECK (travel_class IN ('standard', 'first')),
                reason TEXT NOT NULL CHECK (reason IN ('no_ticket', 'invalid_ticket',
                    'expired_pass', 'wrong_class', 'overstay')),
                passenger_name TEXT NOT NULL,
                fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                late_fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (late_fee_cents >= 0),
                status TEXT NOT NULL DEFAULT 'issued'
                    CHECK (status IN ('issued', 'appealed', 'upheld',
                                      'cancelled', 'paid')),
                issued_on TEXT NOT NULL,
                due_on TEXT NOT NULL,
                issued_by TEXT NOT NULL,
                issued_at TEXT NOT NULL,
                appeal_reason TEXT,
                appealed_on TEXT,
                decided_by TEXT,
                decided_on TEXT,
                decision_note TEXT,
                paid_by TEXT,
                paid_on TEXT,
                CHECK (due_on >= issued_on)
            )
            """,
            "CREATE INDEX penalty_notices_service_idx ON penalty_notices(service_id, status)",
            "CREATE INDEX penalty_notices_due_idx ON penalty_notices(due_on, status)",
        ),
    ),
    (
        21,
        (
            """
            CREATE TABLE possession_estimates (
                id INTEGER PRIMARY KEY,
                possession_id INTEGER NOT NULL
                    REFERENCES possessions(id) ON DELETE CASCADE,
                category TEXT NOT NULL CHECK (category IN ('labour', 'materials',
                    'plant', 'compensation', 'other')),
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'approved', 'superseded')),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                approved_by TEXT,
                approved_at TEXT
            )
            """,
            "CREATE INDEX possession_estimates_idx "
            "ON possession_estimates(possession_id, category, status)",
            """
            CREATE TABLE possession_cost_entries (
                id INTEGER PRIMARY KEY,
                entry_date TEXT NOT NULL,
                possession_id INTEGER NOT NULL
                    REFERENCES possessions(id) ON DELETE CASCADE,
                category TEXT NOT NULL CHECK (category IN ('labour', 'materials',
                    'plant', 'compensation', 'other')),
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                description TEXT NOT NULL,
                recorded_by TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX possession_cost_entries_idx "
            "ON possession_cost_entries(possession_id, category)",
        ),
    ),
    (
        22,
        (
            """
            CREATE TABLE waitlist_entries (
                id INTEGER PRIMARY KEY,
                passenger_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting'
                    CHECK (status IN ('waiting', 'promoted', 'cancelled', 'expired')),
                reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL
                    REFERENCES stations(code),
                travel_class TEXT NOT NULL
                    CHECK (travel_class IN ('standard', 'first')),
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                joined_on TEXT NOT NULL,
                expires_on TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                promoted_ticket TEXT,
                CHECK (expires_on >= joined_on)
            )
            """,
            "CREATE INDEX waitlist_entries_service_idx ON waitlist_entries(service_id, status, id)",
            "CREATE INDEX waitlist_entries_expiry_idx ON waitlist_entries(status, expires_on)",
        ),
    ),
    (
        23,
        (
            """
            CREATE TABLE incident_reviews (
                id INTEGER PRIMARY KEY,
                incident_id INTEGER NOT NULL UNIQUE
                    REFERENCES incidents(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'submitted', 'approved', 'returned')),
                root_cause_category TEXT CHECK (root_cause_category IN (
                    'equipment', 'infrastructure', 'human_factors', 'process',
                    'external', 'undetermined')),
                root_cause TEXT,
                contributing_factors TEXT,
                lessons TEXT,
                opened_by TEXT NOT NULL,
                opened_at TEXT NOT NULL,
                submitted_by TEXT,
                submitted_at TEXT,
                decided_by TEXT,
                decided_at TEXT,
                decision_note TEXT
            )
            """,
            "CREATE INDEX incident_reviews_status_idx "
            "ON incident_reviews(status, root_cause_category)",
        ),
    ),
    (
        24,
        (
            """
            CREATE TABLE freight_customers (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                credit_limit_cents INTEGER NOT NULL CHECK (credit_limit_cents >= 0),
                terms_days INTEGER NOT NULL DEFAULT 30
                    CHECK (terms_days BETWEEN 0 AND 90),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'suspended')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE freight_invoices (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                customer_code TEXT NOT NULL REFERENCES freight_customers(code),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'issued', 'part_paid', 'paid', 'void')),
                issued_on TEXT,
                due_on TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                voided_by TEXT,
                voided_at TEXT,
                void_reason TEXT,
                CHECK (due_on IS NULL OR issued_on IS NULL OR due_on >= issued_on)
            )
            """,
            """
            CREATE TABLE freight_invoice_lines (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL
                    REFERENCES freight_invoices(id) ON DELETE CASCADE,
                consignment_id INTEGER NOT NULL REFERENCES consignments(id),
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                description TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE freight_payments (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES freight_invoices(id),
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                paid_on TEXT NOT NULL,
                method TEXT NOT NULL
                    CHECK (method IN ('cash', 'card', 'bank_transfer')),
                recorded_by TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE freight_credit_notes (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES freight_invoices(id),
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                reason TEXT NOT NULL,
                issued_on TEXT NOT NULL,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX freight_invoices_customer_idx ON freight_invoices(customer_code, status)",
            "CREATE INDEX freight_invoice_lines_consignment_idx "
            "ON freight_invoice_lines(consignment_id)",
        ),
    ),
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
                travel_class TEXT NOT NULL
                    CHECK (travel_class IN ('standard', 'first')),
                organiser TEXT NOT NULL, group_name TEXT NOT NULL,
                seats_requested INTEGER NOT NULL CHECK (seats_requested >= 2),
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                discount_percent INTEGER NOT NULL DEFAULT 0
                    CHECK (discount_percent BETWEEN 0 AND 90),
                status TEXT NOT NULL DEFAULT 'enquiry'
                    CHECK (status IN ('enquiry', 'confirmed', 'paid', 'cancelled')),
                hold_expires_on TEXT, paid_cents INTEGER,
                paid_by TEXT, paid_at TEXT, cancelled_by TEXT, cancelled_at TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE group_members (
                id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL
                    REFERENCES group_bookings(id) ON DELETE CASCADE,
                passenger_name TEXT NOT NULL,
                ticket_reference TEXT,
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
                id INTEGER PRIMARY KEY, unit_id INTEGER NOT NULL
                    REFERENCES stock_units(id),
                kind TEXT NOT NULL CHECK (kind IN (
                    'engine', 'bogie', 'brake', 'wheelset', 'door', 'hvac', 'battery')),
                serial TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'installed'
                    CHECK (status IN ('installed', 'removed')),
                installed_on TEXT NOT NULL, removed_on TEXT,
                life_km INTEGER CHECK (life_km IS NULL OR life_km > 0),
                life_days INTEGER CHECK (life_days IS NULL OR life_days > 0),
                inspected_on TEXT,
                installed_by TEXT NOT NULL, installed_at TEXT NOT NULL,
                removed_by TEXT,
                CHECK (life_km IS NOT NULL OR life_days IS NOT NULL),
                CHECK (removed_on IS NULL OR removed_on >= installed_on)
            )
            """,
            "CREATE INDEX unit_components_unit_idx ON unit_components(unit_id, status)",
            "CREATE INDEX unit_components_serial_idx ON unit_components(serial, status)",
        ),
    ),
)

"""Schema migrations 10-24 (append-only; see migrations.py)."""

from __future__ import annotations

from railora import migrations_sql as ms

_VOCAB_KIND_SCHEDULED = ms.checked("kind", "'scheduled', 'unscheduled'")
_VOCAB_KIND_LIFT = ms.checked(
    "kind",
    "'lift', 'ramp', 'waiting_room', 'toilets', 'cafe', 'ticket_office', "
    "'parking', 'cycle_storage', 'help_point', 'left_luggage'",
)

LATE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        10,
        (
            f"""
            CREATE TABLE maintenance_records (
                {ms.ID_PK}
                unit_id INTEGER NOT NULL
                    REFERENCES stock_units(id) ON DELETE CASCADE,
                {_VOCAB_KIND_SCHEDULED}
                description TEXT NOT NULL,
                due_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK (status IN ('scheduled', 'in_progress',
                                      'completed', 'cancelled')),
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                started_on TEXT,
                completed_on TEXT,
                closed_by TEXT,
                closed_at TEXT
            )
            """,
            (
                "CREATE INDEX maintenance_records_idx "
                "ON maintenance_records(unit_id, status, due_date)"
            ),
        ),
    ),
    (
        11,
        (
            f"""
            CREATE TABLE crew_unavailability (
                {ms.ID_PK}
                crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                {ms.checked("kind", "'leave', 'sick', 'training', 'other'")}
                from_date TEXT NOT NULL,
                to_date TEXT NOT NULL,
                {ms.REASON}
                {ms.checked("status", "'active', 'cancelled'", "active")}
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                cancelled_by TEXT,
                cancelled_at TEXT,
                CHECK (to_date >= from_date)
            )
            """,
            (
                "CREATE INDEX crew_unavailability_idx "
                "ON crew_unavailability(crew_id, status, from_date, to_date)"
            ),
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
            f"""
            CREATE TABLE unit_defects (
                {ms.ID_PK}
                unit_id INTEGER NOT NULL
                    REFERENCES stock_units(id) ON DELETE CASCADE,
                {ms.SEVERITY}
                {ms.DESCRIPTION}
                {ms.checked("status", "'open', 'resolved'", "open")}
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
            (
                "ALTER TABLE maintenance_records ADD COLUMN estimated_cents"
                " INTEGER NOT NULL DEFAULT 0 CHECK (estimated_cents >= 0)"
            ),
            (
                "ALTER TABLE maintenance_records ADD COLUMN actual_cents"
                " INTEGER CHECK (actual_cents IS NULL OR actual_cents >= 0)"
            ),
            (
                "ALTER TABLE maintenance_records ADD COLUMN parts_cents"
                " INTEGER NOT NULL DEFAULT 0 CHECK (parts_cents >= 0)"
            ),
        ),
    ),
    (
        15,
        (
            f"""
            CREATE TABLE compensation_claims (
                {ms.ID_PK}
                incident_id INTEGER NOT NULL
                    REFERENCES incidents(id) ON DELETE CASCADE,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id),
                delay_min INTEGER NOT NULL CHECK (delay_min >= 30),
                percent INTEGER NOT NULL CHECK (percent IN (25, 50, 100)),
                {ms.AMOUNT_NONNEG}
                {ms.checked("status", "'filed', 'approved', 'rejected', 'paid'", "filed")}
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
            (
                "CREATE UNIQUE INDEX compensation_live_ticket_idx "
                "ON compensation_claims(ticket_id) WHERE status <> 'rejected'"
            ),
        ),
    ),
    (
        16,
        (
            f"""
            CREATE TABLE pass_freezes (
                {ms.ID_PK}
                pass_id INTEGER NOT NULL
                    REFERENCES season_passes(id) ON DELETE CASCADE,
                from_date TEXT NOT NULL,
                to_date TEXT NOT NULL,
                days INTEGER NOT NULL CHECK (days BETWEEN 1 AND 90),
                {ms.REASON}
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                CHECK (to_date >= from_date)
            )
            """,
            "CREATE INDEX pass_freezes_idx ON pass_freezes(pass_id, from_date, to_date)",
            (
                "ALTER TABLE season_passes ADD COLUMN extension_cents"
                " INTEGER NOT NULL DEFAULT 0 CHECK (extension_cents >= 0)"
            ),
            (
                "ALTER TABLE season_passes ADD COLUMN extended_days"
                " INTEGER NOT NULL DEFAULT 0 CHECK (extended_days >= 0)"
            ),
        ),
    ),
    (
        17,
        (
            "ALTER TABLE consignments ADD COLUMN delivered_on TEXT",
            "ALTER TABLE consignments ADD COLUMN delivered_to TEXT",
            "ALTER TABLE consignments ADD COLUMN delivery_proof TEXT",
            (
                "ALTER TABLE consignments ADD COLUMN demurrage_cents"
                " INTEGER NOT NULL DEFAULT 0 CHECK (demurrage_cents >= 0)"
            ),
        ),
    ),
    (
        18,
        (
            (
                "ALTER TABLE tickets ADD COLUMN exchange_fee_cents"
                " INTEGER NOT NULL DEFAULT 0 CHECK (exchange_fee_cents >= 0)"
            ),
            "ALTER TABLE tickets ADD COLUMN exchanged_from TEXT",
            "ALTER TABLE tickets ADD COLUMN exchanged_by TEXT",
            "ALTER TABLE tickets ADD COLUMN exchanged_at TEXT",
            (
                "CREATE VIEW ticket_paid AS SELECT id, "
                "price_cents + class_change_cents + exchange_fee_cents AS paid_cents "
                "FROM tickets"
            ),
        ),
    ),
    (
        19,
        (
            f"""
            CREATE TABLE station_facilities (
                {ms.ID_PK}
                {ms.STATION_FK}
                code TEXT NOT NULL,
                {_VOCAB_KIND_LIFT}
                name TEXT NOT NULL,
                {ms.checked("status", "'open', 'closed', 'maintenance'", "open")}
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
                {ms.CREATED_AT}
                UNIQUE (station_code, code),
                CHECK ((opens_min IS NULL) = (closes_min IS NULL)),
                CHECK (closes_min IS NULL OR closes_min > opens_min)
            )
            """,
            "CREATE INDEX station_facilities_idx ON station_facilities(station_code, status, kind)",
            (
                "CREATE INDEX station_facilities_due_idx "
                "ON station_facilities(next_inspection_due, status)"
            ),
        ),
    ),
    (
        20,
        (
            f"""
            CREATE TABLE penalty_notices (
                {ms.ID_PK}
                {ms.REFERENCE}
                {ms.SERVICE_FK}
                {ms.STATION_FK}
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                {ms.TRAVEL_CLASS}
                {
                ms.checked(
                    "reason",
                    "'no_ticket', 'invalid_ticket', 'expired_pass', 'wrong_class', 'overstay'",
                )
            }
                passenger_name TEXT NOT NULL,
                fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
                {ms.AMOUNT_NONNEG}
                late_fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (late_fee_cents >= 0),
                {
                ms.checked(
                    "status",
                    "'issued', 'appealed', 'upheld', 'cancelled', 'paid'",
                    "issued",
                )
            }
                issued_on TEXT NOT NULL,
                {ms.DUE_ON}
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
            f"""
            CREATE TABLE possession_estimates (
                {ms.ID_PK}
                possession_id INTEGER NOT NULL
                    REFERENCES possessions(id) ON DELETE CASCADE,
                {ms.checked("category", "'labour', 'materials', 'plant', 'compensation', 'other'")}
                {ms.AMOUNT_POSITIVE}
                {ms.checked("status", "'draft', 'approved', 'superseded'", "draft")}
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
                approved_by TEXT,
                approved_at TEXT
            )
            """,
            (
                "CREATE INDEX possession_estimates_idx "
                "ON possession_estimates(possession_id, category, status)"
            ),
            f"""
            CREATE TABLE possession_cost_entries (
                {ms.ID_PK}
                entry_date TEXT NOT NULL,
                possession_id INTEGER NOT NULL
                    REFERENCES possessions(id) ON DELETE CASCADE,
                {ms.checked("category", "'labour', 'materials', 'plant', 'compensation', 'other'")}
                {ms.AMOUNT_POSITIVE}
                {ms.DESCRIPTION}
                recorded_by TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """,
            (
                "CREATE INDEX possession_cost_entries_idx "
                "ON possession_cost_entries(possession_id, category)"
            ),
        ),
    ),
    (
        22,
        (
            f"""
            CREATE TABLE waitlist_entries (
                {ms.ID_PK}
                passenger_name TEXT NOT NULL,
                {ms.checked("status", "'waiting', 'promoted', 'cancelled', 'expired'", "waiting")}
                {ms.REFERENCE}
                {ms.SERVICE_FK}
                fare_id INTEGER NOT NULL REFERENCES fare_products(id),
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL
                    REFERENCES stations(code),
                {ms.TRAVEL_CLASS}
                {ms.PRICE_NONNEG}
                joined_on TEXT NOT NULL,
                expires_on TEXT NOT NULL,
                created_by TEXT NOT NULL,
                {ms.CREATED_AT}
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
            f"""
            CREATE TABLE incident_reviews (
                {ms.ID_PK}
                incident_id INTEGER NOT NULL UNIQUE
                    REFERENCES incidents(id) ON DELETE CASCADE,
                {ms.checked("status", "'draft', 'submitted', 'approved', 'returned'", "draft")}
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
            (
                "CREATE INDEX incident_reviews_status_idx "
                "ON incident_reviews(status, root_cause_category)"
            ),
        ),
    ),
    (
        24,
        (
            f"""
            CREATE TABLE freight_customers (
                {ms.CODE_PK}
                name TEXT NOT NULL,
                credit_limit_cents INTEGER NOT NULL CHECK (credit_limit_cents >= 0),
                terms_days INTEGER NOT NULL DEFAULT 30
                    CHECK (terms_days BETWEEN 0 AND 90),
                {ms.checked("status", "'active', 'suspended'", "active")}
                {ms.CREATED_END}
            )
            """,
            f"""
            CREATE TABLE freight_invoices (
                {ms.REFERENCE_ID}
                customer_code TEXT NOT NULL REFERENCES freight_customers(code),
                {ms.checked("status", "'draft', 'issued', 'part_paid', 'paid', 'void'", "draft")}
                issued_on TEXT,
                due_on TEXT,
                {ms.CREATED_BY_AT}
                voided_by TEXT,
                voided_at TEXT,
                void_reason TEXT,
                CHECK (due_on IS NULL OR issued_on IS NULL OR due_on >= issued_on)
            )
            """,
            f"""
            CREATE TABLE freight_invoice_lines (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL
                    REFERENCES freight_invoices(id) ON DELETE CASCADE,
                consignment_id INTEGER NOT NULL REFERENCES consignments(id),
                {ms.AMOUNT_NONNEG}
                description TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE freight_payments (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES freight_invoices(id),
                {ms.AMOUNT_POSITIVE}
                paid_on TEXT NOT NULL,
                {ms.checked("method", "'cash', 'card', 'bank_transfer'")}
                recorded_by TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE freight_credit_notes (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES freight_invoices(id),
                {ms.AMOUNT_POSITIVE}
                {ms.REASON}
                issued_on TEXT NOT NULL,
                {ms.CREATED_END}
            )
            """,
            "CREATE INDEX freight_invoices_customer_idx ON freight_invoices(customer_code, status)",
            (
                "CREATE INDEX freight_invoice_lines_consignment_idx "
                "ON freight_invoice_lines(consignment_id)"
            ),
        ),
    ),
)

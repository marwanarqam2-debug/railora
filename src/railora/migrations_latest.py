"""Schema migrations 29-37 (append-only; see migrations.py)."""

from __future__ import annotations

from railora import migrations_sql as ms

_VOCAB_KIND_MEDICAL = ms.checked("kind", "'medical', 'traction', 'route', 'safety', 'first_aid'")
_VOCAB_CATEGORY_BAG = ms.checked(
    "category",
    "'bag', 'clothing', 'electronics', 'documents', 'keys', 'umbrella', 'jewellery', 'other'",
)
_VOCAB_STATUS_REQUESTED = ms.checked(
    "status",
    "'requested', 'confirmed', 'completed', 'cancelled', 'no_show'",
    "requested",
)
_VOCAB_CAUSE_SIGNAL_FAILURE = ms.checked(
    "cause",
    "'signal_failure', 'track_defect', 'stock_failure', 'crew_shortage', "
    "'weather', 'trespass', 'level_crossing', 'power_failure', 'other'",
)

LATEST_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        29,
        (
            f"""
            CREATE TABLE crew_certifications (
                id INTEGER PRIMARY KEY, crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                {_VOCAB_KIND_MEDICAL}
                issued_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                issuer TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'live'
                    CHECK (status IN ('live', 'revoked')),
                revoked_by TEXT, revoke_reason TEXT, created_at TEXT NOT NULL,
                CHECK (expires_on > issued_on)
            )
            """,
            (
                "CREATE INDEX crew_certifications_member_idx "
                "ON crew_certifications(crew_id, kind, status)"
            ),
            (
                "CREATE INDEX crew_certifications_expiry_idx "
                "ON crew_certifications(status, expires_on)"
            ),
        ),
    ),
    (
        30,
        (
            f"""
            CREATE TABLE loyalty_members (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL, email TEXT NOT NULL,
                joined_on TEXT NOT NULL,
                {ms.checked("status", "'active', 'suspended'", "active")}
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
            f"""
            CREATE TABLE loyalty_vouchers (
                {ms.REFERENCE_ID}
                member_id INTEGER NOT NULL
                    REFERENCES loyalty_members(id) ON DELETE CASCADE,
                value_cents INTEGER NOT NULL CHECK (value_cents > 0),
                issued_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                {ms.checked("status", "'live', 'applied'", "live")}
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
            f"""
            CREATE TABLE catering_items (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                {ms.checked("category", "'drink', 'food', 'snack', 'meal'")}
                price_cents INTEGER NOT NULL CHECK (price_cents > 0),
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE catering_orders (
                {ms.REFERENCE_ID}
                ticket_reference TEXT NOT NULL,
                {ms.SERVICE_DAY}
                {ms.checked("status", "'placed', 'prepared', 'delivered', 'cancelled'", "placed")}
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
            (
                "CREATE INDEX catering_orders_service_idx "
                "ON catering_orders(service_code, service_date, status)"
            ),
        ),
    ),
    (
        32,
        (
            f"""
            CREATE TABLE lost_property (
                {ms.REFERENCE_ID}
                {_VOCAB_CATEGORY_BAG}
                {ms.DESCRIPTION}
                found_at_station TEXT NOT NULL REFERENCES stations(code),
                found_on TEXT NOT NULL, service_code TEXT,
                estimated_value_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (estimated_value_cents >= 0),
                {
                ms.checked(
                    "status",
                    "'stored', 'claim_pending', 'returned', 'disposed'",
                    "stored",
                )
            }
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
            f"""
            CREATE TABLE assistance_bookings (
                {ms.REFERENCE_ID}
                ticket_reference TEXT NOT NULL,
                {ms.SERVICE_DAY}
                {
                ms.checked(
                    "kind",
                    "'ramp', 'wheelchair_space', 'guidance', 'luggage', 'boarding'",
                )
            }
                from_station TEXT NOT NULL REFERENCES stations(code),
                to_station TEXT NOT NULL REFERENCES stations(code),
                passenger_name TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                {_VOCAB_STATUS_REQUESTED}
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
            f"""
            CREATE TABLE bike_capacity (
                {ms.SERVICE_DAY}
                spaces INTEGER NOT NULL CHECK (spaces BETWEEN 0 AND 100),
                PRIMARY KEY (service_code, service_date)
            )
            """,
            f"""
            CREATE TABLE bike_reservations (
                {ms.REFERENCE_ID}
                ticket_reference TEXT NOT NULL,
                {ms.SERVICE_DAY}
                origin_code TEXT NOT NULL, destination_code TEXT NOT NULL,
                fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
                {
                ms.checked(
                    "status",
                    "'reserved', 'checked_in', 'cancelled', 'no_show'",
                    "reserved",
                )
            }
                booked_on TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            (
                "CREATE INDEX bike_reservations_service_idx "
                "ON bike_reservations(service_code, service_date, status)"
            ),
        ),
    ),
    (
        35,
        (
            f"""
            CREATE TABLE disruptions (
                {ms.REFERENCE_ID}
                {_VOCAB_CAUSE_SIGNAL_FAILURE}
                {ms.checked("severity", "'minor', 'major', 'severe'")}
                {ms.checked("status", "'declared', 'active', 'resolved', 'cancelled'", "declared")}
                {ms.TITLE}
                {ms.STATION_FK_NULL}
                section_id INTEGER REFERENCES sections(id),
                declared_on TEXT NOT NULL,
                declared_min INTEGER NOT NULL CHECK (declared_min BETWEEN 0 AND 1439),
                expected_end_min INTEGER CHECK (expected_end_min BETWEEN 0 AND 2879),
                resolved_on TEXT,
                resolved_min INTEGER CHECK (resolved_min BETWEEN 0 AND 1439),
                declared_by TEXT NOT NULL, resolved_by TEXT,
                {ms.CREATED_AT}
                CHECK ((resolved_on IS NULL) = (resolved_min IS NULL))
            )
            """,
            f"""
            CREATE TABLE disruption_alterations (
                {ms.REFERENCE_ID}
                disruption_id INTEGER NOT NULL
                    REFERENCES disruptions(id) ON DELETE CASCADE,
                {ms.SERVICE_DAY}
                {ms.checked("kind", "'cancel', 'short_turn', 'divert', 'retime'")}
                {ms.checked("status", "'planned', 'applied', 'withdrawn'", "planned")}
                at_station TEXT REFERENCES stations(code),
                via_station TEXT REFERENCES stations(code),
                delay_min INTEGER NOT NULL DEFAULT 0
                    CHECK (delay_min BETWEEN 0 AND 720),
                {ms.NOTE}
                {ms.CREATED_END}
            )
            """,
            f"""
            CREATE TABLE disruption_notices (
                {ms.REFERENCE_ID}
                disruption_id INTEGER NOT NULL
                    REFERENCES disruptions(id) ON DELETE CASCADE,
                {ms.checked("channel", "'station', 'onboard', 'online'")}
                {ms.STATION_FK_NULL}
                message TEXT NOT NULL,
                issued_on TEXT NOT NULL,
                issued_min INTEGER NOT NULL CHECK (issued_min BETWEEN 0 AND 1439),
                {ms.checked("status", "'issued', 'withdrawn'", "issued")}
                issued_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX disruptions_live_idx ON disruptions(status, declared_on)",
            (
                "CREATE INDEX disruption_alterations_service_idx "
                "ON disruption_alterations(service_code, service_date, status)"
            ),
            (
                "CREATE INDEX disruption_alterations_parent_idx "
                "ON disruption_alterations(disruption_id, status)"
            ),
            (
                "CREATE INDEX disruption_notices_parent_idx "
                "ON disruption_notices(disruption_id, status)"
            ),
        ),
    ),
    (
        36,
        (
            f"""
            CREATE TABLE seat_inventory (
                {ms.SERVICE_DAY}
                {ms.TRAVEL_CLASS}
                capacity INTEGER NOT NULL CHECK (capacity >= 0),
                overbook_allowance INTEGER NOT NULL DEFAULT 0
                    CHECK (overbook_allowance >= 0),
                {ms.checked("status", "'open', 'closed'", "open")}
                updated_by TEXT NOT NULL, updated_at TEXT NOT NULL,
                PRIMARY KEY (service_code, service_date, travel_class)
            )
            """,
            f"""
            CREATE TABLE fare_buckets (
                {ms.ID_PK}
                {ms.SERVICE_DAY}
                {ms.TRAVEL_CLASS}
                bucket_code TEXT NOT NULL,
                rank INTEGER NOT NULL CHECK (rank BETWEEN 1 AND 20),
                booking_limit INTEGER NOT NULL CHECK (booking_limit >= 0),
                {ms.checked("status", "'open', 'closed'", "open")}
                UNIQUE (service_code, service_date, travel_class, bucket_code),
                UNIQUE (service_code, service_date, travel_class, rank)
            )
            """,
            f"""
            CREATE TABLE denied_boardings (
                {ms.REFERENCE_ID}
                ticket_reference TEXT NOT NULL UNIQUE,
                {ms.SERVICE_DAY}
                {ms.TRAVEL_CLASS}
                compensation_cents INTEGER NOT NULL
                    CHECK (compensation_cents >= 0),
                recorded_by TEXT NOT NULL, recorded_at TEXT NOT NULL
            )
            """,
            "ALTER TABLE tickets ADD COLUMN bucket_code TEXT",
            (
                "CREATE INDEX fare_buckets_service_idx ON fare_buckets"
                "(service_code, service_date, travel_class, rank)"
            ),
            (
                "CREATE INDEX denied_boardings_service_idx ON denied_boardings"
                "(service_code, service_date)"
            ),
        ),
    ),
    (
        37,
        (
            f"""
            CREATE TABLE roster_periods (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
                {ms.checked("status", "'draft', 'published', 'locked'", "draft")}
                max_duty_min INTEGER NOT NULL DEFAULT 720
                    CHECK (max_duty_min BETWEEN 60 AND 960),
                min_rest_min INTEGER NOT NULL DEFAULT 720
                    CHECK (min_rest_min BETWEEN 0 AND 1440),
                weekly_cap_min INTEGER NOT NULL DEFAULT 3600
                    CHECK (weekly_cap_min BETWEEN 60 AND 5040),
                max_consecutive_days INTEGER NOT NULL DEFAULT 6
                    CHECK (max_consecutive_days BETWEEN 1 AND 14),
                max_night_duties INTEGER NOT NULL DEFAULT 3
                    CHECK (max_night_duties BETWEEN 0 AND 7),
                require_certificates INTEGER NOT NULL DEFAULT 0
                    CHECK (require_certificates IN (0, 1)),
                created_by TEXT NOT NULL, published_by TEXT,
                locked_by TEXT, created_at TEXT NOT NULL,
                CHECK (ends_on >= starts_on)
            )
            """,
            f"""
            CREATE TABLE roster_templates (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                {ms.checked("role", "'driver', 'conductor', 'shunter'")}
                pattern TEXT NOT NULL CHECK (length(pattern) = 7),
                {ms.CREATED_END}
            )
            """,
            f"""
            CREATE TABLE roster_template_members (
                {ms.ID_PK}
                period_id INTEGER NOT NULL
                    REFERENCES roster_periods(id) ON DELETE CASCADE,
                template_id INTEGER NOT NULL
                    REFERENCES roster_templates(id) ON DELETE CASCADE,
                crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                assigned_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (period_id, crew_id)
            )
            """,
            f"""
            CREATE TABLE duty_swap_requests (
                {ms.REFERENCE_ID}
                {ms.SERVICE_DAY}
                from_crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                to_crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                {ms.REASON}
                {
                ms.checked(
                    "status",
                    "'requested', 'approved', 'rejected', 'cancelled'",
                    "requested",
                )
            }
                requested_by TEXT NOT NULL, decided_by TEXT,
                decision_note TEXT, created_at TEXT NOT NULL,
                decided_at TEXT,
                CHECK (from_crew_id <> to_crew_id)
            )
            """,
            "CREATE INDEX roster_periods_range_idx ON roster_periods(starts_on, ends_on, status)",
            (
                "CREATE INDEX roster_template_members_period_idx "
                "ON roster_template_members(period_id, template_id)"
            ),
            (
                "CREATE INDEX duty_swap_requests_service_idx "
                "ON duty_swap_requests(service_code, service_date, status)"
            ),
            (
                "CREATE INDEX duty_swap_requests_crew_idx "
                "ON duty_swap_requests(from_crew_id, to_crew_id, status)"
            ),
        ),
    ),
)

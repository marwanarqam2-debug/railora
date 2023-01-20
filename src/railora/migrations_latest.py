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
    (
        35,
        (
            """
            CREATE TABLE disruptions (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                cause TEXT NOT NULL CHECK (cause IN (
                    'signal_failure', 'track_defect', 'stock_failure',
                    'crew_shortage', 'weather', 'trespass', 'level_crossing',
                    'power_failure', 'other')),
                severity TEXT NOT NULL CHECK (severity IN ('minor', 'major', 'severe')),
                status TEXT NOT NULL DEFAULT 'declared' CHECK (status IN (
                    'declared', 'active', 'resolved', 'cancelled')),
                title TEXT NOT NULL,
                station_code TEXT REFERENCES stations(code),
                section_id INTEGER REFERENCES sections(id),
                declared_on TEXT NOT NULL,
                declared_min INTEGER NOT NULL CHECK (declared_min BETWEEN 0 AND 1439),
                expected_end_min INTEGER CHECK (expected_end_min BETWEEN 0 AND 2879),
                resolved_on TEXT,
                resolved_min INTEGER CHECK (resolved_min BETWEEN 0 AND 1439),
                declared_by TEXT NOT NULL, resolved_by TEXT,
                created_at TEXT NOT NULL,
                CHECK ((resolved_on IS NULL) = (resolved_min IS NULL))
            )
            """,
            """
            CREATE TABLE disruption_alterations (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                disruption_id INTEGER NOT NULL
                    REFERENCES disruptions(id) ON DELETE CASCADE,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN (
                    'cancel', 'short_turn', 'divert', 'retime')),
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'applied', 'withdrawn')),
                at_station TEXT REFERENCES stations(code),
                via_station TEXT REFERENCES stations(code),
                delay_min INTEGER NOT NULL DEFAULT 0
                    CHECK (delay_min BETWEEN 0 AND 720),
                note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE disruption_notices (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                disruption_id INTEGER NOT NULL
                    REFERENCES disruptions(id) ON DELETE CASCADE,
                channel TEXT NOT NULL CHECK (channel IN (
                    'station', 'onboard', 'online')),
                station_code TEXT REFERENCES stations(code),
                message TEXT NOT NULL,
                issued_on TEXT NOT NULL,
                issued_min INTEGER NOT NULL CHECK (issued_min BETWEEN 0 AND 1439),
                status TEXT NOT NULL DEFAULT 'issued' CHECK (status IN (
                    'issued', 'withdrawn')),
                issued_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX disruptions_live_idx ON disruptions(status, declared_on)",
            "CREATE INDEX disruption_alterations_service_idx "
            "ON disruption_alterations(service_code, service_date, status)",
            "CREATE INDEX disruption_alterations_parent_idx "
            "ON disruption_alterations(disruption_id, status)",
            "CREATE INDEX disruption_notices_parent_idx "
            "ON disruption_notices(disruption_id, status)",
        ),
    ),
    (
        36,
        (
            """
            CREATE TABLE seat_inventory (
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                travel_class TEXT NOT NULL
                    CHECK (travel_class IN ('standard', 'first')),
                capacity INTEGER NOT NULL CHECK (capacity >= 0),
                overbook_allowance INTEGER NOT NULL DEFAULT 0
                    CHECK (overbook_allowance >= 0),
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'closed')),
                updated_by TEXT NOT NULL, updated_at TEXT NOT NULL,
                PRIMARY KEY (service_code, service_date, travel_class)
            )
            """,
            """
            CREATE TABLE fare_buckets (
                id INTEGER PRIMARY KEY,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                travel_class TEXT NOT NULL
                    CHECK (travel_class IN ('standard', 'first')),
                bucket_code TEXT NOT NULL,
                rank INTEGER NOT NULL CHECK (rank BETWEEN 1 AND 20),
                booking_limit INTEGER NOT NULL CHECK (booking_limit >= 0),
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'closed')),
                UNIQUE (service_code, service_date, travel_class, bucket_code),
                UNIQUE (service_code, service_date, travel_class, rank)
            )
            """,
            """
            CREATE TABLE denied_boardings (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                ticket_reference TEXT NOT NULL UNIQUE,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                travel_class TEXT NOT NULL
                    CHECK (travel_class IN ('standard', 'first')),
                compensation_cents INTEGER NOT NULL
                    CHECK (compensation_cents >= 0),
                recorded_by TEXT NOT NULL, recorded_at TEXT NOT NULL
            )
            """,
            "ALTER TABLE tickets ADD COLUMN bucket_code TEXT",
            "CREATE INDEX fare_buckets_service_idx ON fare_buckets"
            "(service_code, service_date, travel_class, rank)",
            "CREATE INDEX denied_boardings_service_idx ON denied_boardings"
            "(service_code, service_date)",
        ),
    ),
    (
        37,
        (
            """
            CREATE TABLE roster_periods (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'published', 'locked')),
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
            """
            CREATE TABLE roster_templates (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL
                    CHECK (role IN ('driver', 'conductor', 'shunter')),
                pattern TEXT NOT NULL CHECK (length(pattern) = 7),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE roster_template_members (
                id INTEGER PRIMARY KEY,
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
            """
            CREATE TABLE duty_swap_requests (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                service_code TEXT NOT NULL, service_date TEXT NOT NULL,
                from_crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                to_crew_id INTEGER NOT NULL
                    REFERENCES crew_members(id) ON DELETE CASCADE,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'requested'
                    CHECK (status IN (
                        'requested', 'approved', 'rejected', 'cancelled')),
                requested_by TEXT NOT NULL, decided_by TEXT,
                decision_note TEXT, created_at TEXT NOT NULL,
                decided_at TEXT,
                CHECK (from_crew_id <> to_crew_id)
            )
            """,
            "CREATE INDEX roster_periods_range_idx ON roster_periods(starts_on, ends_on, status)",
            "CREATE INDEX roster_template_members_period_idx "
            "ON roster_template_members(period_id, template_id)",
            "CREATE INDEX duty_swap_requests_service_idx "
            "ON duty_swap_requests(service_code, service_date, status)",
            "CREATE INDEX duty_swap_requests_crew_idx "
            "ON duty_swap_requests(from_crew_id, to_crew_id, status)",
        ),
    ),
    (
        38,
        (
            # Freight network flows: terminals with daily handling
            # capacity, multi-leg flows routed over sections, hub
            # handling events and wagonload consolidation loads.
            # Sections gain a daily freight capacity the router
            # respects; invoice lines gain an optional flow link so a
            # delivered flow can be billed beside consignments.
            """
            CREATE TABLE freight_terminals (
                code TEXT PRIMARY KEY,
                station_code TEXT NOT NULL REFERENCES stations(code),
                name TEXT NOT NULL,
                handling_capacity_kg INTEGER NOT NULL
                    CHECK (handling_capacity_kg BETWEEN 1 AND 100000000),
                handling_fee_cents_per_tonne INTEGER NOT NULL DEFAULT 0
                    CHECK (handling_fee_cents_per_tonne BETWEEN 0 AND 1000000),
                dwell_fee_cents_per_tonne_day INTEGER NOT NULL DEFAULT 0
                    CHECK (dwell_fee_cents_per_tonne_day BETWEEN 0 AND 1000000),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'closed')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "ALTER TABLE sections ADD COLUMN freight_capacity_kg INTEGER "
            "NOT NULL DEFAULT 2000000 CHECK (freight_capacity_kg >= 0)",
            """
            CREATE TABLE freight_flows (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                customer_code TEXT REFERENCES freight_customers(code),
                origin_terminal TEXT NOT NULL REFERENCES freight_terminals(code),
                destination_terminal TEXT NOT NULL
                    REFERENCES freight_terminals(code),
                commodity TEXT NOT NULL,
                hazard_class TEXT NOT NULL DEFAULT 'none' CHECK (hazard_class IN
                    ('none', 'flammable', 'corrosive', 'toxic', 'explosive')),
                weight_kg INTEGER NOT NULL CHECK (weight_kg BETWEEN 1 AND 2000000),
                rate_cents_per_tonne_km INTEGER NOT NULL
                    CHECK (rate_cents_per_tonne_km BETWEEN 0 AND 1000000),
                distance_m INTEGER NOT NULL DEFAULT 0 CHECK (distance_m >= 0),
                price_cents INTEGER NOT NULL DEFAULT 0 CHECK (price_cents >= 0),
                handling_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (handling_cents >= 0),
                planned_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'routed' CHECK (status IN
                    ('routed', 'in_transit', 'arrived', 'delivered', 'cancelled')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (origin_terminal <> destination_terminal)
            )
            """,
            """
            CREATE TABLE freight_flow_legs (
                id INTEGER PRIMARY KEY,
                flow_id INTEGER NOT NULL
                    REFERENCES freight_flows(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL CHECK (seq >= 1),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                from_code TEXT NOT NULL, to_code TEXT NOT NULL,
                distance_m INTEGER NOT NULL CHECK (distance_m > 0),
                UNIQUE (flow_id, seq)
            )
            """,
            """
            CREATE TABLE freight_flow_events (
                id INTEGER PRIMARY KEY,
                flow_id INTEGER NOT NULL
                    REFERENCES freight_flows(id) ON DELETE CASCADE,
                event TEXT NOT NULL,
                terminal_code TEXT REFERENCES freight_terminals(code),
                event_on TEXT,
                actor TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE freight_loads (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                origin_terminal TEXT NOT NULL REFERENCES freight_terminals(code),
                destination_terminal TEXT NOT NULL
                    REFERENCES freight_terminals(code),
                planned_on TEXT NOT NULL,
                capacity_kg INTEGER NOT NULL
                    CHECK (capacity_kg BETWEEN 1 AND 10000000),
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN
                    ('open', 'sealed', 'departed', 'cancelled')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (origin_terminal <> destination_terminal)
            )
            """,
            """
            CREATE TABLE freight_load_flows (
                load_id INTEGER NOT NULL
                    REFERENCES freight_loads(id) ON DELETE CASCADE,
                flow_id INTEGER NOT NULL UNIQUE
                    REFERENCES freight_flows(id) ON DELETE CASCADE,
                added_by TEXT NOT NULL, added_at TEXT NOT NULL,
                PRIMARY KEY (load_id, flow_id)
            )
            """,
            # Rebuild invoice lines so a line may bill a delivered
            # flow instead of a consignment (exactly one of the two).
            """
            CREATE TABLE freight_invoice_lines_new (
                id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL
                    REFERENCES freight_invoices(id) ON DELETE CASCADE,
                consignment_id INTEGER REFERENCES consignments(id),
                flow_id INTEGER REFERENCES freight_flows(id),
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                description TEXT NOT NULL,
                CHECK ((consignment_id IS NULL) <> (flow_id IS NULL))
            )
            """,
            "INSERT INTO freight_invoice_lines_new"
            "(id, invoice_id, consignment_id, amount_cents, description) "
            "SELECT id, invoice_id, consignment_id, amount_cents, description "
            "FROM freight_invoice_lines",
            "DROP TABLE freight_invoice_lines",
            "ALTER TABLE freight_invoice_lines_new RENAME TO freight_invoice_lines",
            "CREATE INDEX freight_flows_day_idx ON freight_flows(planned_on, status)",
            "CREATE INDEX freight_flow_legs_section_idx ON freight_flow_legs(section_id, flow_id)",
            "CREATE INDEX freight_flow_events_flow_idx ON freight_flow_events(flow_id, id)",
            "CREATE INDEX freight_loads_day_idx ON freight_loads(planned_on, status)",
            "CREATE INDEX freight_invoice_lines_flow_idx ON freight_invoice_lines(flow_id)",
        ),
    ),
)

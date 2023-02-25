"""Schema migrations from version 38 onward (append-only; see migrations.py)."""

from __future__ import annotations

RECENT_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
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
    (
        39,
        (
            # Station retail: lettable units at stations, tenants who
            # are also billing customers, leases over those units and
            # the deposit money held against each lease. Invoice lines
            # gain an optional lease link plus rent period so monthly
            # rent bills through the existing invoice lifecycle.
            """
            CREATE TABLE retail_units (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL,
                station_code TEXT NOT NULL REFERENCES stations(code),
                kind TEXT NOT NULL CHECK (kind IN ('cafe', 'shop', 'kiosk',
                    'vending', 'office', 'storage', 'advertising')),
                area_sqm INTEGER NOT NULL CHECK (area_sqm BETWEEN 1 AND 100000),
                status TEXT NOT NULL DEFAULT 'available' CHECK (status IN
                    ('available', 'maintenance', 'closed')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (station_code, code)
            )
            """,
            """
            CREATE TABLE retail_tenants (
                code TEXT PRIMARY KEY, name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'suspended')),
                contact TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, created_by TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE retail_leases (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                unit_id INTEGER NOT NULL REFERENCES retail_units(id),
                tenant_code TEXT NOT NULL REFERENCES retail_tenants(code),
                starts_on TEXT NOT NULL, ends_on TEXT NOT NULL, break_on TEXT,
                rent_cents_monthly INTEGER NOT NULL CHECK (rent_cents_monthly > 0),
                escalation_percent INTEGER NOT NULL DEFAULT 0
                    CHECK (escalation_percent BETWEEN 0 AND 50),
                deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
                notice_days INTEGER NOT NULL DEFAULT 90
                    CHECK (notice_days BETWEEN 0 AND 730),
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN
                    ('active', 'ended', 'terminated')),
                ended_on TEXT, end_reason TEXT, created_by TEXT NOT NULL,
                renewed_from_id INTEGER REFERENCES retail_leases(id),
                created_at TEXT NOT NULL,
                CHECK (ends_on > starts_on),
                CHECK (break_on IS NULL OR
                    (break_on > starts_on AND break_on < ends_on))
            )
            """,
            """
            CREATE TABLE retail_deposit_events (
                id INTEGER PRIMARY KEY, event_on TEXT NOT NULL,
                lease_id INTEGER NOT NULL REFERENCES retail_leases(id)
                    ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('received', 'applied', 'returned')),
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                invoice_reference TEXT, actor TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            )
            """,
            # Rebuild invoice lines so a line may bill one month of
            # lease rent instead of a consignment or a flow.
            """
            CREATE TABLE freight_invoice_lines_new (
                id INTEGER PRIMARY KEY, rent_period TEXT,
                invoice_id INTEGER NOT NULL REFERENCES freight_invoices(id)
                    ON DELETE CASCADE,
                lease_id INTEGER REFERENCES retail_leases(id),
                consignment_id INTEGER REFERENCES consignments(id),
                flow_id INTEGER REFERENCES freight_flows(id),
                description TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                CHECK ((consignment_id IS NOT NULL) +
                       (flow_id IS NOT NULL) +
                       (lease_id IS NOT NULL) = 1),
                CHECK ((lease_id IS NULL) = (rent_period IS NULL))
            )
            """,
            "INSERT INTO freight_invoice_lines_new"
            "(id, invoice_id, consignment_id, flow_id, amount_cents, description) "
            "SELECT id, invoice_id, consignment_id, flow_id, amount_cents, description "
            "FROM freight_invoice_lines",
            "DROP TABLE freight_invoice_lines",
            "ALTER TABLE freight_invoice_lines_new RENAME TO freight_invoice_lines",
            "CREATE INDEX retail_units_station_idx ON retail_units(station_code, status, kind)",
            "CREATE INDEX retail_leases_unit_idx "
            "ON retail_leases(unit_id, status, starts_on, ends_on)",
            "CREATE INDEX retail_leases_tenant_idx ON retail_leases(tenant_code, status, ends_on)",
            "CREATE INDEX retail_deposit_events_lease_idx ON retail_deposit_events(lease_id, id)",
            "CREATE INDEX freight_invoice_lines_lease_idx "
            "ON freight_invoice_lines(lease_id, rent_period)",
            "CREATE INDEX freight_invoice_lines_consignment_idx "
            "ON freight_invoice_lines(consignment_id)",
            "CREATE INDEX freight_invoice_lines_flow_idx ON freight_invoice_lines(flow_id)",
        ),
    ),
    (
        40,
        (
            # Accessibility depth: a per-station profile (step-free
            # route, tactile paving, hearing loops, accessible
            # toilets, staffing hours), dated audits that supersede
            # each other and expire, and an outage lifecycle over the
            # accessibility facilities. Facilities gain escalator and
            # hearing-loop kinds; assistance gains a missed outcome
            # with compensation due/paid/waived.
            """
            CREATE TABLE station_facilities_new (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL,
                station_code TEXT NOT NULL REFERENCES stations(code),
                kind TEXT NOT NULL CHECK (kind IN ('lift', 'ramp', 'escalator',
                    'hearing_loop', 'waiting_room', 'toilets', 'cafe',
                    'ticket_office', 'parking', 'cycle_storage',
                    'help_point', 'left_luggage')),
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN
                    ('open', 'closed', 'maintenance')),
                inspection_interval_days INTEGER NOT NULL DEFAULT 90
                    CHECK (inspection_interval_days BETWEEN 1 AND 3650),
                capacity INTEGER NOT NULL DEFAULT 0 CHECK (capacity >= 0), step_free
                    INTEGER NOT NULL DEFAULT 0 CHECK (step_free IN (0, 1)),
                opens_min INTEGER CHECK (opens_min BETWEEN 0 AND 1439), closes_min
                    INTEGER CHECK (closes_min BETWEEN 1 AND 1440),
                last_inspected_on TEXT, next_inspection_due TEXT,
                closure_reason TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (station_code, code), CHECK (capacity >= 0),
                CHECK ((opens_min IS NULL) = (closes_min IS NULL)),
                CHECK (closes_min IS NULL OR closes_min > opens_min)
            )
            """,
            "INSERT INTO station_facilities_new(id, station_code, code, kind, name, "
            "status, capacity, step_free, opens_min, closes_min, "
            "inspection_interval_days, last_inspected_on, next_inspection_due, "
            "closure_reason, created_by, created_at) SELECT id, station_code, code, "
            "kind, name, status, capacity, step_free, opens_min, closes_min, "
            "inspection_interval_days, last_inspected_on, next_inspection_due, "
            "closure_reason, created_by, created_at FROM station_facilities",
            "DROP TABLE station_facilities",
            "ALTER TABLE station_facilities_new RENAME TO station_facilities",
            "CREATE INDEX station_facilities_idx ON station_facilities(station_code, status, kind)",
            "CREATE INDEX station_facilities_due_idx "
            "ON station_facilities(next_inspection_due, status)",
            """
            CREATE TABLE station_accessibility_profiles (
                station_code TEXT PRIMARY KEY REFERENCES stations(code), step_free_route
                    TEXT NOT NULL CHECK (step_free_route IN ('full', 'partial', 'none')),
                tactile_paving INTEGER NOT NULL DEFAULT 0 CHECK (tactile_paving IN (0, 1)),
                hearing_loops INTEGER NOT NULL DEFAULT 0 CHECK (hearing_loops IN (0, 1)),
                accessible_toilets INTEGER NOT NULL DEFAULT 0 CHECK
                    (accessible_toilets IN (0, 1)),
                staffed_from_min INTEGER CHECK (staffed_from_min BETWEEN 0 AND 1439),
                staffed_to_min INTEGER CHECK (staffed_to_min BETWEEN 1 AND 1440),
                assistance_point TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL
                    DEFAULT '', updated_by TEXT NOT NULL, updated_at TEXT NOT NULL,
                CHECK ((staffed_from_min IS NULL) = (staffed_to_min IS NULL)),
                CHECK (staffed_to_min IS NULL OR staffed_to_min > staffed_from_min)
            )
            """,
            """
            CREATE TABLE accessibility_audits (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                audited_on TEXT NOT NULL, auditor TEXT NOT NULL, station_code TEXT NOT NULL
                    REFERENCES stations(code),
                outcome TEXT NOT NULL CHECK (outcome IN ('pass', 'conditional',
                    'fail')), score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
                findings TEXT NOT NULL DEFAULT '', expires_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN
                    ('active', 'superseded')),
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL, CHECK
                    (expires_on > audited_on)
            )
            """,
            """
            CREATE TABLE accessibility_outages (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE, station_code TEXT
                    NOT NULL REFERENCES stations(code),
                facility_id INTEGER NOT NULL REFERENCES station_facilities(id),
                cause TEXT NOT NULL CHECK (cause IN
                    ('fault', 'planned', 'inspection', 'power', 'vandalism')),
                started_on TEXT NOT NULL, expected_restore_on TEXT,
                restored_on TEXT, note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open',
                    'restored')), reported_by TEXT NOT NULL, restored_by TEXT,
                created_at TEXT NOT NULL,
                CHECK (expected_restore_on IS NULL
                    OR expected_restore_on >= started_on),
                CHECK (restored_on IS NULL OR restored_on >= started_on),
                CHECK ((status = 'restored') = (restored_on IS NOT NULL))
            )
            """,
            """
            CREATE TABLE assistance_bookings_new (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE, service_code TEXT
                    NOT NULL, ticket_reference TEXT NOT NULL,
                service_date TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN
                    ('ramp', 'wheelchair_space', 'guidance', 'luggage', 'boarding')),
                from_station TEXT NOT NULL REFERENCES stations(code), to_station TEXT
                    NOT NULL REFERENCES stations(code),
                passenger_name TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'requested' CHECK (status IN
                    ('requested', 'confirmed', 'completed', 'cancelled',
                     'no_show', 'missed')),
                requested_on TEXT NOT NULL, assigned_staff TEXT, completed_by TEXT,
                created_at TEXT NOT NULL, missed_reason TEXT, missed_by TEXT,
                compensation_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (compensation_cents >= 0),
                compensation_status TEXT NOT NULL DEFAULT 'none' CHECK
                    (compensation_status IN ('none', 'due', 'paid', 'waived')),
                compensation_note TEXT NOT NULL DEFAULT ''
            )
            """,
            "INSERT INTO assistance_bookings_new(id, reference, ticket_reference, "
            "service_code, service_date, kind, from_station, to_station, "
            "passenger_name, notes, status, requested_on, assigned_staff, "
            "completed_by, created_at) SELECT id, reference, ticket_reference, "
            "service_code, service_date, kind, from_station, to_station, "
            "passenger_name, notes, status, requested_on, assigned_staff, "
            "completed_by, created_at FROM assistance_bookings",
            "DROP TABLE assistance_bookings",
            "ALTER TABLE assistance_bookings_new RENAME TO assistance_bookings",
            "CREATE INDEX assistance_day_idx ON assistance_bookings(service_date, status)",
            "CREATE INDEX assistance_ticket_idx ON assistance_bookings(ticket_reference, kind)",
            "CREATE INDEX accessibility_audits_station_idx "
            "ON accessibility_audits(station_code, status, expires_on)",
            "CREATE INDEX accessibility_outages_station_idx "
            "ON accessibility_outages(station_code, status, started_on)",
            "CREATE UNIQUE INDEX accessibility_outages_open_idx "
            "ON accessibility_outages(facility_id) WHERE status = 'open'",
        ),
    ),
    (
        41,
        (
            # Safety management: a hazard register scoped to a
            # station, a section or the whole network, scored
            # likelihood x severity before and after controls;
            # safety actions linked to hazards, incidents or
            # root-cause reviews; and risk assessments for
            # possessions and service changes, decided by a second
            # person against their residual risk. Scores and bands
            # are derived in the domain layer, never stored.
            """
            CREATE TABLE safety_hazards (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL, category TEXT NOT NULL CHECK (category IN
                    ('infrastructure', 'operations', 'rolling_stock', 'level_crossing',
                     'station', 'weather', 'human_factors', 'other')),
                scope TEXT NOT NULL CHECK (scope IN ('station', 'section', 'network')),
                station_code TEXT REFERENCES stations(code),
                section_id INTEGER REFERENCES sections(id),
                likelihood INTEGER NOT NULL CHECK (likelihood BETWEEN 1 AND 5),
                severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5),
                controls TEXT NOT NULL DEFAULT '',
                residual_likelihood INTEGER NOT NULL
                    CHECK (residual_likelihood BETWEEN 1 AND 5),
                residual_severity INTEGER NOT NULL
                    CHECK (residual_severity BETWEEN 1 AND 5),
                owner TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'mitigated', 'closed')),
                review_due_on TEXT NOT NULL, last_reviewed_on TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                closed_by TEXT, closed_at TEXT,
                CHECK ((scope = 'station') = (station_code IS NOT NULL)),
                CHECK ((scope = 'section') = (section_id IS NOT NULL)),
                CHECK ((status = 'closed') = (closed_at IS NOT NULL))
            )
            """,
            """
            CREATE TABLE safety_actions (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                hazard_id INTEGER REFERENCES safety_hazards(id),
                incident_id INTEGER REFERENCES incidents(id),
                review_id INTEGER REFERENCES incident_reviews(id),
                title TEXT NOT NULL, owner TEXT NOT NULL, due_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'done', 'cancelled')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                closed_by TEXT, closed_at TEXT,
                CHECK (hazard_id IS NOT NULL OR incident_id IS NOT NULL
                    OR review_id IS NOT NULL),
                CHECK ((status = 'open') = (closed_at IS NULL))
            )
            """,
            """
            CREATE TABLE safety_assessments (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL CHECK (kind IN ('possession', 'service_change')),
                possession_id INTEGER REFERENCES possessions(id),
                title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                controls TEXT NOT NULL DEFAULT '',
                residual_likelihood INTEGER NOT NULL
                    CHECK (residual_likelihood BETWEEN 1 AND 5),
                residual_severity INTEGER NOT NULL
                    CHECK (residual_severity BETWEEN 1 AND 5),
                status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN
                    ('draft', 'submitted', 'approved', 'refused')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                submitted_by TEXT, submitted_at TEXT,
                decided_by TEXT, decided_at TEXT, decision_note TEXT,
                CHECK ((kind = 'possession') = (possession_id IS NOT NULL)),
                CHECK ((status IN ('approved', 'refused')) = (decided_at IS NOT NULL))
            )
            """,
            """
            CREATE TABLE safety_assessment_hazards (
                assessment_id INTEGER NOT NULL
                    REFERENCES safety_assessments(id) ON DELETE CASCADE,
                hazard_id INTEGER NOT NULL REFERENCES safety_hazards(id),
                PRIMARY KEY (assessment_id, hazard_id)
            )
            """,
            "CREATE INDEX safety_hazards_status_idx "
            "ON safety_hazards(status, scope, review_due_on)",
            "CREATE INDEX safety_hazards_section_idx ON safety_hazards(section_id, status)",
            "CREATE INDEX safety_hazards_station_idx ON safety_hazards(station_code, status)",
            "CREATE INDEX safety_actions_due_idx ON safety_actions(status, due_on)",
            "CREATE INDEX safety_actions_hazard_idx ON safety_actions(hazard_id, status)",
            "CREATE INDEX safety_assessments_possession_idx "
            "ON safety_assessments(possession_id, status)",
        ),
    ),
)

"""Schema migrations from version 42 onward (append-only; see migrations.py)."""

from __future__ import annotations

CURRENT_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        42,
        (
            # Energy and fuel: traction-energy rates per power kind
            # (expected consumption per service-km, price and carbon
            # factor, seeded with stated defaults), cumulative meters
            # on sections or units with monotonic readings, depot fuel
            # stock as derived movements, and per-service consumption
            # priced and carbon-costed at record time. Units gain a
            # regenerative-braking flag so a regen credit can only be
            # claimed where the stock supports it.
            "ALTER TABLE stock_units ADD COLUMN regenerative INTEGER "
            "NOT NULL DEFAULT 0 CHECK (regenerative IN (0, 1))",
            """
            CREATE TABLE energy_rates (
                kind TEXT PRIMARY KEY CHECK (kind IN ('electric', 'diesel')),
                expected_milli_per_km INTEGER NOT NULL
                    CHECK (expected_milli_per_km BETWEEN 1 AND 1000000),
                price_cents_per_unit INTEGER NOT NULL
                    CHECK (price_cents_per_unit BETWEEN 0 AND 100000),
                carbon_grams_per_unit INTEGER NOT NULL
                    CHECK (carbon_grams_per_unit BETWEEN 0 AND 100000),
                updated_by TEXT NOT NULL, updated_at TEXT NOT NULL
            )
            """,
            "INSERT INTO energy_rates VALUES "
            "('electric', 12000, 18, 420, 'system', '2026-01-01T00:00:00+00:00')",
            "INSERT INTO energy_rates VALUES "
            "('diesel', 2500, 110, 2680, 'system', '2026-01-01T00:00:00+00:00')",
            """
            CREATE TABLE energy_meters (
                code TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN ('section', 'unit')),
                section_id INTEGER REFERENCES sections(id),
                unit_id INTEGER REFERENCES stock_units(id),
                installed_on TEXT NOT NULL, created_by TEXT NOT NULL,
                created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'retired')),
                CHECK ((kind = 'section') = (section_id IS NOT NULL)),
                CHECK ((kind = 'unit') = (unit_id IS NOT NULL))
            )
            """,
            "CREATE UNIQUE INDEX energy_meters_section_idx "
            "ON energy_meters(section_id) WHERE section_id IS NOT NULL AND status = 'active'",
            "CREATE UNIQUE INDEX energy_meters_unit_idx "
            "ON energy_meters(unit_id) WHERE unit_id IS NOT NULL AND status = 'active'",
            """
            CREATE TABLE energy_readings (
                id INTEGER PRIMARY KEY, meter_code TEXT NOT NULL
                    REFERENCES energy_meters(code), read_on TEXT NOT NULL,
                cumulative_milli_kwh INTEGER NOT NULL
                    CHECK (cumulative_milli_kwh BETWEEN 0 AND 1000000000000),
                regenerated_milli_kwh INTEGER NOT NULL DEFAULT 0
                    CHECK (regenerated_milli_kwh BETWEEN 0 AND 1000000000000),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (meter_code, read_on)
            )
            """,
            """
            CREATE TABLE fuel_depots (
                code TEXT PRIMARY KEY, station_code TEXT NOT NULL
                    REFERENCES stations(code), name TEXT NOT NULL,
                capacity_milli_litres INTEGER NOT NULL
                    CHECK (capacity_milli_litres BETWEEN 1 AND 100000000000),
                reorder_milli_litres INTEGER NOT NULL DEFAULT 0
                    CHECK (reorder_milli_litres BETWEEN 0 AND 100000000000),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'closed')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL, 
                CHECK (reorder_milli_litres <= capacity_milli_litres)
            )
            """,
            """
            CREATE TABLE fuel_movements (
                id INTEGER PRIMARY KEY, depot_code TEXT NOT NULL
                    REFERENCES fuel_depots(code),
                kind TEXT NOT NULL CHECK (kind IN ('delivery', 'issue')),
                unit_id INTEGER REFERENCES stock_units(id),
                quantity_milli_litres INTEGER NOT NULL
                    CHECK (quantity_milli_litres BETWEEN 1 AND 100000000000),
                unit_price_cents_per_litre INTEGER
                    CHECK (unit_price_cents_per_litre BETWEEN 0 AND 100000),
                cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
                moved_on TEXT NOT NULL, created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK ((kind = 'issue') = (unit_id IS NOT NULL)),
                CHECK ((kind = 'delivery') = (unit_price_cents_per_litre IS NOT NULL))
            )
            """,
            """
            CREATE TABLE energy_consumption (
                id INTEGER PRIMARY KEY, service_id INTEGER NOT NULL
                    REFERENCES services(id),
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                kind TEXT NOT NULL CHECK (kind IN ('electric', 'diesel')),
                quantity_milli INTEGER NOT NULL
                    CHECK (quantity_milli BETWEEN 1 AND 1000000000),
                regenerated_milli INTEGER NOT NULL DEFAULT 0
                    CHECK (regenerated_milli BETWEEN 0 AND 1000000000),
                distance_m INTEGER NOT NULL CHECK (distance_m > 0),
                expected_milli INTEGER NOT NULL CHECK (expected_milli > 0),
                cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
                carbon_grams INTEGER NOT NULL CHECK (carbon_grams >= 0),
                recorded_by TEXT NOT NULL, recorded_at TEXT NOT NULL,
                UNIQUE (service_id, unit_id),
                CHECK (regenerated_milli <= quantity_milli)
            )
            """,
            "CREATE INDEX energy_readings_meter_idx ON energy_readings(meter_code, read_on)",
            "CREATE INDEX fuel_movements_depot_idx ON fuel_movements(depot_code, moved_on, id)",
            "CREATE INDEX energy_consumption_service_idx ON energy_consumption(service_id)",
        ),
    ),
    (
        43,
        (
            # Customer complaints and service recovery: one complaint
            # per contact about a ticket, service, station or incident,
            # with severity SLA clocks frozen at intake, an assignee,
            # investigation notes, a resolution outcome (apology,
            # explanation, refund, loyalty voucher or a compensation
            # claim) and a root-cause tag for safety/incident review.
            """
            CREATE TABLE complaints (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                channel TEXT NOT NULL CHECK (channel IN (
                    'station', 'phone', 'email', 'online', 'onboard', 'letter')),
                category TEXT NOT NULL CHECK (category IN (
                    'delay', 'cancellation', 'crowding', 'cleanliness',
                    'staff', 'accessibility', 'ticketing', 'facilities',
                    'safety', 'other')),
                severity TEXT NOT NULL CHECK (severity IN (
                    'low', 'standard', 'high', 'critical')),
                status TEXT NOT NULL DEFAULT 'received' CHECK (status IN (
                    'received', 'triaged', 'investigating', 'resolved',
                    'closed', 'reopened')),
                complainant_name TEXT NOT NULL, complainant_contact TEXT NOT NULL,
                loyalty_member_code TEXT REFERENCES loyalty_members(code),
                ticket_reference TEXT, service_code TEXT, service_date TEXT,
                station_code TEXT REFERENCES stations(code),
                incident_id INTEGER REFERENCES incidents(id), summary TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                filed_on TEXT NOT NULL, filed_by TEXT NOT NULL,
                assigned_to TEXT, triaged_on TEXT,
                first_response_due_on TEXT NOT NULL, resolution_due_on TEXT NOT NULL,
                first_responded_on TEXT, escalated_on TEXT,
                escalation_level INTEGER NOT NULL DEFAULT 0
                    CHECK (escalation_level BETWEEN 0 AND 3),
                outcome TEXT CHECK (outcome IN (
                    'apology', 'explanation', 'refund', 'voucher',
                    'compensation')),
                outcome_amount_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (outcome_amount_cents >= 0),
                outcome_note TEXT NOT NULL DEFAULT '', voucher_reference TEXT,
                compensation_claim_id INTEGER REFERENCES compensation_claims(id),
                resolved_on TEXT, resolved_by TEXT,
                reopened_count INTEGER NOT NULL DEFAULT 0
                    CHECK (reopened_count >= 0),
                reopened_on TEXT, root_cause_category TEXT CHECK (root_cause_category IN (
                    'equipment', 'infrastructure', 'human_factors',
                    'process', 'external', 'undetermined')),
                root_cause TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                CHECK ((service_code IS NULL) = (service_date IS NULL)),
                CHECK ((status IN ('resolved', 'closed')) = (resolved_on IS NOT NULL))
            )
            """,
            """
            CREATE TABLE complaint_notes (
                id INTEGER PRIMARY KEY, complaint_id INTEGER NOT NULL
                    REFERENCES complaints(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN (
                    'investigation', 'response', 'internal')),
                author TEXT NOT NULL, note TEXT NOT NULL,
                noted_on TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX complaints_status_idx ON complaints(status, resolution_due_on)",
            "CREATE INDEX complaints_category_idx ON complaints(category, station_code, filed_on)",
            "CREATE INDEX complaints_contact_idx ON complaints(complainant_contact, filed_on)",
            "CREATE INDEX complaints_ticket_idx ON complaints(ticket_reference, status)",
            "CREATE INDEX complaint_notes_parent_idx ON complaint_notes(complaint_id, id)",
        ),
    ),
    (
        44,
        (
            # Revenue protection: inspection shifts worked by a
            # certified conductor onboard one service or at one
            # station, the ticket checks recorded on them (valid,
            # invalid or no ticket; warning, penalty notice or
            # prosecution), and validator/gate/handheld faults.
            # Penalty checks link the notice they issued, so appeal
            # outcomes feed repeat-offender and recovery reporting.
            """
            CREATE TABLE inspection_shifts (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                inspector_code TEXT NOT NULL REFERENCES crew_members(code),
                kind TEXT NOT NULL CHECK (kind IN ('onboard', 'station', 'gateline')),
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'active', 'completed', 'cancelled')),
                shift_date TEXT NOT NULL,
                starts_min INTEGER NOT NULL CHECK (starts_min BETWEEN 0 AND 1439),
                ends_min INTEGER NOT NULL CHECK (ends_min BETWEEN 1 AND 1440),
                service_id INTEGER REFERENCES services(id),
                station_code TEXT REFERENCES stations(code),
                planned_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                CHECK ((service_id IS NULL) != (station_code IS NULL)),
                CHECK ((kind = 'onboard') = (service_id IS NOT NULL)),
                CHECK (ends_min - starts_min BETWEEN 15 AND 720)
            )
            """,
            """
            CREATE TABLE ticket_inspections (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                shift_id INTEGER NOT NULL REFERENCES inspection_shifts(id),
                checked_on TEXT NOT NULL,
                station_code TEXT NOT NULL REFERENCES stations(code),
                passenger_name TEXT NOT NULL,
                result TEXT NOT NULL CHECK (result IN ('valid', 'invalid', 'no_ticket')),
                outcome TEXT NOT NULL CHECK (outcome IN (
                    'none', 'warning', 'penalty', 'prosecution')),
                reason TEXT CHECK (reason IN (
                    'no_ticket', 'invalid_ticket', 'expired_pass',
                    'wrong_class', 'overstay')),
                ticket_reference TEXT, pass_reference TEXT,
                penalty_reference TEXT REFERENCES penalty_notices(reference),
                prior_offences INTEGER NOT NULL DEFAULT 0
                    CHECK (prior_offences >= 0),
                detail TEXT NOT NULL DEFAULT '', recorded_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK ((result = 'valid') = (outcome = 'none')),
                CHECK ((result = 'valid') = (reason IS NULL)),
                CHECK ((outcome = 'penalty') = (penalty_reference IS NOT NULL))
            )
            """,
            """
            CREATE TABLE validator_faults (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                station_code TEXT NOT NULL REFERENCES stations(code),
                device_code TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('validator', 'gate', 'handheld')),
                fault TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'repaired')),
                reported_on TEXT NOT NULL, reported_by TEXT NOT NULL,
                shift_id INTEGER REFERENCES inspection_shifts(id),
                repaired_on TEXT, repaired_by TEXT,
                repair_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                CHECK ((status = 'repaired') = (repaired_on IS NOT NULL))
            )
            """,
            "CREATE INDEX inspection_shifts_inspector_idx "
            "ON inspection_shifts(inspector_code, shift_date, starts_min)",
            "CREATE INDEX inspection_shifts_service_idx ON inspection_shifts(service_id)",
            "CREATE INDEX ticket_inspections_shift_idx ON ticket_inspections(shift_id, id)",
            "CREATE INDEX ticket_inspections_passenger_idx "
            "ON ticket_inspections(passenger_name, checked_on)",
            "CREATE INDEX validator_faults_station_idx "
            "ON validator_faults(station_code, status, reported_on)",
        ),
    ),
    (
        45,
        (
            # Depot operations: depots at stations with roads/sidings
            # of stated length, one live stabling allocation per unit
            # (length capacity enforced in the domain), and shunt
            # moves between roads worked by a driver and a shunter.
            # Units gain a length so road capacity is physical, not a
            # vehicle count; existing units default to 20 m.
            "ALTER TABLE stock_units ADD COLUMN length_m INTEGER "
            "NOT NULL DEFAULT 20 CHECK (length_m BETWEEN 5 AND 400)",
            """
            CREATE TABLE depots (
                code TEXT PRIMARY KEY,
                station_code TEXT NOT NULL REFERENCES stations(code),
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'closed')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE depot_roads (
                id INTEGER PRIMARY KEY,
                depot_code TEXT NOT NULL REFERENCES depots(code),
                code TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN (
                    'stabling', 'maintenance', 'reception', 'wash', 'fuel')),
                length_m INTEGER NOT NULL CHECK (length_m BETWEEN 10 AND 5000),
                electrified INTEGER NOT NULL DEFAULT 0
                    CHECK (electrified IN (0, 1)),
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'closed')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (depot_code, code)
            )
            """,
            """
            CREATE TABLE stabling_allocations (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                road_id INTEGER NOT NULL REFERENCES depot_roads(id),
                status TEXT NOT NULL DEFAULT 'stabled'
                    CHECK (status IN ('stabled', 'departed')),
                starts_on TEXT NOT NULL,
                starts_min INTEGER NOT NULL CHECK (starts_min BETWEEN 0 AND 1439),
                planned_out_on TEXT,
                planned_out_min INTEGER CHECK (planned_out_min BETWEEN 0 AND 1439),
                departed_on TEXT,
                departed_min INTEGER CHECK (departed_min BETWEEN 0 AND 1439),
                arrival_service_id INTEGER REFERENCES services(id),
                departure_service_id INTEGER REFERENCES services(id),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((planned_out_on IS NULL) = (planned_out_min IS NULL)),
                CHECK ((status = 'departed') = (departed_on IS NOT NULL)),
                CHECK ((departed_on IS NULL) = (departed_min IS NULL))
            )
            """,
            "CREATE UNIQUE INDEX stabling_live_unit_idx "
            "ON stabling_allocations(unit_id) WHERE status = 'stabled'",
            """
            CREATE TABLE shunt_moves (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                depot_code TEXT NOT NULL REFERENCES depots(code),
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                from_road_id INTEGER NOT NULL REFERENCES depot_roads(id),
                to_road_id INTEGER NOT NULL REFERENCES depot_roads(id),
                move_date TEXT NOT NULL,
                starts_min INTEGER NOT NULL CHECK (starts_min BETWEEN 0 AND 1439),
                ends_min INTEGER NOT NULL CHECK (ends_min BETWEEN 1 AND 1440),
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'authorised', 'completed', 'cancelled')),
                driver_code TEXT NOT NULL REFERENCES crew_members(code),
                shunter_code TEXT NOT NULL REFERENCES crew_members(code),
                reason TEXT NOT NULL DEFAULT '',
                planned_by TEXT NOT NULL, authorised_by TEXT,
                completed_by TEXT, created_at TEXT NOT NULL,
                CHECK (from_road_id <> to_road_id),
                CHECK (driver_code <> shunter_code),
                CHECK (ends_min - starts_min BETWEEN 5 AND 240)
            )
            """,
            "CREATE INDEX depot_roads_depot_idx ON depot_roads(depot_code, status)",
            "CREATE INDEX stabling_road_idx ON stabling_allocations(road_id, status)",
            "CREATE INDEX shunt_moves_depot_idx ON shunt_moves(depot_code, move_date, status)",
            "CREATE INDEX shunt_moves_unit_idx ON shunt_moves(unit_id, move_date, status)",
        ),
    ),
    (
        46,
        (
            # Infrastructure asset register: track components,
            # signalling, points, crossings, structures and overhead
            # line equipment, each tied to exactly one section or
            # station, with a condition grade, an expected life from
            # installation or last renewal, a renewal cost estimate
            # and the inspection interval its kind is examined on.
            # Recorded inspections carry findings and severity; a
            # major or critical finding raises a work order that can
            # be planned into a possession, and poor condition can
            # impose an expiring speed restriction on the section.
            """
            CREATE TABLE infrastructure_assets (
                code TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN (
                    'rail', 'sleeper', 'ballast', 'signalling', 'points',
                    'level_crossing', 'bridge', 'tunnel', 'overhead_line')),
                name TEXT NOT NULL,
                section_id INTEGER REFERENCES sections(id),
                station_code TEXT REFERENCES stations(code),
                condition_grade TEXT NOT NULL DEFAULT 'fair' CHECK (
                    condition_grade IN ('good', 'fair', 'poor', 'critical')),
                installed_on TEXT NOT NULL,
                expected_life_years INTEGER NOT NULL
                    CHECK (expected_life_years BETWEEN 1 AND 150),
                last_renewed_on TEXT,
                renewal_cost_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (renewal_cost_cents >= 0),
                inspection_interval_days INTEGER NOT NULL
                    CHECK (inspection_interval_days BETWEEN 1 AND 3650),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'retired')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((section_id IS NULL) != (station_code IS NULL)),
                CHECK (last_renewed_on IS NULL OR last_renewed_on >= installed_on)
            )
            """,
            """
            CREATE TABLE asset_inspections (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                asset_code TEXT NOT NULL REFERENCES infrastructure_assets(code),
                inspected_on TEXT NOT NULL, inspector TEXT NOT NULL,
                condition_grade TEXT NOT NULL CHECK (
                    condition_grade IN ('good', 'fair', 'poor', 'critical')),
                severity TEXT NOT NULL DEFAULT 'none' CHECK (
                    severity IN ('none', 'minor', 'major', 'critical')),
                findings TEXT NOT NULL DEFAULT '',
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE asset_work_orders (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                asset_code TEXT NOT NULL REFERENCES infrastructure_assets(code),
                inspection_id INTEGER REFERENCES asset_inspections(id),
                title TEXT NOT NULL,
                severity TEXT NOT NULL CHECK (
                    severity IN ('minor', 'major', 'critical')),
                status TEXT NOT NULL DEFAULT 'open' CHECK (
                    status IN ('open', 'planned', 'completed', 'cancelled')),
                possession_id INTEGER REFERENCES possessions(id),
                hazard_reference TEXT REFERENCES safety_hazards(reference),
                due_on TEXT NOT NULL,
                estimated_cost_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (estimated_cost_cents >= 0),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                completed_on TEXT, completed_by TEXT,
                completion_note TEXT NOT NULL DEFAULT '',
                CHECK ((status = 'completed') = (completed_on IS NOT NULL)),
                CHECK (status <> 'planned' OR possession_id IS NOT NULL)
            )
            """,
            """
            CREATE TABLE speed_restrictions (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                asset_code TEXT NOT NULL REFERENCES infrastructure_assets(code),
                inspection_id INTEGER REFERENCES asset_inspections(id),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                limit_kmh INTEGER NOT NULL CHECK (limit_kmh BETWEEN 5 AND 350),
                reason TEXT NOT NULL,
                imposed_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'lifted')),
                imposed_by TEXT NOT NULL, created_at TEXT NOT NULL,
                lifted_by TEXT, lifted_on TEXT,
                lift_note TEXT NOT NULL DEFAULT '',
                CHECK (expires_on > imposed_on),
                CHECK ((status = 'lifted') = (lifted_on IS NOT NULL))
            )
            """,
            "CREATE INDEX assets_section_idx ON infrastructure_assets(section_id, status)",
            "CREATE INDEX assets_station_idx ON infrastructure_assets(station_code, status)",
            "CREATE INDEX asset_inspections_asset_idx "
            "ON asset_inspections(asset_code, inspected_on DESC, id DESC)",
            "CREATE INDEX asset_work_orders_asset_idx "
            "ON asset_work_orders(asset_code, status, due_on)",
            "CREATE INDEX asset_work_orders_possession_idx "
            "ON asset_work_orders(possession_id, status)",
            "CREATE INDEX speed_restrictions_section_idx "
            "ON speed_restrictions(section_id, status, expires_on)",
        ),
    ),
)

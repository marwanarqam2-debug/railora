"""Schema migrations from version 45 onward (append-only; see migrations.py)."""

from __future__ import annotations

NEWEST_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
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
    (
        47,
        (
            # Signalling and train protection: signals (colour-light,
            # semaphore, cab-signalling zones) on a section or at a
            # station, optionally linked to their signalling asset so
            # asset inspections drive the inspection clock; failure
            # modes with restoration; interlocking routes set between
            # two signals on one section for a dated window; degraded
            # working (pilotman on single track, single-line working
            # on multi-track) authorised by a second person; train
            # protection fitment per unit (none/AWS/TPWS/ETCS levels)
            # checked against the level signals on a route require;
            # and SPAD events tied to a signal, a service and, where
            # one was raised, its incident.
            """
            CREATE TABLE signals (
                code TEXT PRIMARY KEY, name TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('colour_light', 'semaphore', 'cab_zone')),
                section_id INTEGER REFERENCES sections(id),
                station_code TEXT REFERENCES stations(code),
                asset_code TEXT REFERENCES infrastructure_assets(code),
                direction TEXT NOT NULL DEFAULT 'bidirectional' CHECK (
                    direction IN ('up', 'down', 'bidirectional')),
                position_m INTEGER CHECK (position_m IS NULL OR position_m BETWEEN 0 AND 500000),
                aspects INTEGER NOT NULL DEFAULT 2 CHECK (aspects BETWEEN 1 AND 6),
                sighting_m INTEGER NOT NULL DEFAULT 0 CHECK (sighting_m BETWEEN 0 AND 5000),
                overlap_m INTEGER NOT NULL DEFAULT 0 CHECK (overlap_m BETWEEN 0 AND 2000),
                protection_level INTEGER NOT NULL DEFAULT 0
                    CHECK (protection_level BETWEEN 0 AND 3),
                installed_on TEXT NOT NULL, last_inspected_on TEXT,
                inspection_interval_days INTEGER NOT NULL DEFAULT 30
                    CHECK (inspection_interval_days BETWEEN 1 AND 3650),
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((section_id IS NULL) != (station_code IS NULL)),
                CHECK (position_m IS NULL OR section_id IS NOT NULL),
                CHECK (last_inspected_on IS NULL OR last_inspected_on >= installed_on)
            )
            """,
            """
            CREATE TABLE signal_failures (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                signal_code TEXT NOT NULL REFERENCES signals(code),
                mode TEXT NOT NULL CHECK (mode IN (
                    'dark', 'aspect_failure', 'intermittent',
                    'track_circuit', 'power', 'wrong_side')),
                severity TEXT NOT NULL CHECK (severity IN ('minor', 'major', 'critical')),
                description TEXT NOT NULL, reported_on TEXT NOT NULL,
                reported_min INTEGER NOT NULL CHECK (reported_min BETWEEN 0 AND 1439),
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'restored')),
                restored_on TEXT, restored_min INTEGER CHECK (
                    restored_min IS NULL OR restored_min BETWEEN 0 AND 1439),
                restore_note TEXT NOT NULL DEFAULT '', reported_by TEXT NOT NULL,
                restored_by TEXT, created_at TEXT NOT NULL,
                CHECK ((status = 'restored') = (restored_on IS NOT NULL)),
                CHECK (restored_on IS NULL OR restored_on >= reported_on)
            )
            """,
            """
            CREATE TABLE interlocking_routes (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                from_signal TEXT NOT NULL REFERENCES signals(code),
                to_signal TEXT NOT NULL REFERENCES signals(code),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                route_date TEXT NOT NULL, service_id INTEGER REFERENCES services(id),
                start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 2879),
                end_min INTEGER NOT NULL CHECK (end_min BETWEEN 0 AND 2879),
                status TEXT NOT NULL DEFAULT 'set'
                    CHECK (status IN ('set', 'released', 'cancelled')),
                set_by TEXT NOT NULL, released_by TEXT, created_at TEXT NOT NULL,
                CHECK (from_signal <> to_signal), CHECK (end_min > start_min)
            )
            """,
            """
            CREATE TABLE degraded_authorisations (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                section_id INTEGER NOT NULL REFERENCES sections(id),
                kind TEXT NOT NULL CHECK (kind IN ('pilotman', 'single_line')),
                auth_date TEXT NOT NULL, pilotman TEXT NOT NULL,
                start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 2879),
                end_min INTEGER NOT NULL CHECK (end_min BETWEEN 0 AND 2879),
                requested_by TEXT NOT NULL, authorised_by TEXT NOT NULL,
                failure_reference TEXT REFERENCES signal_failures(reference), reason TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK (
                    status IN ('active', 'completed', 'cancelled')),
                completed_end_min INTEGER CHECK (
                    completed_end_min IS NULL OR completed_end_min BETWEEN 0 AND 2879),
                CHECK (end_min > start_min), CHECK (requested_by <> authorised_by),
                CHECK (completed_end_min IS NULL OR completed_end_min > start_min)
            )
            """,
            """
            CREATE TABLE protection_fitments (
                unit_code TEXT PRIMARY KEY REFERENCES stock_units(code),
                system TEXT NOT NULL CHECK (system IN ('none', 'aws', 'tpws', 'etcs')),
                level INTEGER NOT NULL CHECK (level BETWEEN 0 AND 3),
                fitted_on TEXT NOT NULL, expires_on TEXT,
                fitted_by TEXT NOT NULL, updated_at TEXT NOT NULL,
                CHECK (expires_on IS NULL OR expires_on > fitted_on)
            )
            """,
            """
            CREATE TABLE spad_events (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                signal_code TEXT NOT NULL REFERENCES signals(code),
                service_id INTEGER NOT NULL REFERENCES services(id),
                incident_id INTEGER REFERENCES incidents(id),
                driver_code TEXT REFERENCES crew_members(code),
                occurred_on TEXT NOT NULL, description TEXT NOT NULL,
                occurred_min INTEGER NOT NULL CHECK (occurred_min BETWEEN 0 AND 1439),
                overshoot_m INTEGER NOT NULL DEFAULT 0 CHECK (overshoot_m BETWEEN 0 AND 10000),
                reported_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX signals_section_idx ON signals(section_id, status)",
            "CREATE INDEX signals_station_idx ON signals(station_code, status)",
            "CREATE INDEX signal_failures_signal_idx "
            "ON signal_failures(signal_code, status, reported_on)",
            "CREATE INDEX interlocking_routes_section_idx "
            "ON interlocking_routes(section_id, route_date, status)",
            "CREATE INDEX degraded_auth_section_idx "
            "ON degraded_authorisations(section_id, auth_date, status)",
            "CREATE INDEX spad_events_signal_idx ON spad_events(signal_code, occurred_on)",
            "CREATE INDEX spad_events_service_idx ON spad_events(service_id)",
        ),
    ),
    (
        48,
        (
            # Weather, adhesion and seasonal operations: forecast and
            # observed readings pinned to one station or one section,
            # each phenomenon carrying the measurement that defines it
            # (gust for wind, visibility for fog, adhesion risk for
            # leaf-fall, temperature for heat and ice, precipitation
            # for rain and flood); weather speed restrictions and
            # flood closures imposed on a section from a reading,
            # optionally linked to the disruption declared and the
            # possession proposed for the closure; adhesion treatment
            # runs (sanding, railhead treatment, de-icing, snow and
            # leaf clearing) worked by a powered unit and a driver;
            # and seasonal plans (leaf-fall, winter, heat, flood)
            # with measured activation thresholds, a timetable
            # response, a readiness checklist and dated activations
            # triggered by a qualifying reading or authorised by hand.
            """
            CREATE TABLE weather_readings (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL CHECK (kind IN ('forecast', 'observed')),
                phenomenon TEXT NOT NULL CHECK (phenomenon IN (
                    'wind', 'rain', 'snow', 'ice', 'heat', 'fog',
                    'leaf_fall', 'flood')),
                severity TEXT NOT NULL CHECK (
                    severity IN ('minor', 'major', 'critical')),
                station_code TEXT REFERENCES stations(code),
                section_id INTEGER REFERENCES sections(id),
                valid_on TEXT NOT NULL,
                start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 1439),
                end_min INTEGER NOT NULL CHECK (end_min BETWEEN 1 AND 2879),
                temp_tenths_c INTEGER CHECK (
                    temp_tenths_c IS NULL OR temp_tenths_c BETWEEN -600 AND 600),
                wind_kmh INTEGER CHECK (
                    wind_kmh IS NULL OR wind_kmh BETWEEN 0 AND 300),
                gust_kmh INTEGER CHECK (
                    gust_kmh IS NULL OR gust_kmh BETWEEN 0 AND 350),
                precip_tenths_mm INTEGER CHECK (
                    precip_tenths_mm IS NULL
                    OR precip_tenths_mm BETWEEN 0 AND 20000),
                snow_cm INTEGER CHECK (
                    snow_cm IS NULL OR snow_cm BETWEEN 0 AND 500),
                visibility_m INTEGER CHECK (
                    visibility_m IS NULL OR visibility_m BETWEEN 0 AND 100000),
                adhesion_risk INTEGER CHECK (
                    adhesion_risk IS NULL OR adhesion_risk BETWEEN 0 AND 100),
                source TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active' CHECK (
                    status IN ('active', 'superseded', 'withdrawn')),
                supersedes_id INTEGER REFERENCES weather_readings(id),
                recorded_by TEXT NOT NULL, withdrawn_by TEXT,
                withdraw_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                CHECK ((section_id IS NULL) != (station_code IS NULL)),
                CHECK (end_min > start_min),
                CHECK (gust_kmh IS NULL OR wind_kmh IS NULL
                    OR gust_kmh >= wind_kmh),
                CHECK ((status = 'withdrawn') = (withdrawn_by IS NOT NULL))
            )
            """,
            """
            CREATE TABLE weather_restrictions (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                reading_id INTEGER NOT NULL REFERENCES weather_readings(id),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                kind TEXT NOT NULL CHECK (kind IN ('restriction', 'closure')),
                limit_kmh INTEGER CHECK (
                    limit_kmh IS NULL OR limit_kmh BETWEEN 5 AND 350),
                reason TEXT NOT NULL,
                imposed_on TEXT NOT NULL,
                imposed_min INTEGER NOT NULL CHECK (
                    imposed_min BETWEEN 0 AND 1439),
                expires_on TEXT NOT NULL,
                expires_min INTEGER NOT NULL CHECK (
                    expires_min BETWEEN 0 AND 2879),
                status TEXT NOT NULL DEFAULT 'active' CHECK (
                    status IN ('active', 'lifted')),
                imposed_by TEXT NOT NULL, lifted_by TEXT, lifted_on TEXT,
                lifted_min INTEGER CHECK (
                    lifted_min IS NULL OR lifted_min BETWEEN 0 AND 1439),
                lift_note TEXT NOT NULL DEFAULT '',
                disruption_id INTEGER REFERENCES disruptions(id),
                possession_id INTEGER REFERENCES possessions(id),
                created_at TEXT NOT NULL,
                CHECK ((kind = 'closure') = (limit_kmh IS NULL)),
                CHECK (expires_on > imposed_on
                    OR (expires_on = imposed_on AND expires_min > imposed_min)),
                CHECK ((status = 'lifted') = (lifted_on IS NOT NULL)),
                CHECK ((lifted_on IS NULL) = (lifted_min IS NULL))
            )
            """,
            """
            CREATE TABLE treatment_runs (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL CHECK (kind IN (
                    'sanding', 'railhead_treatment', 'de_icing',
                    'snow_clearing', 'leaf_clearing')),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                reading_id INTEGER REFERENCES weather_readings(id),
                run_on TEXT NOT NULL,
                start_min INTEGER NOT NULL CHECK (start_min BETWEEN 0 AND 1439),
                end_min INTEGER NOT NULL CHECK (end_min BETWEEN 1 AND 2879),
                unit_code TEXT NOT NULL REFERENCES stock_units(code),
                driver_code TEXT NOT NULL REFERENCES crew_members(code),
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'authorised', 'completed', 'cancelled')),
                planned_by TEXT NOT NULL, authorised_by TEXT,
                completed_by TEXT,
                completed_end_min INTEGER CHECK (
                    completed_end_min IS NULL
                    OR completed_end_min BETWEEN 1 AND 2879),
                sand_kg INTEGER NOT NULL DEFAULT 0
                    CHECK (sand_kg BETWEEN 0 AND 100000),
                note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                CHECK (end_min - start_min BETWEEN 15 AND 720),
                CHECK (status NOT IN ('authorised', 'completed')
                    OR authorised_by IS NOT NULL),
                CHECK ((status = 'completed') = (completed_by IS NOT NULL)),
                CHECK ((completed_by IS NULL) = (completed_end_min IS NULL))
            )
            """,
            """
            CREATE TABLE seasonal_plans (
                code TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN (
                    'leaf_fall', 'winter', 'heat', 'flood')),
                name TEXT NOT NULL,
                valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft' CHECK (
                    status IN ('draft', 'active', 'retired')),
                trigger_phenomenon TEXT NOT NULL CHECK (trigger_phenomenon IN (
                    'wind', 'rain', 'snow', 'ice', 'heat', 'fog',
                    'leaf_fall', 'flood')),
                trigger_severity TEXT NOT NULL DEFAULT 'major' CHECK (
                    trigger_severity IN ('minor', 'major', 'critical')),
                adhesion_risk_at_least INTEGER CHECK (
                    adhesion_risk_at_least IS NULL
                    OR adhesion_risk_at_least BETWEEN 0 AND 100),
                temp_at_least_tenths INTEGER CHECK (
                    temp_at_least_tenths IS NULL
                    OR temp_at_least_tenths BETWEEN -600 AND 600),
                temp_at_most_tenths INTEGER CHECK (
                    temp_at_most_tenths IS NULL
                    OR temp_at_most_tenths BETWEEN -600 AND 600),
                gust_at_least_kmh INTEGER CHECK (
                    gust_at_least_kmh IS NULL
                    OR gust_at_least_kmh BETWEEN 0 AND 350),
                precip_at_least_tenths_mm INTEGER CHECK (
                    precip_at_least_tenths_mm IS NULL
                    OR precip_at_least_tenths_mm BETWEEN 0 AND 20000),
                speed_cap_kmh INTEGER CHECK (
                    speed_cap_kmh IS NULL OR speed_cap_kmh BETWEEN 5 AND 350),
                extra_minutes_per_leg INTEGER NOT NULL DEFAULT 0
                    CHECK (extra_minutes_per_leg BETWEEN 0 AND 120),
                treatment_interval_days INTEGER CHECK (
                    treatment_interval_days IS NULL
                    OR treatment_interval_days BETWEEN 1 AND 90),
                created_by TEXT NOT NULL, approved_by TEXT,
                created_at TEXT NOT NULL,
                CHECK (valid_to >= valid_from),
                CHECK (adhesion_risk_at_least IS NOT NULL
                    OR temp_at_least_tenths IS NOT NULL
                    OR temp_at_most_tenths IS NOT NULL
                    OR gust_at_least_kmh IS NOT NULL
                    OR precip_at_least_tenths_mm IS NOT NULL),
                CHECK (speed_cap_kmh IS NOT NULL
                    OR extra_minutes_per_leg > 0
                    OR treatment_interval_days IS NOT NULL)
            )
            """,
            """
            CREATE TABLE seasonal_checklist_items (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                plan_code TEXT NOT NULL REFERENCES seasonal_plans(code),
                title TEXT NOT NULL, owner TEXT NOT NULL,
                due_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK (
                    status IN ('open', 'done', 'waived')),
                completed_by TEXT, completed_on TEXT,
                note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((status = 'open') = (completed_on IS NULL)),
                CHECK ((completed_on IS NULL) = (completed_by IS NULL))
            )
            """,
            """
            CREATE TABLE seasonal_activations (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                plan_code TEXT NOT NULL REFERENCES seasonal_plans(code),
                reading_id INTEGER REFERENCES weather_readings(id),
                status TEXT NOT NULL DEFAULT 'active' CHECK (
                    status IN ('active', 'ended')),
                activated_on TEXT NOT NULL,
                activated_min INTEGER NOT NULL CHECK (
                    activated_min BETWEEN 0 AND 1439),
                ended_on TEXT,
                ended_min INTEGER CHECK (
                    ended_min IS NULL OR ended_min BETWEEN 0 AND 1439),
                activated_by TEXT NOT NULL, authorised_by TEXT,
                ended_by TEXT, reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                CHECK ((status = 'ended') = (ended_on IS NOT NULL)),
                CHECK ((ended_on IS NULL) = (ended_min IS NULL)),
                CHECK (ended_on IS NULL OR ended_on > activated_on
                    OR (ended_on = activated_on AND ended_min > activated_min))
            )
            """,
            "CREATE INDEX weather_readings_place_idx "
            "ON weather_readings(section_id, station_code, valid_on, status)",
            "CREATE INDEX weather_readings_phenomenon_idx "
            "ON weather_readings(phenomenon, valid_on, status)",
            "CREATE INDEX weather_restrictions_section_idx "
            "ON weather_restrictions(section_id, status, imposed_on)",
            "CREATE INDEX weather_restrictions_reading_idx "
            "ON weather_restrictions(reading_id, status)",
            "CREATE INDEX treatment_runs_section_idx "
            "ON treatment_runs(section_id, run_on, status)",
            "CREATE INDEX treatment_runs_unit_idx "
            "ON treatment_runs(unit_code, run_on, status)",
            "CREATE INDEX seasonal_checklist_plan_idx "
            "ON seasonal_checklist_items(plan_code, status, due_on)",
            "CREATE INDEX seasonal_activations_plan_idx "
            "ON seasonal_activations(plan_code, status, activated_on)",
        ),
    ),
)

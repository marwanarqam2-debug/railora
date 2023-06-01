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
)

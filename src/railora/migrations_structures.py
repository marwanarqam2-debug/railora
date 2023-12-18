"""Schema migration 55: tunnels, bridges and structures.

Append-only; see migrations.py. One migration carries the round
because the registers only make sense together: the structure itself
on its section, the inspection regimes that examine it, the defects
those examinations grade, the remedial works and possessions that
answer them, the life-safety systems inside a tunnel, the bridge
strikes and flood watches that threaten from outside, and the
restrictions that slow or bar trains until the structure is sound.
Cross-links stay foreign keys into the asset, inspection, incident,
crossing, weather and possession tables rather than copied text, so
the health index joins the truth instead of restating it. Stock
units gain axle load, gauge and height here because a structure's
limits are only enforceable against a formation that states them;
zero means unstated and is judged as such, never guessed.
"""

from __future__ import annotations

STRUCTURE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        55,
        (
            # A formation can only be judged against a structure
            # limit it states: axle load in tenths of a tonne,
            # track gauge and vehicle height in millimetres.
            "ALTER TABLE stock_units ADD COLUMN axle_load_tenths_t "
            "INTEGER NOT NULL DEFAULT 0 CHECK (axle_load_tenths_t BETWEEN 0 AND 400)",
            "ALTER TABLE stock_units ADD COLUMN gauge_mm "
            "INTEGER NOT NULL DEFAULT 1435 CHECK (gauge_mm BETWEEN 600 AND 3000)",
            "ALTER TABLE stock_units ADD COLUMN height_mm "
            "INTEGER NOT NULL DEFAULT 0 CHECK (height_mm BETWEEN 0 AND 6000)",
            # The structure register. Dimensions are integer metres
            # and millimetres, never floats: clearance and gauge
            # arguments are settled in millimetres on the day.
            # Kind-specific shape is checked here as well as in the
            # domain, so a culvert cannot quietly acquire a span it
            # does not have through any other writer.
            """
            CREATE TABLE structures (
                code TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN (
                    'tunnel', 'bridge', 'viaduct', 'culvert', 'retaining_wall')),
                name TEXT NOT NULL,
                section_id INTEGER NOT NULL REFERENCES sections(id),
                asset_code TEXT REFERENCES infrastructure_assets(code),
                chainage_m INTEGER NOT NULL CHECK (chainage_m BETWEEN 0 AND 500000),
                length_m INTEGER NOT NULL CHECK (length_m BETWEEN 1 AND 100000),
                span_m INTEGER CHECK (span_m BETWEEN 1 AND 10000),
                height_m INTEGER CHECK (height_m BETWEEN 1 AND 1000),
                clearance_mm INTEGER CHECK (clearance_mm BETWEEN 2000 AND 10000),
                width_mm INTEGER CHECK (width_mm BETWEEN 1000 AND 30000),
                max_axle_tenths_t INTEGER NOT NULL
                    CHECK (max_axle_tenths_t BETWEEN 50 AND 400),
                gauge_mm INTEGER NOT NULL DEFAULT 1435
                    CHECK (gauge_mm BETWEEN 600 AND 3000),
                built_on TEXT, condition_grade TEXT NOT NULL DEFAULT 'fair'
                    CHECK (condition_grade IN ('good', 'fair', 'poor', 'critical')),
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN (
                    'active', 'restricted', 'closed', 'retired')),
                watercourse TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (kind NOT IN ('bridge', 'viaduct') OR span_m IS NOT NULL),
                CHECK (kind <> 'retaining_wall' OR height_m IS NOT NULL),
                CHECK (kind NOT IN ('tunnel', 'bridge', 'viaduct')
                    OR clearance_mm IS NOT NULL)
            )
            """,
            # Inspection regimes: principal examinations on the long
            # cycle, detailed on the medium, general exams between.
            # The next due date is derived from regime and date in
            # code, never stored, so retuning a cycle re-judges the
            # whole register consistently.
            """
            CREATE TABLE structure_inspections (
                reference TEXT NOT NULL UNIQUE, id INTEGER PRIMARY KEY,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                regime TEXT NOT NULL CHECK (regime IN (
                    'principal', 'detailed', 'general')),
                inspected_on TEXT NOT NULL, inspector TEXT NOT NULL,
                condition_grade TEXT NOT NULL CHECK (condition_grade IN (
                    'good', 'fair', 'poor', 'critical')),
                severity TEXT NOT NULL DEFAULT 'none' CHECK (severity IN (
                    'none', 'minor', 'major', 'critical')),
                findings TEXT NOT NULL DEFAULT '',
                asset_inspection_id INTEGER REFERENCES asset_inspections(id),
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (severity = 'none' OR findings <> '')
            )
            """,
            # Defects graded 1 (sound) to 5 (failed): the grade sets
            # the remedial clock in code. A defect may be raised by
            # an inspection, a strike or a watch, and closes only
            # with a date and a name.
            """
            CREATE TABLE structure_defects (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                inspection_id INTEGER REFERENCES structure_inspections(id),
                category TEXT NOT NULL CHECK (category IN (
                    'cracking', 'corrosion', 'scour', 'deformation',
                    'leakage', 'spalling', 'vegetation', 'drainage', 'other')),
                grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 5),
                description TEXT NOT NULL, reported_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                    'open', 'monitoring', 'remedial_planned', 'closed')),
                remedial_due_on TEXT NOT NULL,
                possession_id INTEGER REFERENCES possessions(id),
                closed_on TEXT, closed_by TEXT, close_note TEXT NOT NULL DEFAULT '',
                reported_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((status = 'closed') = (closed_on IS NOT NULL)),
                CHECK (closed_on IS NULL OR closed_on >= reported_on),
                CHECK (remedial_due_on >= reported_on)
            )
            """,
            # Remedial works: planned against a defect or preventive
            # in their own right, priced in cents, and tied to the
            # possession that gives them the line where one is needed.
            """
            CREATE TABLE structure_works (
                reference TEXT NOT NULL UNIQUE, id INTEGER PRIMARY KEY,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                defect_id INTEGER REFERENCES structure_defects(id),
                kind TEXT NOT NULL CHECK (kind IN (
                    'remedial', 'preventive', 'renewal', 'emergency')),
                title TEXT NOT NULL, planned_on TEXT NOT NULL,
                possession_id INTEGER REFERENCES possessions(id),
                estimated_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (estimated_cents BETWEEN 0 AND 100000000000),
                actual_cents INTEGER CHECK (
                    actual_cents BETWEEN 0 AND 100000000000),
                contractor TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'approved', 'in_progress', 'completed', 'cancelled')),
                completed_on TEXT, approved_by TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((status = 'completed') = (completed_on IS NOT NULL)),
                CHECK (completed_on IS NULL OR completed_on >= planned_on)
            )
            """,
            # Tunnel life-safety systems: ventilation, lighting, fire
            # detection and suppression, evacuation cross-passages,
            # communications and drainage. Each carries its own test
            # clock; a cross-passage states its spacing because the
            # evacuation arithmetic depends on it.
            """
            CREATE TABLE tunnel_systems (
                id INTEGER PRIMARY KEY,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                system TEXT NOT NULL CHECK (system IN (
                    'ventilation', 'lighting', 'fire_detection',
                    'fire_suppression', 'cross_passage', 'communications',
                    'drainage')),
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'operational' CHECK (status IN (
                    'operational', 'degraded', 'failed', 'offline')),
                installed_on TEXT NOT NULL, last_tested_on TEXT,
                test_interval_days INTEGER NOT NULL
                    CHECK (test_interval_days BETWEEN 1 AND 3650),
                spacing_m INTEGER CHECK (spacing_m BETWEEN 10 AND 5000),
                capacity_note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (structure_code, system, name),
                CHECK ((system = 'cross_passage') = (spacing_m IS NOT NULL))
            )
            """,
            # System tests: the evidence behind a system's status.
            # A failed or degraded test must say what was found; the
            # measured value is kept with its unit so a ventilation
            # airflow and a lighting lux level share one shape.
            """
            CREATE TABLE tunnel_system_tests (
                reference TEXT NOT NULL UNIQUE, id INTEGER PRIMARY KEY,
                system_id INTEGER NOT NULL REFERENCES tunnel_systems(id),
                tested_on TEXT NOT NULL, tester TEXT NOT NULL,
                result TEXT NOT NULL CHECK (result IN ('pass', 'degraded', 'fail')),
                measured_value INTEGER CHECK (
                    measured_value BETWEEN 0 AND 100000000),
                measured_unit TEXT NOT NULL DEFAULT '',
                findings TEXT NOT NULL DEFAULT '',
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (result = 'pass' OR findings <> ''),
                CHECK ((measured_value IS NULL) = (measured_unit = ''))
            )
            """,
            # Bridge strikes: a road vehicle meeting the structure.
            # The clearance on the day is frozen onto the record so a
            # later re-measurement cannot rewrite how tight it was.
            """
            CREATE TABLE bridge_strikes (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                occurred_on TEXT NOT NULL,
                occurred_min INTEGER NOT NULL CHECK (occurred_min BETWEEN 0 AND 1439),
                vehicle_kind TEXT NOT NULL CHECK (vehicle_kind IN (
                    'lorry', 'bus', 'car', 'plant', 'other')),
                vehicle_height_mm INTEGER NOT NULL
                    CHECK (vehicle_height_mm BETWEEN 1000 AND 10000),
                clearance_mm INTEGER NOT NULL CHECK (clearance_mm BETWEEN 2000 AND 10000),
                damage TEXT NOT NULL CHECK (damage IN (
                    'none', 'minor', 'major', 'critical')),
                incident_id INTEGER REFERENCES incidents(id),
                crossing_code TEXT REFERENCES level_crossings(code),
                road_closed INTEGER NOT NULL DEFAULT 0 CHECK (road_closed IN (0, 1)),
                delay_min INTEGER NOT NULL DEFAULT 0 CHECK (delay_min BETWEEN 0 AND 10000),
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                    'open', 'investigating', 'closed')),
                description TEXT NOT NULL DEFAULT '',
                reported_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (damage = 'none' OR description <> '')
            )
            """,
            # Scour and flood watches: a structure over water watched
            # against a stated river level, usually under a weather
            # reading, until stood down by name.
            """
            CREATE TABLE structure_watches (
                reference TEXT NOT NULL UNIQUE, id INTEGER PRIMARY KEY,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                kind TEXT NOT NULL CHECK (kind IN (
                    'scour', 'flood', 'ice', 'wind', 'heat')),
                level TEXT NOT NULL CHECK (level IN (
                    'normal', 'watch', 'warning', 'alarm')),
                starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
                weather_reading_id INTEGER REFERENCES weather_readings(id),
                river_level_mm INTEGER CHECK (river_level_mm BETWEEN 0 AND 50000),
                threshold_mm INTEGER CHECK (threshold_mm BETWEEN 0 AND 50000),
                action TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN (
                    'active', 'stood_down')),
                stood_down_on TEXT, stood_down_by TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (ends_on >= starts_on),
                CHECK ((status = 'stood_down') = (stood_down_on IS NOT NULL)),
                CHECK (kind NOT IN ('scour', 'flood')
                    OR (river_level_mm IS NOT NULL AND threshold_mm IS NOT NULL))
            )
            """,
            # Structural restrictions: the enforceable consequence.
            # Speed, axle-load, gauge/height or outright closure on
            # the structure's section for a stated window, lifted
            # early only by a second person.
            """
            CREATE TABLE structure_restrictions (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                structure_code TEXT NOT NULL REFERENCES structures(code),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                kind TEXT NOT NULL CHECK (kind IN (
                    'speed', 'axle_load', 'gauge', 'closure')),
                limit_kmh INTEGER CHECK (limit_kmh BETWEEN 5 AND 350),
                max_axle_tenths_t INTEGER CHECK (
                    max_axle_tenths_t BETWEEN 50 AND 400),
                max_height_mm INTEGER CHECK (max_height_mm BETWEEN 2000 AND 10000),
                reason TEXT NOT NULL,
                defect_id INTEGER REFERENCES structure_defects(id),
                imposed_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN (
                    'active', 'lifted')),
                imposed_by TEXT NOT NULL, lifted_by TEXT, lifted_on TEXT,
                lift_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                CHECK (expires_on > imposed_on),
                CHECK ((status = 'lifted') = (lifted_on IS NOT NULL)),
                CHECK ((kind = 'speed') = (limit_kmh IS NOT NULL)),
                CHECK ((kind = 'axle_load') = (max_axle_tenths_t IS NOT NULL)),
                CHECK ((kind = 'gauge') = (max_height_mm IS NOT NULL))
            )
            """,
            "CREATE INDEX structures_section_idx ON structures(section_id, status, chainage_m)",
            "CREATE INDEX structures_asset_idx ON structures(asset_code)",
            "CREATE INDEX structure_inspections_structure_idx "
            "ON structure_inspections(structure_code, regime, inspected_on DESC)",
            "CREATE INDEX structure_defects_structure_idx "
            "ON structure_defects(structure_code, status, grade)",
            "CREATE INDEX structure_defects_due_idx ON structure_defects(status, remedial_due_on)",
            "CREATE INDEX structure_works_structure_idx "
            "ON structure_works(structure_code, status, planned_on)",
            "CREATE INDEX structure_works_possession_idx ON structure_works(possession_id, status)",
            "CREATE INDEX tunnel_systems_structure_idx ON tunnel_systems(structure_code, status)",
            "CREATE INDEX tunnel_system_tests_system_idx "
            "ON tunnel_system_tests(system_id, tested_on DESC)",
            "CREATE INDEX bridge_strikes_structure_idx "
            "ON bridge_strikes(structure_code, status, occurred_on)",
            "CREATE INDEX structure_watches_structure_idx "
            "ON structure_watches(structure_code, status, ends_on)",
            "CREATE INDEX structure_restrictions_section_idx "
            "ON structure_restrictions(section_id, status, expires_on)",
            "CREATE INDEX structure_restrictions_structure_idx "
            "ON structure_restrictions(structure_code, status)",
        ),
    ),
)

"""Schema migration 56: electrification and traction power.

Append-only; see migrations.py. One migration carries the round
because the registers only make sense together: feeder stations
supply electrical sections laid over track sections, isolation
permits make those sections safe to work on under a possession,
power events record what tripped, dewired or went dark, and
pantograph inspections judge the collector that draws the current.
Stock units gain collector kind, supply voltage, current limit and
rated power here because compatibility and capacity are only
enforceable against a formation that states them; zero and ``none``
mean unstated and are judged as such, never guessed. Cross-links
stay foreign keys into the section, asset, possession, incident,
disruption and stock tables rather than copied text, so reports
join the truth instead of restating it.
"""

from __future__ import annotations

POWER_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        56,
        (
            # How a unit collects current and how much it may draw.
            # An electric unit that states none of this cannot be
            # judged compatible with any electrical section.
            "ALTER TABLE stock_units ADD COLUMN collector_kind TEXT NOT NULL "
            "DEFAULT 'none' CHECK (collector_kind IN "
            "('none', 'pantograph', 'third_rail_shoe', 'dual'))",
            "ALTER TABLE stock_units ADD COLUMN supply_voltage_v INTEGER NOT NULL "
            "DEFAULT 0 CHECK (supply_voltage_v BETWEEN 0 AND 50000)",
            "ALTER TABLE stock_units ADD COLUMN max_current_a INTEGER NOT NULL "
            "DEFAULT 0 CHECK (max_current_a BETWEEN 0 AND 10000)",
            "ALTER TABLE stock_units ADD COLUMN rated_power_kw INTEGER NOT NULL "
            "DEFAULT 0 CHECK (rated_power_kw BETWEEN 0 AND 20000)",
            # Feeder stations: the grid connection. Firm capacity is
            # what remains with the largest transformer out of
            # service (N-1); demand is judged against both figures.
            """
            CREATE TABLE feeder_stations (
                code TEXT PRIMARY KEY, name TEXT NOT NULL,
                station_code TEXT NOT NULL REFERENCES stations(code),
                supply_voltage_v INTEGER NOT NULL
                    CHECK (supply_voltage_v BETWEEN 100 AND 50000),
                capacity_kw INTEGER NOT NULL
                    CHECK (capacity_kw BETWEEN 1 AND 500000),
                firm_capacity_kw INTEGER NOT NULL
                    CHECK (firm_capacity_kw BETWEEN 0 AND 500000),
                condition_grade TEXT NOT NULL DEFAULT 'fair' CHECK (
                    condition_grade IN ('good', 'fair', 'poor', 'critical')),
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN (
                    'active', 'degraded', 'offline', 'retired')),
                commissioned_on TEXT,
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (firm_capacity_kw <= capacity_kw)
            )
            """,
            # Electrical sections over track sections. A neutral
            # section is the dead gap between two supplies: no
            # feeder, no voltage, no current, by construction.
            # Contact height is the overhead wire height a
            # pantograph must reach and a structure must clear.
            """
            CREATE TABLE electrical_sections (
                code TEXT PRIMARY KEY, name TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN (
                    'overhead', 'third_rail', 'neutral')),
                section_id INTEGER NOT NULL REFERENCES sections(id),
                feeder_code TEXT REFERENCES feeder_stations(code),
                asset_code TEXT REFERENCES infrastructure_assets(code),
                start_chainage_m INTEGER NOT NULL
                    CHECK (start_chainage_m BETWEEN 0 AND 500000),
                end_chainage_m INTEGER NOT NULL
                    CHECK (end_chainage_m BETWEEN 1 AND 500000),
                voltage_v INTEGER NOT NULL CHECK (voltage_v BETWEEN 0 AND 50000),
                max_current_a INTEGER NOT NULL
                    CHECK (max_current_a BETWEEN 0 AND 20000),
                contact_height_mm INTEGER
                    CHECK (contact_height_mm BETWEEN 3000 AND 8000),
                condition_grade TEXT NOT NULL DEFAULT 'fair' CHECK (
                    condition_grade IN ('good', 'fair', 'poor', 'critical')),
                status TEXT NOT NULL DEFAULT 'energised' CHECK (status IN (
                    'energised', 'degraded', 'isolated', 'retired')),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (end_chainage_m > start_chainage_m),
                CHECK ((kind = 'neutral') = (feeder_code IS NULL)),
                CHECK ((kind = 'neutral') = (voltage_v = 0)),
                CHECK ((kind = 'neutral') = (max_current_a = 0)),
                CHECK ((kind = 'overhead') = (contact_height_mm IS NOT NULL))
            )
            """,
            # Isolation and earthing permits: the paper that makes
            # an electrical section safe under a possession. Earth
            # points are mandatory before a permit can go active;
            # approval and surrender are second-person acts judged
            # in the domain, where the actors are known.
            """
            CREATE TABLE isolation_permits (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                electrical_code TEXT NOT NULL
                    REFERENCES electrical_sections(code),
                possession_id INTEGER NOT NULL REFERENCES possessions(id),
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'requested' CHECK (status IN (
                    'requested', 'approved', 'active', 'surrendered',
                    'cancelled')),
                requested_by TEXT NOT NULL, approved_by TEXT,
                activated_by TEXT, surrendered_by TEXT,
                earth_points INTEGER NOT NULL DEFAULT 0
                    CHECK (earth_points BETWEEN 0 AND 100),
                isolated_on TEXT, isolated_min INTEGER
                    CHECK (isolated_min BETWEEN 0 AND 1439),
                surrendered_on TEXT, surrendered_min INTEGER
                    CHECK (surrendered_min BETWEEN 0 AND 1439),
                created_at TEXT NOT NULL,
                CHECK (status NOT IN ('active', 'surrendered')
                    OR earth_points >= 1),
                CHECK ((status = 'surrendered')
                    = (surrendered_on IS NOT NULL)),
                CHECK ((isolated_on IS NULL) = (isolated_min IS NULL)),
                CHECK ((surrendered_on IS NULL)
                    = (surrendered_min IS NULL))
            )
            """,
            # Power events: dewirement, trips, outages and the
            # damage that causes them, linked to the incident or
            # disruption they produced where one was declared.
            """
            CREATE TABLE power_events (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                electrical_code TEXT NOT NULL
                    REFERENCES electrical_sections(code),
                kind TEXT NOT NULL CHECK (kind IN (
                    'dewirement', 'trip', 'outage', 'arc_flash',
                    'insulator_failure', 'shoe_damage')),
                occurred_on TEXT NOT NULL,
                occurred_min INTEGER NOT NULL
                    CHECK (occurred_min BETWEEN 0 AND 1439),
                severity TEXT NOT NULL CHECK (severity IN (
                    'minor', 'major', 'critical')),
                delay_min INTEGER NOT NULL DEFAULT 0
                    CHECK (delay_min BETWEEN 0 AND 10000),
                incident_id INTEGER REFERENCES incidents(id),
                disruption_id INTEGER REFERENCES disruptions(id),
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                    'open', 'investigating', 'restored', 'closed')),
                restored_on TEXT, restored_min INTEGER
                    CHECK (restored_min BETWEEN 0 AND 1439),
                reported_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((status IN ('restored', 'closed'))
                    = (restored_on IS NOT NULL)),
                CHECK ((restored_on IS NULL) = (restored_min IS NULL)),
                CHECK (restored_on IS NULL OR restored_on >= occurred_on)
            )
            """,
            # Pantograph and carbon-strip inspections. Carbon
            # thickness is tenths of a millimetre so the wear
            # limit is exact; a monitor or fail result must say
            # what was found.
            """
            CREATE TABLE pantograph_inspections (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                inspected_on TEXT NOT NULL, inspector TEXT NOT NULL,
                carbon_tenths_mm INTEGER NOT NULL
                    CHECK (carbon_tenths_mm BETWEEN 0 AND 1000),
                uplift_force_n INTEGER NOT NULL
                    CHECK (uplift_force_n BETWEEN 0 AND 1000),
                condition_grade TEXT NOT NULL CHECK (condition_grade IN (
                    'good', 'fair', 'poor', 'critical')),
                result TEXT NOT NULL CHECK (result IN (
                    'pass', 'monitor', 'fail')),
                findings TEXT NOT NULL DEFAULT '',
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (result = 'pass' OR findings <> '')
            )
            """,
            "CREATE INDEX electrical_sections_section_idx "
            "ON electrical_sections(section_id, start_chainage_m)",
            "CREATE INDEX electrical_sections_feeder_idx "
            "ON electrical_sections(feeder_code, status)",
            "CREATE INDEX isolation_permits_electrical_idx "
            "ON isolation_permits(electrical_code, status)",
            "CREATE INDEX isolation_permits_possession_idx "
            "ON isolation_permits(possession_id, status)",
            "CREATE INDEX power_events_electrical_idx "
            "ON power_events(electrical_code, occurred_on)",
            "CREATE INDEX pantograph_inspections_unit_idx "
            "ON pantograph_inspections(unit_id, inspected_on)",
        ),
    ),
)

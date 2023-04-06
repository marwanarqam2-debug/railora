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
)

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
)

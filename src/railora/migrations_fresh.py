"""Schema migrations from version 49 onward (append-only; see migrations.py)."""

from __future__ import annotations

FRESH_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        49,
        (
            # Sand stock: treatment material held at stations, with
            # an append-only movement ledger. Deliveries add, issues
            # (optionally against a completed treatment run) draw,
            # adjustments correct a counted balance and need a note.
            """
            CREATE TABLE sand_stores (
                station_code TEXT PRIMARY KEY REFERENCES stations(code),
                capacity_kg INTEGER NOT NULL CHECK (capacity_kg BETWEEN 100 AND 1000000),
                reorder_kg INTEGER NOT NULL CHECK (reorder_kg >= 0),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (reorder_kg < capacity_kg)
            )
            """,
            """
            CREATE TABLE sand_movements (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                station_code TEXT NOT NULL REFERENCES sand_stores(station_code),
                kind TEXT NOT NULL CHECK (kind IN ('delivery', 'issue', 'adjustment')),
                quantity_kg INTEGER NOT NULL CHECK (quantity_kg != 0),
                run_reference TEXT REFERENCES treatment_runs(reference),
                moved_on TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (kind != 'delivery' OR quantity_kg > 0),
                CHECK (kind != 'issue' OR quantity_kg < 0),
                CHECK (run_reference IS NULL OR kind = 'issue')
            )
            """,
            "CREATE INDEX sand_movements_station_idx "
            "ON sand_movements(station_code, moved_on, kind)",
        ),
    ),
)

"""Schema migrations from version 49 onward (append-only; see migrations.py)."""

from __future__ import annotations

from railora import migrations_sql as ms

_VOCAB_KIND_MISUSE = ms.checked(
    "kind",
    "'misuse', 'near_miss', 'collision', 'barrier_failure', 'light_failure', "
    "'bell_failure', 'obstruction'",
)
_VOCAB_KIND_TRESPASS = ms.checked(
    "kind",
    "'trespass', 'vandalism', 'near_miss', 'gate_left_open', 'livestock', 'debris'",
)

FRESH_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        49,
        (
            # Sand stock: treatment material held at stations, with
            # an append-only movement ledger. Deliveries add, issues
            # (optionally against a completed treatment run) draw,
            # adjustments correct a counted balance and need a note.
            f"""
            CREATE TABLE sand_stores (
                station_code TEXT PRIMARY KEY REFERENCES stations(code),
                capacity_kg INTEGER NOT NULL CHECK (capacity_kg BETWEEN 100 AND 1000000),
                reorder_kg INTEGER NOT NULL CHECK (reorder_kg >= 0),
                {ms.CREATED_BY_AT}
                CHECK (reorder_kg < capacity_kg)
            )
            """,
            f"""
            CREATE TABLE sand_movements (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                station_code TEXT NOT NULL REFERENCES sand_stores(station_code),
                {ms.checked("kind", "'delivery', 'issue', 'adjustment'")}
                quantity_kg INTEGER NOT NULL CHECK (quantity_kg != 0),
                run_reference TEXT REFERENCES treatment_runs(reference),
                moved_on TEXT NOT NULL,
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (kind != 'delivery' OR quantity_kg > 0),
                CHECK (kind != 'issue' OR quantity_kg < 0),
                CHECK (run_reference IS NULL OR kind = 'issue')
            )
            """,
            (
                "CREATE INDEX sand_movements_station_idx "
                "ON sand_movements(station_code, moved_on, kind)"
            ),
        ),
    ),
    (
        50,
        (
            # Passenger weather notices: published advice tied to a
            # reading, restriction or seasonal activation, with a
            # validity window and a withdrawal that needs a reason.
            f"""
            CREATE TABLE weather_notices (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                headline TEXT NOT NULL,
                body TEXT NOT NULL,
                {ms.checked("channel", "'station', 'onboard', 'website', 'app', 'all'")}
                {ms.STATION_FK_NULL}
                reading_reference TEXT REFERENCES weather_readings(reference),
                restriction_reference TEXT REFERENCES weather_restrictions(reference),
                valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft' CHECK (
                    status IN ('draft', 'published', 'withdrawn', 'expired')),
                published_by TEXT, published_on TEXT,
                withdrawn_by TEXT, withdraw_reason TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK (valid_to >= valid_from),
                CHECK ((status != 'draft') = (published_by IS NOT NULL)),
                CHECK ((status = 'withdrawn') = (withdrawn_by IS NOT NULL))
            )
            """,
            (
                "CREATE INDEX weather_notices_status_idx "
                "ON weather_notices(status, valid_from, valid_to)"
            ),
            "CREATE INDEX weather_notices_station_idx ON weather_notices(station_code, status)",
        ),
    ),
    (
        51,
        (
            # Weather drills: tabletop and live exercises rehearsing
            # the seasonal playbooks, with findings tracked to close.
            f"""
            CREATE TABLE weather_drills (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                {ms.TITLE}
                {ms.checked("scenario", "'leaf_fall', 'winter', 'heat', 'flood', 'fog', 'wind'")}
                {ms.checked("kind", "'tabletop', 'live'")}
                scheduled_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled' CHECK (
                    status IN ('scheduled', 'completed', 'cancelled')),
                lead TEXT NOT NULL,
                participants INTEGER NOT NULL DEFAULT 0 CHECK (participants >= 0),
                {ms.FINDINGS}
                completed_on TEXT, completed_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK ((status = 'completed') = (completed_on IS NOT NULL))
            )
            """,
            "CREATE INDEX weather_drills_status_idx ON weather_drills(status, scheduled_on)",
        ),
    ),
    (
        52,
        (
            # Weather equipment checks: each powered unit's sanders,
            # wipers, demisters, heating, cooling and de-icing kit,
            # with a result, a defect where it fell short, and an
            # expiry after which the check stops speaking.
            f"""
            CREATE TABLE weather_equipment_checks (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                unit_code TEXT NOT NULL REFERENCES stock_units(code),
                {
                ms.checked(
                    "kind",
                    "'sander', 'wiper', 'demister', 'heating', 'cooling', 'de_icer'",
                )
            }
                {ms.checked("result", "'pass', 'conditional', 'fail'")}
                checked_on TEXT NOT NULL, expires_on TEXT NOT NULL,
                defect TEXT NOT NULL DEFAULT '',
                checked_by TEXT NOT NULL,
                {ms.CREATED_BY_AT}
                CHECK (expires_on > checked_on),
                CHECK ((result = 'pass') = (defect = ''))
            )
            """,
            (
                "CREATE INDEX weather_equipment_unit_idx "
                "ON weather_equipment_checks(unit_code, kind, checked_on)"
            ),
        ),
    ),
    (
        53,
        (
            # Level crossings and lineside safety: the crossing
            # register on sections, its misuse/failure events with
            # degraded working, periodic risk assessments, closure
            # and upgrade proposals priced in cents, fencing and
            # vegetation inspections along the boundary, and
            # trespass reports whose clustering names the hotspots.
            f"""
            CREATE TABLE level_crossings (id INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                {ms.SECTION_FK}
                position_m INTEGER NOT NULL CHECK (position_m >= 0),
                {ms.checked("kind", "'passive', 'active'")}
                barriers INTEGER NOT NULL DEFAULT 0 CHECK (barriers IN (0, 1)),
                lights INTEGER NOT NULL DEFAULT 0 CHECK (lights IN (0, 1)),
                bells INTEGER NOT NULL DEFAULT 0 CHECK (bells IN (0, 1)),
                road_name TEXT NOT NULL DEFAULT '',
                road_speed_kmh INTEGER NOT NULL CHECK (road_speed_kmh BETWEEN 5 AND 130),
                sight_distance_m INTEGER NOT NULL CHECK (sight_distance_m BETWEEN 0 AND 5000),
                trains_per_day INTEGER NOT NULL CHECK (trains_per_day BETWEEN 0 AND 2000),
                road_vehicles_per_day INTEGER NOT NULL
                    CHECK (road_vehicles_per_day BETWEEN 0 AND 200000),
                asset_code TEXT REFERENCES infrastructure_assets(code),
                installed_on TEXT NOT NULL,
                inspection_interval_days INTEGER NOT NULL
                    CHECK (inspection_interval_days BETWEEN 1 AND 3650),
                last_inspected_on TEXT,
                status TEXT NOT NULL DEFAULT 'active' CHECK (
                    status IN ('active', 'degraded', 'closed')),
                {ms.CREATED_BY_AT}
                CHECK (kind = 'active' OR (barriers = 0 AND lights = 0 AND bells = 0)),
                CHECK (kind = 'passive' OR lights = 1 OR bells = 1),
                CHECK (barriers = 0 OR kind = 'active')
            )
            """,
            (
                "CREATE INDEX level_crossings_section_idx "
                "ON level_crossings(section_id, status, position_m)"
            ),
            f"""
            CREATE TABLE crossing_events (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                crossing_code TEXT NOT NULL REFERENCES level_crossings(code),
                {_VOCAB_KIND_MISUSE}
                {ms.SEVERITY}
                occurred_on TEXT NOT NULL,
                occurred_min INTEGER NOT NULL CHECK (occurred_min BETWEEN 0 AND 1439),
                {ms.DESCRIPTION}
                incident_id INTEGER REFERENCES incidents(id),
                degraded_working TEXT NOT NULL DEFAULT '',
                {ms.checked("status", "'open', 'cleared'", "open")}
                cleared_on TEXT, cleared_min INTEGER
                    CHECK (cleared_min IS NULL OR cleared_min BETWEEN 0 AND 1439),
                cleared_by TEXT, clearance_note TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK ((status = 'cleared') = (cleared_on IS NOT NULL)),
                CHECK ((cleared_on IS NULL) = (cleared_min IS NULL))
            )
            """,
            (
                "CREATE INDEX crossing_events_crossing_idx "
                "ON crossing_events(crossing_code, status, occurred_on)"
            ),
            "CREATE INDEX crossing_events_day_idx ON crossing_events(occurred_on, kind)",
            f"""
            CREATE TABLE crossing_assessments (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                crossing_code TEXT NOT NULL REFERENCES level_crossings(code),
                assessed_on TEXT NOT NULL, assessor TEXT NOT NULL,
                sight_distance_m INTEGER NOT NULL CHECK (sight_distance_m BETWEEN 0 AND 5000),
                trains_per_day INTEGER NOT NULL CHECK (trains_per_day BETWEEN 0 AND 2000),
                train_speed_kmh INTEGER NOT NULL CHECK (train_speed_kmh BETWEEN 5 AND 400),
                road_speed_kmh INTEGER NOT NULL CHECK (road_speed_kmh BETWEEN 5 AND 130),
                road_vehicles_per_day INTEGER NOT NULL
                    CHECK (road_vehicles_per_day BETWEEN 0 AND 200000),
                risk_score INTEGER NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
                risk_band TEXT NOT NULL CHECK (
                    risk_band IN ('low', 'medium', 'high', 'intolerable')),
                recommendation TEXT NOT NULL DEFAULT '',
                next_review_on TEXT NOT NULL,
                {ms.CREATED_BY_AT}
                CHECK (next_review_on > assessed_on)
            )
            """,
            (
                "CREATE INDEX crossing_assessments_crossing_idx "
                "ON crossing_assessments(crossing_code, assessed_on)"
            ),
            f"""
            CREATE TABLE crossing_proposals (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                crossing_code TEXT NOT NULL REFERENCES level_crossings(code),
                {ms.checked("kind", "'closure', 'upgrade', 'bridge', 'underpass', 'diversion'")}
                {ms.TITLE}
                cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
                annual_benefit_cents INTEGER NOT NULL CHECK (annual_benefit_cents >= 0),
                {
                ms.checked(
                    "status",
                    "'proposed', 'approved', 'rejected', 'completed'",
                    "proposed",
                )
            }
                proposed_by TEXT NOT NULL, proposed_on TEXT NOT NULL,
                decided_by TEXT, decided_on TEXT,
                decision_note TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK ((status IN ('approved', 'rejected', 'completed'))
                    = (decided_on IS NOT NULL)),
                CHECK (decided_on IS NULL OR decided_on >= proposed_on)
            )
            """,
            (
                "CREATE INDEX crossing_proposals_crossing_idx "
                "ON crossing_proposals(crossing_code, status)"
            ),
            f"""
            CREATE TABLE lineside_inspections (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                {ms.SECTION_FK}
                {ms.checked("kind", "'fencing', 'boundary', 'vegetation'")}
                {ms.checked("side", "'up', 'down', 'both'")}
                from_m INTEGER NOT NULL CHECK (from_m >= 0),
                to_m INTEGER NOT NULL CHECK (to_m > from_m),
                condition_grade TEXT NOT NULL CHECK (
                    condition_grade IN ('good', 'fair', 'poor', 'critical')),
                defects TEXT NOT NULL DEFAULT '',
                vegetation_height_cm INTEGER
                    CHECK (vegetation_height_cm IS NULL
                        OR vegetation_height_cm BETWEEN 0 AND 3000),
                crossing_code TEXT REFERENCES level_crossings(code),
                sighting_obstructed INTEGER NOT NULL DEFAULT 0
                    CHECK (sighting_obstructed IN (0, 1)),
                {ms.INSPECTED_BY}
                remedial_due_on TEXT,
                remedial_status TEXT NOT NULL DEFAULT 'none' CHECK (
                    remedial_status IN ('none', 'open', 'done')),
                remedial_done_on TEXT,
                {ms.CREATED_BY_AT}
                CHECK ((condition_grade = 'good') = (defects = '')),
                CHECK (kind = 'vegetation' OR vegetation_height_cm IS NULL),
                CHECK ((remedial_status = 'none') = (remedial_due_on IS NULL)),
                CHECK ((remedial_status = 'done') = (remedial_done_on IS NOT NULL)),
                CHECK (sighting_obstructed = 0 OR crossing_code IS NOT NULL)
            )
            """,
            (
                "CREATE INDEX lineside_inspections_section_idx "
                "ON lineside_inspections(section_id, kind, inspected_on)"
            ),
            (
                "CREATE INDEX lineside_inspections_remedial_idx "
                "ON lineside_inspections(remedial_status, remedial_due_on)"
            ),
            f"""
            CREATE TABLE trespass_reports (id INTEGER PRIMARY KEY,
                {ms.REFERENCE}
                {ms.SECTION_FK}
                position_m INTEGER NOT NULL CHECK (position_m >= 0),
                {_VOCAB_KIND_TRESPASS}
                reported_on TEXT NOT NULL,
                reported_min INTEGER NOT NULL CHECK (reported_min BETWEEN 0 AND 1439),
                {ms.DESCRIPTION}
                crossing_code TEXT REFERENCES level_crossings(code),
                incident_id INTEGER REFERENCES incidents(id),
                {ms.checked("status", "'open', 'closed'", "open")}
                closed_on TEXT, closed_by TEXT,
                closure_note TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK ((status = 'closed') = (closed_on IS NOT NULL)),
                CHECK (closed_on IS NULL OR closed_on >= reported_on)
            )
            """,
            (
                "CREATE INDEX trespass_reports_section_idx "
                "ON trespass_reports(section_id, status, reported_on)"
            ),
            "CREATE INDEX trespass_reports_day_idx ON trespass_reports(reported_on, kind)",
        ),
    ),
)

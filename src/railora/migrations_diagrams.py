"""Schema migration 57: train planning and unit diagramming.

Append-only; see migrations.py. One migration carries the round
because the registers only make sense together: a unit diagram is
one unit's planned day, chaining revenue services with the
turnarounds, empty-stock moves, stabling and maintenance that join
them; maintenance windows state when a unit must be at a depot and
for how long; set swaps record one unit stepping up for another;
short formations record a service running with fewer seats than
planned and what was done about it; crew links tie crew members to
a span of diagram legs so linkage can be judged against the
roster. Cross-links stay foreign keys into the stock, service,
station, depot, disruption and crew tables rather than copied
text, so feasibility joins the truth instead of restating it.
Times are minutes from midnight of the diagram date and may pass
1439 for work running past midnight, as stops already do.
"""

from __future__ import annotations

DIAGRAM_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        57,
        (
            # One unit's planned day. A contingency diagram exists
            # only against a declared disruption; a base diagram
            # names none. Required seats is the formation strength
            # the diagram must field on its revenue legs; zero
            # means unstated and is judged as such.
            """
            CREATE TABLE unit_diagrams (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                diagram_date TEXT NOT NULL,
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                kind TEXT NOT NULL DEFAULT 'base' CHECK (kind IN (
                    'base', 'contingency')),
                disruption_id INTEGER REFERENCES disruptions(id),
                status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN (
                    'draft', 'published', 'completed', 'cancelled')),
                start_station TEXT NOT NULL REFERENCES stations(code),
                end_station TEXT REFERENCES stations(code),
                depot_code TEXT REFERENCES depots(code),
                min_turnaround_min INTEGER NOT NULL DEFAULT 8
                    CHECK (min_turnaround_min BETWEEN 1 AND 240),
                required_seats INTEGER NOT NULL DEFAULT 0
                    CHECK (required_seats BETWEEN 0 AND 5000),
                notes TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                published_by TEXT, published_at TEXT,
                CHECK ((kind = 'contingency') = (disruption_id IS NOT NULL)),
                CHECK ((status IN ('published', 'completed'))
                    = (published_by IS NOT NULL)),
                CHECK ((published_by IS NULL) = (published_at IS NULL))
            )
            """,
            # The legs a diagram chains. A service leg names its
            # service; every other leg is the joining work --
            # turnaround at one station, an empty-stock move
            # between stations, stabling or maintenance at a
            # depot. Planned seats/units state the formation the
            # leg must field, so short formation is measurable.
            """
            CREATE TABLE diagram_legs (
                id INTEGER PRIMARY KEY,
                diagram_id INTEGER NOT NULL
                    REFERENCES unit_diagrams(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL CHECK (seq >= 1),
                leg_kind TEXT NOT NULL CHECK (leg_kind IN (
                    'service', 'empty', 'turnaround', 'stabling',
                    'maintenance')),
                service_id INTEGER REFERENCES services(id),
                from_station TEXT NOT NULL REFERENCES stations(code),
                to_station TEXT NOT NULL REFERENCES stations(code),
                starts_min INTEGER NOT NULL
                    CHECK (starts_min BETWEEN 0 AND 2879),
                ends_min INTEGER NOT NULL
                    CHECK (ends_min BETWEEN 1 AND 2879),
                depot_code TEXT REFERENCES depots(code),
                road_id INTEGER REFERENCES depot_roads(id),
                planned_seats INTEGER NOT NULL DEFAULT 0
                    CHECK (planned_seats BETWEEN 0 AND 5000),
                planned_units INTEGER NOT NULL DEFAULT 1
                    CHECK (planned_units BETWEEN 1 AND 20),
                distance_m INTEGER NOT NULL DEFAULT 0
                    CHECK (distance_m BETWEEN 0 AND 2000000),
                notes TEXT NOT NULL DEFAULT '',
                UNIQUE (diagram_id, seq),
                CHECK (ends_min > starts_min),
                CHECK ((leg_kind = 'service') = (service_id IS NOT NULL)),
                CHECK (leg_kind NOT IN ('stabling', 'maintenance')
                    OR depot_code IS NOT NULL),
                CHECK (leg_kind <> 'turnaround'
                    OR from_station = to_station),
                CHECK (road_id IS NULL OR depot_code IS NOT NULL)
            )
            """,
            # When a unit must be at a depot, and why. Feasibility
            # refuses a diagram that works through a booked
            # window or ends the day away from it; the optional
            # maintenance record links the exam that created it.
            """
            CREATE TABLE maintenance_windows (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                depot_code TEXT NOT NULL REFERENCES depots(code),
                kind TEXT NOT NULL CHECK (kind IN (
                    'exam', 'repair', 'fuel', 'wash', 'clean')),
                starts_on TEXT NOT NULL,
                starts_min INTEGER NOT NULL
                    CHECK (starts_min BETWEEN 0 AND 1439),
                ends_on TEXT NOT NULL,
                ends_min INTEGER NOT NULL
                    CHECK (ends_min BETWEEN 0 AND 1439),
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'booked', 'in_progress', 'completed',
                    'cancelled')),
                maintenance_record_id INTEGER
                    REFERENCES maintenance_records(id),
                notes TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (ends_on > starts_on
                    OR (ends_on = starts_on AND ends_min > starts_min))
            )
            """,
            # One unit stepping up for another on a service. Seat
            # figures are frozen at planning so the swap's effect
            # on capacity stays auditable after formations move.
            """
            CREATE TABLE diagram_swaps (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                diagram_id INTEGER REFERENCES unit_diagrams(id),
                service_id INTEGER NOT NULL REFERENCES services(id),
                out_unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                in_unit_id INTEGER NOT NULL REFERENCES stock_units(id),
                reason TEXT NOT NULL CHECK (reason IN (
                    'failure', 'maintenance', 'short_formation',
                    'step_up', 'contingency')),
                status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN (
                    'planned', 'applied', 'cancelled')),
                seats_before INTEGER NOT NULL DEFAULT 0
                    CHECK (seats_before BETWEEN 0 AND 5000),
                seats_after INTEGER NOT NULL DEFAULT 0
                    CHECK (seats_after BETWEEN 0 AND 5000),
                notice_issued INTEGER NOT NULL DEFAULT 0
                    CHECK (notice_issued IN (0, 1)),
                planned_by TEXT NOT NULL, created_at TEXT NOT NULL,
                applied_by TEXT, applied_at TEXT,
                CHECK (out_unit_id <> in_unit_id),
                CHECK ((status = 'applied') = (applied_by IS NOT NULL)),
                CHECK ((applied_by IS NULL) = (applied_at IS NULL))
            )
            """,
            # A service running short of its planned seats: the
            # shortfall, its cause, the mitigation and whether
            # passengers were told. Actual is strictly below
            # planned by construction; a full formation is not
            # a short formation and cannot be recorded as one.
            """
            CREATE TABLE short_formations (
                id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                diagram_id INTEGER REFERENCES unit_diagrams(id),
                planned_seats INTEGER NOT NULL
                    CHECK (planned_seats BETWEEN 1 AND 5000),
                actual_seats INTEGER NOT NULL
                    CHECK (actual_seats BETWEEN 0 AND 5000),
                cause TEXT NOT NULL CHECK (cause IN (
                    'stock_failure', 'maintenance', 'crew_shortage',
                    'disruption', 'other')),
                mitigation TEXT NOT NULL DEFAULT 'none' CHECK (
                    mitigation IN ('none', 'step_up', 'strengthen',
                    'cancel_service', 'accept')),
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                    'open', 'mitigated', 'closed')),
                notice_issued INTEGER NOT NULL DEFAULT 0
                    CHECK (notice_issued IN (0, 1)),
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL,
                closed_by TEXT, closed_at TEXT,
                CHECK (actual_seats < planned_seats),
                CHECK ((status = 'closed') = (closed_by IS NOT NULL)),
                CHECK ((closed_by IS NULL) = (closed_at IS NULL))
            )
            """,
            # Crew tied to a span of diagram legs. Linkage is
            # judged against the service roster: a linked driver
            # who is not rostered on the leg's service, or a
            # revenue leg with no linked driver, is a gap.
            """
            CREATE TABLE diagram_crew_links (
                id INTEGER PRIMARY KEY,
                diagram_id INTEGER NOT NULL
                    REFERENCES unit_diagrams(id) ON DELETE CASCADE,
                crew_id INTEGER NOT NULL REFERENCES crew_members(id),
                role TEXT NOT NULL CHECK (role IN (
                    'driver', 'conductor', 'shunter')),
                from_seq INTEGER NOT NULL CHECK (from_seq >= 1),
                to_seq INTEGER NOT NULL CHECK (to_seq >= 1),
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (diagram_id, crew_id, role),
                CHECK (to_seq >= from_seq)
            )
            """,
            "CREATE INDEX unit_diagrams_date_idx ON unit_diagrams(diagram_date, status)",
            "CREATE INDEX unit_diagrams_unit_idx ON unit_diagrams(unit_id, diagram_date, status)",
            "CREATE INDEX diagram_legs_diagram_idx ON diagram_legs(diagram_id, seq)",
            "CREATE INDEX diagram_legs_service_idx ON diagram_legs(service_id)",
            "CREATE INDEX maintenance_windows_unit_idx "
            "ON maintenance_windows(unit_id, starts_on, status)",
            "CREATE INDEX diagram_swaps_service_idx ON diagram_swaps(service_id, status)",
            "CREATE INDEX short_formations_service_idx ON short_formations(service_id, status)",
            "CREATE INDEX diagram_crew_links_diagram_idx "
            "ON diagram_crew_links(diagram_id, from_seq)",
        ),
    ),
)

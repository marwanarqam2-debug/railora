"""Schema migration 64: network capacity and timetable planning.

Append-only; see migrations.py. The railway could publish a
timetable that does not clash, close a section for engineering
work and count what ran late -- but it could not say how full a
section was, how much headway the timetable actually kept, where
the buffers that absorb delay sit, who asked for a path and was
refused, how the paths in a window were shared between passenger,
freight and engineering access, or what an extra path per hour
would cost to buy. Capacity was implied by the absence of
conflicts, never stated.

What needs storing is the planning layer above the timetable: the
capacity profile stating, per section and period, the headway and
buffer the planner works to and the utilisation ceiling beyond
which the timetable is judged fragile; the path request an
operator submits for one journey on one date, with the legs its
route implies frozen at submission so the conflict answer can be
re-read; the allocation dividing one window's paths between
passenger, freight, empty-stock and engineering use with a reserve
held back; the enhancement proposal pricing added paths against
annual benefit; the engineering-access plan naming the paths a
closure displaces; and the robustness assessment freezing one
service's buffer position on the day it was judged.

Utilisation, headway gaps, buffer totals and conflict depth are
derived live from services, stops, sections and possessions,
never stored, so a board can never disagree with the timetable it
summarises. The frozen exceptions are path-request legs (the
request as submitted) and robustness assessments (the judgement
as made); both are facts about a decision, not about today.
Money is integer USD cents and every share integer basis points.
"""

from __future__ import annotations

from railora import migrations_sql as ms

_PERIOD_KIND = ms.checked("period_kind", "'peak', 'shoulder', 'offpeak', 'night', 'weekend'")
_LIFECYCLE = ms.checked("status", "'draft', 'active', 'retired'", "draft")
_REQUEST_KIND = ms.checked("kind", "'passenger', 'freight', 'empty', 'engineering'")
_REQUEST_STATUS = ms.checked(
    "status",
    "'submitted', 'accepted', 'rejected', 'withdrawn', 'conflicted'",
    "submitted",
)
_ALLOCATION_STATUS = ms.checked("status", "'draft', 'approved', 'superseded'", "draft")
_PROPOSAL_KIND = ms.checked(
    "kind",
    "'headway', 'extra_track', 'passing_loop', 'signalling', 'platform', 'junction', 'timetable'",
)
_PROPOSAL_STATUS = ms.checked(
    "status",
    "'proposed', 'appraised', 'approved', 'rejected', 'deferred'",
    "proposed",
)
_ACCESS_STATUS = ms.checked(
    "status", "'proposed', 'approved', 'completed', 'cancelled'", "proposed"
)
_RATING = ms.checked("rating", "'robust', 'adequate', 'tight', 'fragile'")
_ASSESSMENT_STATUS = ms.checked("status", "'recorded', 'accepted', 'void'", "recorded")
_MINUTE = "INTEGER NOT NULL CHECK ({name} BETWEEN 0 AND 2879),"
_PATHS = "INTEGER NOT NULL DEFAULT 0 CHECK ({name} BETWEEN 0 AND 10000),"
_MONEY = "INTEGER NOT NULL DEFAULT 0 CHECK ({name} BETWEEN 0 AND 100000000000),"


def _minute(name: str) -> str:
    return f"{name} " + _MINUTE.format(name=name)


def _paths(name: str) -> str:
    return f"{name} " + _PATHS.format(name=name)


def _money(name: str) -> str:
    return f"{name} " + _MONEY.format(name=name)


CAPACITY_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        64,
        (
            # A capacity profile: the planning standard for one
            # section in one period kind -- the headway paths are
            # spaced by, the buffer held between them, and the
            # utilisation ceiling the timetable is judged against.
            # Draft profiles judge nothing; activation is a second
            # person; retirement keeps the standard readable for
            # the assessments made under it.
            f"""
            CREATE TABLE capacity_profiles (
                {ms.CODE_PK}
                {ms.SECTION_FK}
                {_PERIOD_KIND}
                valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
                {_minute("window_start_min")}
                {_minute("window_end_min")}
                headway_min INTEGER NOT NULL CHECK (headway_min BETWEEN 1 AND 120),
                buffer_min INTEGER NOT NULL DEFAULT 0
                    CHECK (buffer_min BETWEEN 0 AND 60),
                max_utilisation_bp INTEGER NOT NULL DEFAULT 8500
                    CHECK (max_utilisation_bp BETWEEN 1000 AND 10000),
                {_LIFECYCLE}
                approved_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK (valid_to >= valid_from),
                CHECK (window_end_min > window_start_min),
                CHECK (status <> 'active' OR approved_by IS NOT NULL)
            )
            """,
            (
                "CREATE INDEX capacity_profiles_section_idx "
                "ON capacity_profiles(section_id, status, period_kind)"
            ),
            (
                "CREATE INDEX capacity_profiles_validity_idx "
                "ON capacity_profiles(status, valid_from, valid_to)"
            ),
            # A path request: one operator asking for one journey
            # on one date, inside an earliest/latest departure
            # window with a desired departure. Priority orders
            # competing requests; the decision fields record who
            # accepted or refused it and why, so a refused freight
            # path is an answer on the record, not a phone call.
            f"""
            CREATE TABLE path_requests (
                {ms.REFERENCE_ID}
                {_REQUEST_KIND}
                origin_code TEXT NOT NULL REFERENCES stations(code),
                destination_code TEXT NOT NULL REFERENCES stations(code),
                travel_date TEXT NOT NULL,
                {_minute("earliest_min")}
                {_minute("latest_min")}
                {_minute("desired_min")}
                priority INTEGER NOT NULL DEFAULT 5
                    CHECK (priority BETWEEN 1 AND 9),
                {_REQUEST_STATUS}
                decided_by TEXT,
                decision_note TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK (origin_code <> destination_code),
                CHECK (latest_min >= earliest_min),
                CHECK (desired_min BETWEEN earliest_min AND latest_min),
                CHECK (status NOT IN ('accepted', 'rejected')
                    OR decided_by IS NOT NULL)
            )
            """,
            "CREATE INDEX path_requests_day_idx ON path_requests(travel_date, status, priority)",
            (
                "CREATE INDEX path_requests_route_idx "
                "ON path_requests(origin_code, destination_code, travel_date)"
            ),
            # One leg of a path request, frozen at submission from
            # the shortest route at minimum running time plus the
            # profile buffer, so the conflict depth judged then
            # can be re-read after the timetable moves.
            f"""
            CREATE TABLE path_request_legs (
                {ms.ID_PK}
                request_id INTEGER NOT NULL
                    REFERENCES path_requests(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL CHECK (seq >= 1),
                {ms.SECTION_FK}
                from_code TEXT NOT NULL REFERENCES stations(code),
                to_code TEXT NOT NULL REFERENCES stations(code),
                {_minute("entry_min")}
                {_minute("exit_min")}
                UNIQUE (request_id, seq),
                CHECK (exit_min > entry_min),
                CHECK (from_code <> to_code)
            )
            """,
            (
                "CREATE INDEX path_request_legs_section_idx "
                "ON path_request_legs(section_id, entry_min)"
            ),
            # A capacity allocation: how one window on one section
            # on one date divides its paths between passenger,
            # freight, empty-stock and engineering use, with a
            # reserve held back for recovery. Approval is a second
            # person and refuses a division wider than the window
            # can carry at the profile headway.
            f"""
            CREATE TABLE capacity_allocations (
                {ms.REFERENCE_ID}
                {ms.SECTION_FK}
                alloc_date TEXT NOT NULL,
                {_minute("window_start_min")}
                {_minute("window_end_min")}
                {_paths("passenger_paths")}
                {_paths("freight_paths")}
                {_paths("empty_paths")}
                {_paths("engineering_paths")}
                {_paths("reserve_paths")}
                {_ALLOCATION_STATUS}
                approved_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK (window_end_min > window_start_min),
                CHECK (status <> 'approved' OR approved_by IS NOT NULL)
            )
            """,
            (
                "CREATE INDEX capacity_allocations_section_idx "
                "ON capacity_allocations(section_id, alloc_date, status)"
            ),
            # An enhancement proposal: what buying capacity would
            # take -- added paths per hour, capital cost, annual
            # benefit -- appraised before approval so the payback
            # argument is stated, not asserted. The section is
            # optional: a timetable recast buys paths network-wide.
            f"""
            CREATE TABLE enhancement_proposals (
                {ms.CODE_PK}
                {ms.TITLE}
                section_id INTEGER REFERENCES sections(id),
                {_PROPOSAL_KIND}
                added_paths_per_hour INTEGER NOT NULL
                    CHECK (added_paths_per_hour BETWEEN 1 AND 120),
                {_money("cost_cents")}
                {_money("annual_benefit_cents")}
                {_PROPOSAL_STATUS}
                approved_by TEXT,
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (status <> 'approved' OR approved_by IS NOT NULL)
            )
            """,
            "CREATE INDEX enhancement_proposals_status_idx ON enhancement_proposals(status, kind)",
            (
                "CREATE INDEX enhancement_proposals_section_idx "
                "ON enhancement_proposals(section_id, status)"
            ),
            # An engineering-access plan: a closure window judged
            # against the paths it displaces, optionally naming
            # the possession that carries it. The trade-off --
            # access hours bought with paths lost -- is stated
            # before approval, not discovered on the day.
            f"""
            CREATE TABLE engineering_access (
                {ms.REFERENCE_ID}
                {ms.SECTION_FK}
                possession_id INTEGER REFERENCES possessions(id),
                access_date TEXT NOT NULL,
                {_minute("start_min")}
                {_minute("end_min")}
                {_paths("paths_displaced")}
                {ms.REASON}
                {_ACCESS_STATUS}
                approved_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK (end_min > start_min),
                CHECK (status NOT IN ('approved', 'completed')
                    OR approved_by IS NOT NULL)
            )
            """,
            (
                "CREATE INDEX engineering_access_section_idx "
                "ON engineering_access(section_id, access_date, status)"
            ),
            "CREATE INDEX engineering_access_day_idx ON engineering_access(access_date, status)",
            # A robustness assessment: one service's buffer
            # position frozen as judged -- total and minimum
            # buffer across its legs and dwells, the share of its
            # journey that is recovery margin, and the rating that
            # follows. Accepted assessments are the figure quoted;
            # void ones stay for audit.
            f"""
            CREATE TABLE robustness_assessments (
                {ms.REFERENCE_ID}
                {ms.SERVICE_DAY}
                assessed_on TEXT NOT NULL,
                total_buffer_min INTEGER NOT NULL
                    CHECK (total_buffer_min BETWEEN 0 AND 10000),
                min_buffer_min INTEGER NOT NULL
                    CHECK (min_buffer_min BETWEEN 0 AND 10000),
                recovery_bp INTEGER NOT NULL
                    CHECK (recovery_bp BETWEEN 0 AND 10000),
                {_RATING}
                {_ASSESSMENT_STATUS}
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (min_buffer_min <= total_buffer_min)
            )
            """,
            (
                "CREATE INDEX robustness_assessments_service_idx "
                "ON robustness_assessments(service_code, service_date, status)"
            ),
            (
                "CREATE INDEX robustness_assessments_day_idx "
                "ON robustness_assessments(assessed_on, rating, status)"
            ),
        ),
    ),
)

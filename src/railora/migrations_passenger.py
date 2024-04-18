"""Schema migration 58: passenger information and real-time running.

Append-only; see migrations.py. One migration carries the round
because the registers only make sense together: a running record
states when a train actually arrived or departed against the
timetable; a prediction states what passengers were told to
expect, issued before the event so accuracy can be judged; a
passenger notice is the announcement lifecycle across station,
onboard and online channels, linked to the disruption, weather
notice, service or station it concerns; and a feed publication
records each contract-validated export so a stale feed is a
measured age, not a suspicion. Cross-links stay foreign keys
into the service, station, disruption and weather tables rather
than copied text. Times are minutes from midnight of the service
date and may pass 1439 for work running past midnight, as stops
already do. Corrections supersede, never rewrite: the live row
is the current truth and the superseded row is the audit trail.
"""

from __future__ import annotations

PASSENGER_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        58,
        (
            # When a train actually called. Planned minutes are
            # frozen from the timetable at recording, so delay is
            # a stored fact (actual minus planned, checked) even
            # if the timetable is later replanned. A delay of
            # five minutes or more must carry a reason; ``none``
            # is only honest for a train that ran to time. One
            # live record per stop event: a correction supersedes
            # it and names the row it replaces.
            """
            CREATE TABLE running_records (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                stop_seq INTEGER NOT NULL CHECK (stop_seq >= 1),
                station_code TEXT NOT NULL REFERENCES stations(code),
                event_kind TEXT NOT NULL CHECK (event_kind IN (
                    'arrival', 'departure')),
                planned_min INTEGER NOT NULL
                    CHECK (planned_min BETWEEN 0 AND 2879),
                actual_min INTEGER NOT NULL
                    CHECK (actual_min BETWEEN 0 AND 2879),
                delay_min INTEGER NOT NULL
                    CHECK (delay_min BETWEEN -720 AND 1440),
                reason TEXT NOT NULL DEFAULT 'none' CHECK (reason IN (
                    'none', 'signal', 'track', 'stock', 'crew',
                    'weather', 'passenger', 'congestion',
                    'late_inbound', 'other')),
                source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN (
                    'manual', 'signalling', 'gps', 'crew', 'system')),
                status TEXT NOT NULL DEFAULT 'live' CHECK (status IN (
                    'live', 'superseded')),
                supersedes_id INTEGER REFERENCES running_records(id),
                note TEXT NOT NULL DEFAULT '',
                recorded_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (delay_min = actual_min - planned_min),
                CHECK (delay_min < 5 OR reason <> 'none'),
                CHECK (supersedes_id IS NULL OR status = 'live')
            )
            """,
            # What passengers were told to expect, and when they
            # were told it. Issued minutes are stated against the
            # service date so a prediction issued after the actual
            # event is recognisable hindsight and excluded from
            # accuracy. Basis and confidence travel with the
            # prediction because a timetable restatement and a
            # running-data forecast must not be judged as one.
            """
            CREATE TABLE predictions (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL REFERENCES services(id),
                stop_seq INTEGER NOT NULL CHECK (stop_seq >= 1),
                station_code TEXT NOT NULL REFERENCES stations(code),
                event_kind TEXT NOT NULL CHECK (event_kind IN (
                    'arrival', 'departure')),
                planned_min INTEGER NOT NULL
                    CHECK (planned_min BETWEEN 0 AND 2879),
                predicted_min INTEGER NOT NULL
                    CHECK (predicted_min BETWEEN 0 AND 2879),
                delay_min INTEGER NOT NULL
                    CHECK (delay_min BETWEEN -720 AND 1440),
                basis TEXT NOT NULL CHECK (basis IN (
                    'running', 'alteration', 'timetable', 'manual')),
                confidence TEXT NOT NULL DEFAULT 'medium' CHECK (
                    confidence IN ('high', 'medium', 'low')),
                issued_on TEXT NOT NULL,
                issued_min INTEGER NOT NULL
                    CHECK (issued_min BETWEEN 0 AND 2879),
                status TEXT NOT NULL DEFAULT 'live' CHECK (status IN (
                    'live', 'superseded', 'expired')),
                issued_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (delay_min = predicted_min - planned_min),
                CHECK (basis <> 'timetable' OR delay_min = 0)
            )
            """,
            # The announcement lifecycle. A notice may concern a
            # station, a dated service, a disruption, a weather
            # notice, or the whole network (none of them); station
            # channels (station, pa, display) must name their
            # station. Validity is a dated minute window so the
            # live list at a moment is a query, not an opinion.
            # Publishing and closing are attributed and timed.
            """
            CREATE TABLE passenger_notices (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                headline TEXT NOT NULL, body TEXT NOT NULL,
                channel TEXT NOT NULL CHECK (channel IN (
                    'station', 'onboard', 'online', 'pa',
                    'display', 'all')),
                severity TEXT NOT NULL DEFAULT 'info' CHECK (
                    severity IN ('info', 'warning', 'severe')),
                station_code TEXT REFERENCES stations(code),
                service_id INTEGER REFERENCES services(id),
                disruption_id INTEGER REFERENCES disruptions(id),
                weather_notice_reference TEXT
                    REFERENCES weather_notices(reference),
                valid_on TEXT NOT NULL,
                valid_from_min INTEGER NOT NULL
                    CHECK (valid_from_min BETWEEN 0 AND 2879),
                valid_to_min INTEGER NOT NULL
                    CHECK (valid_to_min BETWEEN 1 AND 2879),
                status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN (
                    'draft', 'published', 'expired', 'withdrawn')),
                published_by TEXT,
                published_min INTEGER
                    CHECK (published_min BETWEEN 0 AND 2879),
                closed_by TEXT,
                closed_min INTEGER
                    CHECK (closed_min BETWEEN 0 AND 2879),
                close_reason TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (valid_to_min > valid_from_min),
                CHECK (channel NOT IN ('station', 'pa', 'display')
                    OR station_code IS NOT NULL),
                CHECK (status <> 'draft' OR published_by IS NULL),
                CHECK (status NOT IN ('published', 'expired')
                    OR published_by IS NOT NULL),
                CHECK ((published_by IS NULL)
                    = (published_min IS NULL)),
                CHECK ((status IN ('expired', 'withdrawn'))
                    = (closed_by IS NOT NULL)),
                CHECK ((closed_by IS NULL) = (closed_min IS NULL))
            )
            """,
            # Each feed export as published: kind, format, the
            # minute it was generated for, row count, checksum of
            # the canonical payload and the contract verdict. A
            # failed validation is recorded as failed, never
            # published; staleness is the age of the newest
            # published row per kind against its threshold.
            """
            CREATE TABLE feed_publications (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                feed_kind TEXT NOT NULL CHECK (feed_kind IN (
                    'departures', 'alterations', 'notices',
                    'running', 'full')),
                feed_date TEXT NOT NULL,
                generated_min INTEGER NOT NULL
                    CHECK (generated_min BETWEEN 0 AND 2879),
                format TEXT NOT NULL CHECK (format IN ('json', 'csv')),
                station_code TEXT REFERENCES stations(code),
                row_count INTEGER NOT NULL DEFAULT 0
                    CHECK (row_count >= 0),
                checksum TEXT NOT NULL,
                valid INTEGER NOT NULL CHECK (valid IN (0, 1)),
                problem_count INTEGER NOT NULL DEFAULT 0
                    CHECK (problem_count >= 0),
                status TEXT NOT NULL DEFAULT 'published' CHECK (
                    status IN ('published', 'failed')),
                published_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (length(checksum) = 64),
                CHECK ((valid = 1) = (status = 'published')),
                CHECK ((valid = 1) = (problem_count = 0))
            )
            """,
            "CREATE UNIQUE INDEX running_records_live_idx "
            "ON running_records(service_id, stop_seq, event_kind) "
            "WHERE status = 'live'",
            "CREATE INDEX running_records_service_idx "
            "ON running_records(service_id, status, planned_min)",
            "CREATE INDEX running_records_station_idx ON running_records(station_code, status)",
            "CREATE UNIQUE INDEX predictions_live_idx "
            "ON predictions(service_id, stop_seq, event_kind) "
            "WHERE status = 'live'",
            "CREATE INDEX predictions_service_idx ON predictions(service_id, status, planned_min)",
            "CREATE INDEX passenger_notices_live_idx "
            "ON passenger_notices(status, valid_on, valid_from_min)",
            "CREATE INDEX passenger_notices_station_idx ON passenger_notices(station_code, status)",
            "CREATE INDEX passenger_notices_service_idx ON passenger_notices(service_id, status)",
            "CREATE INDEX passenger_notices_disruption_idx "
            "ON passenger_notices(disruption_id, status)",
            "CREATE INDEX feed_publications_kind_idx "
            "ON feed_publications(feed_kind, feed_date, generated_min)",
        ),
    ),
)

"""Schema migration 54: station operations and crowd management.

Append-only; see migrations.py. One migration carries the whole round
because the tables only make sense together: who staffs a station,
how trains are dispatched from its platforms, how crowds are counted
and controlled, how evacuation is rehearsed, how lost children and
vulnerable passengers are reunited, how cleaning is inspected, how
gatelines perform and fail, and whether passenger information was
accurate when checked. Cross-links stay as foreign keys into the
existing crew, service, disruption, assistance, lost-property,
facility, retail and revenue-protection tables rather than copied
text, so a scorecard can join the truth instead of restating it.
"""

from __future__ import annotations

from railora import migrations_sql as ms

_VOCAB_DUTY_DUTY_MANAGER = ms.checked(
    "duty",
    "'duty_manager', 'dispatcher', 'platform', 'gateline', 'assistance', "
    "'information', 'cleaning_supervisor'",
)
_VOCAB_STATUS_PLANNED = ms.checked(
    "status", "'planned', 'active', 'completed', 'cancelled', 'absent'", "planned"
)
_VOCAB_AREA_CONCOURSE = ms.checked(
    "area", "'concourse', 'platform', 'gateline', 'subway', 'footbridge', 'ticket_hall'"
)
_VOCAB_KIND_QUEUE = ms.checked(
    "kind",
    "'queue', 'one_way', 'holding', 'entry_metering', 'platform_closure', 'exit_only'",
)
_VOCAB_STATUS_PLANNED_2 = ms.checked(
    "status", "'planned', 'active', 'lifted', 'cancelled'", "planned"
)
_VOCAB_AREA_CONCOURSE_2 = ms.checked(
    "area",
    "'concourse', 'platform', 'toilets', 'waiting_room', 'ticket_hall', "
    "'subway', 'retail', 'facility'",
)
_VOCAB_KIND_STUCK_CLOSED = ms.checked(
    "kind",
    "'stuck_closed', 'stuck_open', 'rejecting_valid', 'power_loss', 'reader_fault', 'alarm'",
)

STATION_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        54,
        (
            # Staffing: one crew member rostered to one station duty.
            # The required certificate kind is frozen on the shift so a
            # later policy change cannot rewrite why someone was legal
            # to work that day; currency itself is checked at roster
            # time against crew_certifications.
            f"""
            CREATE TABLE station_shifts (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                crew_code TEXT NOT NULL REFERENCES crew_members(code),
                {_VOCAB_DUTY_DUTY_MANAGER}
                shift_date TEXT NOT NULL,
                {ms.WINDOW_START}
                {ms.WINDOW_END}
                {_VOCAB_STATUS_PLANNED}
                required_cert TEXT CHECK (required_cert IN (
                    'medical', 'traction', 'route', 'safety', 'first_aid')),
                note TEXT NOT NULL DEFAULT '',
                planned_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (ends_min - starts_min BETWEEN 30 AND 960)
            )
            """,
            # Platform dispatch: the train-ready procedure for one
            # dated service at one platform. Checklist flags are
            # separate columns, not a bitmask, so reports can name
            # exactly which step was skipped when a train was held.
            f"""
                CREATE TABLE platform_dispatches (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                platform INTEGER NOT NULL CHECK (platform BETWEEN 1 AND 40),
                {ms.SERVICE_FK}
                dispatcher_code TEXT NOT NULL REFERENCES crew_members(code),
                {
                ms.checked(
                    "status",
                    "'planned', 'ready', 'dispatched', 'held', 'cancelled'",
                    "planned",
                )
            }
                doors_checked INTEGER NOT NULL DEFAULT 0 CHECK (doors_checked IN (0, 1)),
                platform_clear INTEGER NOT NULL DEFAULT 0 CHECK (platform_clear IN (0, 1)),
                signal_observed INTEGER NOT NULL DEFAULT 0 CHECK (signal_observed IN (0, 1)),
                ready_min INTEGER CHECK (ready_min BETWEEN 0 AND 2879),
                dispatched_min INTEGER CHECK (dispatched_min BETWEEN 0 AND 2879),
                hold_reason TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK ((status = 'dispatched') = (dispatched_min IS NOT NULL)),
                CHECK (status <> 'held' OR hold_reason <> ''),
                CHECK (dispatched_min IS NULL OR ready_min IS NULL
                OR dispatched_min >= ready_min)
                )
            """,
            # Crowd counts: a counted headcount in one area against
            # that area's stated capacity. The level is derived in
            # code from count/capacity, never stored, so retuning a
            # threshold re-judges history consistently.
            f"""
                CREATE TABLE crowd_counts (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                {_VOCAB_AREA_CONCOURSE}
                platform INTEGER CHECK (platform BETWEEN 1 AND 40), counted_on TEXT NOT NULL,
                counted_min INTEGER NOT NULL CHECK (counted_min BETWEEN 0 AND 1439),
                headcount INTEGER NOT NULL CHECK (headcount BETWEEN 0 AND 1000000),
                capacity INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 1000000),
                {ms.checked("source", "'manual', 'sensor', 'gateline', 'cctv_estimate'")}
                disruption_id INTEGER REFERENCES disruptions(id),
                counted_by TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK ((area = 'platform') = (platform IS NOT NULL))
                )
            """,
            # Crowd controls: queuing, one-way flows, holding and
            # entry metering put in place for a stated window,
            # usually under a declared disruption.
            f"""
                CREATE TABLE crowd_controls (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                {_VOCAB_KIND_QUEUE} area TEXT NOT NULL CHECK (area IN (
                'concourse', 'platform', 'gateline', 'subway', 'footbridge', 'ticket_hall')),
                {_VOCAB_STATUS_PLANNED_2} starts_on TEXT NOT NULL,
                {ms.WINDOW_START}
                {ms.WINDOW_END}
                reason TEXT NOT NULL, disruption_id INTEGER REFERENCES disruptions(id),
                assistance_note TEXT NOT NULL DEFAULT '',
                lifted_min INTEGER CHECK (lifted_min BETWEEN 0 AND 1439),
                {ms.CREATED_BY_AT}
                CHECK (ends_min > starts_min),
                CHECK ((status = 'lifted') = (lifted_min IS NOT NULL))
                )
            """,
            # Evacuation drills and real evacuations share one table:
            # the muster arithmetic is identical, and the scorecard
            # must not be able to hide a real failure among drills.
            f"""
                CREATE TABLE evacuation_drills (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                {ms.checked("kind", "'drill', 'real'")}
                {ms.checked("status", "'scheduled', 'completed', 'cancelled'", "scheduled")}
                scheduled_on TEXT NOT NULL, muster_point TEXT NOT NULL,
                participants INTEGER NOT NULL DEFAULT 0
                CHECK (participants BETWEEN 0 AND 100000), evacuated INTEGER NOT NULL DEFAULT 0
                CHECK (evacuated BETWEEN 0 AND 100000),
                duration_min INTEGER CHECK (duration_min BETWEEN 1 AND 1440),
                outcome TEXT CHECK (outcome IN ('pass', 'fail')),
                findings TEXT NOT NULL DEFAULT '', next_due_on TEXT, created_by TEXT NOT NULL,
                created_at TEXT NOT NULL, CHECK (evacuated <= participants),
                CHECK ((status = 'completed') = (outcome IS NOT NULL)),
                CHECK (status <> 'completed' OR duration_min IS NOT NULL)
                )
            """,
            # Lost-child and vulnerable-passenger cases. Description
            # is operational (clothing, where last seen), never a
            # medical record; safeguarding referral is a flag that a
            # referral happened, with the detail held by the
            # safeguarding team outside this system.
            f"""
                CREATE TABLE vulnerable_cases (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                {ms.checked("kind", "'lost_child', 'vulnerable_adult', 'separated_group'")}
                {
                ms.checked(
                    "status",
                    "'reported', 'searching', 'reunited', 'escalated', 'closed'",
                    "reported",
                )
            }
                reported_on TEXT NOT NULL,
                reported_min INTEGER NOT NULL CHECK (reported_min BETWEEN 0 AND 1439),
                description TEXT NOT NULL, last_seen TEXT NOT NULL DEFAULT '',
                age_band TEXT NOT NULL DEFAULT '' CHECK (age_band IN (
                '', 'under_5', '5_11', '12_17', 'adult', 'older_adult')),
                assistance_reference TEXT REFERENCES assistance_bookings(reference),
                lost_property_reference TEXT REFERENCES lost_property(reference),
                found_min INTEGER CHECK (found_min BETWEEN 0 AND 2879),
                reunited_with TEXT NOT NULL DEFAULT '',
                safeguarding_referral INTEGER NOT NULL DEFAULT 0
                CHECK (safeguarding_referral IN (0, 1)),
                escalation_reason TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK (status <> 'reunited' OR found_min IS NOT NULL),
                CHECK (status <> 'reunited' OR reunited_with <> ''),
                CHECK (status <> 'escalated' OR escalation_reason <> ''),
                CHECK (found_min IS NULL OR found_min >= reported_min)
                )
            """,
            # Cleaning and presentation inspections, optionally of
            # one facility or retail unit so a dirty cafe and a dirty
            # concourse are distinguishable in the scorecard.
            f"""
                CREATE TABLE cleaning_inspections (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                {_VOCAB_AREA_CONCOURSE_2}
                facility_code TEXT, retail_unit_code TEXT,
                score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
                inspector TEXT NOT NULL, inspected_on TEXT NOT NULL,
                defects TEXT NOT NULL DEFAULT '', remedial_due_on TEXT,
                remedial_status TEXT NOT NULL DEFAULT 'none' CHECK (
                remedial_status IN ('none', 'open', 'done')), remedial_done_on TEXT,
                {ms.CREATED_BY_AT}
                CHECK ((area = 'facility') = (facility_code IS NOT NULL)),
                CHECK ((area = 'retail') = (retail_unit_code IS NOT NULL)),
                CHECK ((remedial_status = 'none') = (remedial_due_on IS NULL)),
                CHECK ((remedial_status = 'done') = (remedial_done_on IS NOT NULL)),
                CHECK (score >= 70 OR defects <> '')
                )
            """,
            # Gateline throughput: entries, exits and rejections for
            # one gate over one stated window. Throughput and
            # rejection rate are derived, never stored.
            f"""
                CREATE TABLE gateline_counts (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                gate_code TEXT NOT NULL, counted_on TEXT NOT NULL,
                {ms.WINDOW_START}
                {ms.WINDOW_END}
                entries INTEGER NOT NULL CHECK (entries BETWEEN 0 AND 1000000),
                exits INTEGER NOT NULL CHECK (exits BETWEEN 0 AND 1000000),
                rejected INTEGER NOT NULL CHECK (rejected BETWEEN 0 AND 1000000),
                {ms.RECORDED_BY_AT}
                CHECK (ends_min > starts_min)
                )
            """,
            # Gate failures link the revenue-protection fault record
            # and inspection shift where they exist, and state how
            # many passengers were affected and whether staff opened
            # a manual gate -- the difference between an inconvenience
            # and a crowd-safety event.
            f"""
                CREATE TABLE gateline_failures (
                {ms.REFERENCE_ID}
                station_code TEXT NOT NULL REFERENCES stations(code), gate_code TEXT NOT NULL,
                {_VOCAB_KIND_STUCK_CLOSED}
                {ms.checked("status", "'open', 'repaired'", "open")}
                failed_on TEXT NOT NULL,
                failed_min INTEGER NOT NULL CHECK (failed_min BETWEEN 0 AND 1439),
                passengers_affected INTEGER NOT NULL DEFAULT 0
                CHECK (passengers_affected BETWEEN 0 AND 1000000),
                manual_gate_opened INTEGER NOT NULL DEFAULT 0
                CHECK (manual_gate_opened IN (0, 1)),
                validator_fault_reference TEXT REFERENCES validator_faults(reference),
                inspection_shift_id INTEGER REFERENCES inspection_shifts(id),
                repaired_min INTEGER CHECK (repaired_min BETWEEN 0 AND 2879),
                repair_note TEXT NOT NULL DEFAULT '',
                {ms.REPORTED_BY_AT}
                CHECK ((status = 'repaired') = (repaired_min IS NOT NULL)),
                CHECK (repaired_min IS NULL OR repaired_min >= failed_min)
                )
            """,
            # Passenger-information accuracy checks: what the PA or
            # display said against what was true, and how long a
            # wrong message stayed wrong.
            f"""
                CREATE TABLE information_checks (
                {ms.REFERENCE_ID}
                {ms.STATION_FK}
                {ms.checked("channel", "'pa', 'display', 'help_point', 'poster'")}
                platform INTEGER CHECK (platform BETWEEN 1 AND 40), checked_on TEXT NOT NULL,
                checked_min INTEGER NOT NULL CHECK (checked_min BETWEEN 0 AND 1439),
                subject TEXT NOT NULL, accurate INTEGER NOT NULL CHECK (accurate IN (0, 1)),
                discrepancy TEXT NOT NULL DEFAULT '',
                corrected_min INTEGER CHECK (corrected_min BETWEEN 0 AND 2879),
                checker TEXT NOT NULL, created_at TEXT NOT NULL,
                CHECK (accurate = 1 OR discrepancy <> ''),
                CHECK (accurate = 0 OR corrected_min IS NULL),
                CHECK (corrected_min IS NULL OR corrected_min >= checked_min)
                )
            """,
            (
                "CREATE INDEX station_shifts_station_idx "
                "ON station_shifts(station_code, shift_date, starts_min)"
            ),
            (
                "CREATE INDEX station_shifts_crew_idx "
                "ON station_shifts(crew_code, shift_date, starts_min)"
            ),
            (
                "CREATE INDEX platform_dispatches_station_idx "
                "ON platform_dispatches(station_code, status, platform)"
            ),
            "CREATE INDEX platform_dispatches_service_idx ON platform_dispatches(service_id)",
            (
                "CREATE INDEX crowd_counts_station_idx "
                "ON crowd_counts(station_code, counted_on, counted_min)"
            ),
            (
                "CREATE INDEX crowd_controls_station_idx "
                "ON crowd_controls(station_code, status, starts_on)"
            ),
            (
                "CREATE INDEX evacuation_drills_station_idx "
                "ON evacuation_drills(station_code, scheduled_on, status)"
            ),
            (
                "CREATE INDEX vulnerable_cases_station_idx "
                "ON vulnerable_cases(station_code, status, reported_on)"
            ),
            (
                "CREATE INDEX cleaning_inspections_station_idx "
                "ON cleaning_inspections(station_code, inspected_on, score)"
            ),
            (
                "CREATE INDEX gateline_counts_station_idx "
                "ON gateline_counts(station_code, counted_on, gate_code)"
            ),
            (
                "CREATE INDEX gateline_failures_station_idx "
                "ON gateline_failures(station_code, status, failed_on)"
            ),
            (
                "CREATE INDEX information_checks_station_idx "
                "ON information_checks(station_code, checked_on, accurate)"
            ),
        ),
    ),
)

"""Schema migration 60: crew fatigue, welfare and competence.

Append-only; see migrations.py. Fatigue risk itself needs no table:
it is judged live from the roster, the running records that say
when duties actually ended, and the duty rules in force, so a score
can never disagree with the hours it summarises. What needs storing
is everything people *do* about those hours -- the fatigue report a
member or supervisor raises and the mitigations owned against it,
the welfare check scheduled and its outcome, the support case
opened after an incident or a SPAD, and the competence assessment
that says a member was seen to know a route, a traction type or a
safety duty on a stated day and until when that judgement holds.

Scores are whole percents and spans whole minutes or days, the same
exact-integer rule money applies to cents. A competence assessment
may point at the certificate it evidences, but neither replaces the
other: the certificate is permission, the assessment is the
observation behind it, and currency reporting reads both.
"""

from __future__ import annotations

from railora import migrations_sql as ms

WELFARE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        60,
        (
            # A fatigue concern raised about one member. The duty
            # and incident links are evidence, optional because a
            # member may report cumulative tiredness with no single
            # duty to blame. The lifecycle is the response: reported,
            # triaged by a second pair of eyes, mitigating while
            # owned steps run, then closed with an outcome -- or
            # withdrawn when the report itself was mistaken.
            f"""
            CREATE TABLE fatigue_reports (
                {ms.REFERENCE_ID}
                crew_id INTEGER NOT NULL REFERENCES crew_members(id),
                service_id INTEGER REFERENCES services(id),
                incident_id INTEGER REFERENCES incidents(id),
                source TEXT NOT NULL CHECK (source IN (
                    'self', 'supervisor', 'colleague', 'system')),
                severity TEXT NOT NULL CHECK (severity IN (
                    'low', 'moderate', 'high', 'critical')),
                reported_on TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'reported' CHECK (status IN (
                    'reported', 'triaged', 'mitigating', 'closed',
                    'withdrawn')),
                reported_by TEXT NOT NULL, created_at TEXT NOT NULL,
                triaged_by TEXT, triaged_at TEXT,
                triage_note TEXT NOT NULL DEFAULT '',
                closed_by TEXT, closed_at TEXT,
                outcome_note TEXT NOT NULL DEFAULT ''
            )
            """,
            "CREATE INDEX fatigue_reports_crew_idx "
            "ON fatigue_reports(crew_id, status, reported_on)",
            "CREATE INDEX fatigue_reports_status_idx "
            "ON fatigue_reports(status, severity, reported_on)",
            # One owned mitigation against a report: a rest day, a
            # shortened duty, a referral. Done requires evidence in
            # the domain layer, for the same reason plan actions do.
            f"""
            CREATE TABLE fatigue_mitigations (
                {ms.REFERENCE_ID}
                report_id INTEGER NOT NULL
                    REFERENCES fatigue_reports(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN (
                    'rest_day', 'duty_swap', 'shortened_duty',
                    'roster_change', 'counselling', 'medical_referral',
                    'monitoring', 'other')),
                title TEXT NOT NULL,
                owner TEXT NOT NULL,
                due_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                    'open', 'in_progress', 'done', 'cancelled')),
                evidence TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                closed_by TEXT, closed_at TEXT
            )
            """,
            "CREATE INDEX fatigue_mitigations_report_idx "
            "ON fatigue_mitigations(report_id, status, due_on)",
            # Support after the bad day: an incident, a SPAD, an
            # assault, a fatality. The case tracks the human
            # response -- coordinator, phased return -- separately
            # from the investigation, which lives with the incident
            # and must never be the only record that someone was
            # looked after.
            f"""
            CREATE TABLE crew_support_cases (
                {ms.REFERENCE_ID}
                crew_id INTEGER NOT NULL REFERENCES crew_members(id),
                trigger_kind TEXT NOT NULL CHECK (trigger_kind IN (
                    'incident', 'spad', 'near_miss', 'assault',
                    'fatality', 'other')),
                incident_id INTEGER REFERENCES incidents(id),
                spad_id INTEGER REFERENCES spad_events(id),
                opened_on TEXT NOT NULL,
                coordinator TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                    'open', 'supporting', 'returned', 'closed')),
                return_to_work_on TEXT,
                phased_return_days INTEGER NOT NULL DEFAULT 0
                    CHECK (phased_return_days BETWEEN 0 AND 365),
                {ms.CREATED_BY_AT}
                closed_by TEXT, closed_at TEXT,
                outcome_note TEXT NOT NULL DEFAULT '',
                CHECK (return_to_work_on IS NULL
                    OR return_to_work_on >= opened_on),
                CHECK (trigger_kind <> 'spad' OR spad_id IS NOT NULL),
                CHECK (trigger_kind <> 'incident'
                    OR incident_id IS NOT NULL)
            )
            """,
            "CREATE INDEX crew_support_cases_crew_idx "
            "ON crew_support_cases(crew_id, status, opened_on)",
            # A scheduled welfare conversation and what it found.
            # Outcome is only stated once completed; a missed check
            # stays visible as missed rather than quietly vanishing,
            # because the members hardest to reach are the point.
            f"""
            CREATE TABLE welfare_checks (
                {ms.REFERENCE_ID}
                crew_id INTEGER NOT NULL REFERENCES crew_members(id),
                support_case_id INTEGER
                    REFERENCES crew_support_cases(id),
                incident_id INTEGER REFERENCES incidents(id),
                spad_id INTEGER REFERENCES spad_events(id),
                kind TEXT NOT NULL CHECK (kind IN (
                    'routine', 'post_incident', 'return_to_work',
                    'fatigue_follow_up', 'medical_review')),
                due_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN (
                    'scheduled', 'completed', 'missed', 'cancelled')),
                outcome TEXT CHECK (outcome IS NULL OR outcome IN (
                    'fit', 'fit_with_adjustments',
                    'temporarily_unfit', 'referred')),
                checker TEXT,
                completed_on TEXT,
                note TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                CHECK ((status = 'completed') = (outcome IS NOT NULL)),
                CHECK ((status = 'completed') = (completed_on IS NOT NULL))
            )
            """,
            "CREATE INDEX welfare_checks_crew_idx ON welfare_checks(crew_id, status, due_on)",
            "CREATE INDEX welfare_checks_due_idx ON welfare_checks(status, due_on)",
            # One observed competence judgement. Subject names what
            # was assessed where the kind needs it -- a route pair,
            # a traction kind -- and stays empty for general kinds.
            # A newer live row for the same member, kind and subject
            # supersedes the older in the domain layer; revoked rows
            # are a positive withdrawal, never a deletion.
            f"""
            CREATE TABLE competence_assessments (
                {ms.REFERENCE_ID}
                crew_id INTEGER NOT NULL REFERENCES crew_members(id),
                certification_id INTEGER
                    REFERENCES crew_certifications(id),
                kind TEXT NOT NULL CHECK (kind IN (
                    'route', 'traction', 'safety', 'rules',
                    'first_aid')),
                subject TEXT NOT NULL DEFAULT '',
                assessed_on TEXT NOT NULL,
                valid_until TEXT NOT NULL,
                assessor TEXT NOT NULL,
                result TEXT NOT NULL CHECK (result IN (
                    'competent', 'competent_with_development',
                    'not_yet_competent')),
                score_percent INTEGER
                    CHECK (score_percent IS NULL
                        OR score_percent BETWEEN 0 AND 100),
                status TEXT NOT NULL DEFAULT 'live' CHECK (status IN (
                    'live', 'superseded', 'revoked')),
                note TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                revoked_by TEXT, revoke_reason TEXT NOT NULL DEFAULT '',
                CHECK (valid_until > assessed_on)
            )
            """,
            "CREATE INDEX competence_assessments_crew_idx "
            "ON competence_assessments(crew_id, kind, status, valid_until)",
            "CREATE INDEX competence_assessments_expiry_idx "
            "ON competence_assessments(status, valid_until)",
        ),
    ),
)

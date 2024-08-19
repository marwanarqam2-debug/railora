"""Schema migration 59: performance and punctuality management.

Append-only; see migrations.py. Punctuality itself needs no table:
it is judged from the live running records and the service
register, so a measure can never disagree with the facts it
summarises. What needs storing is everything judged *about* those
facts -- the performance regime a route is held to over a period,
the attribution of delay minutes to a cause and a responsible
party, the improvement plan opened when a regime is breached and
its actions, and the regulatory pack that freezes one period's
measures for submission so a later correction cannot quietly
rewrite what the regulator was told.

Percentages are stored in tenths of a percent (955 is 95.5%) and
mean delay in tenths of a minute, the same exact-integer rule
money applies to cents: a target is never a float that rounds
differently on the way back out. Bonus and penalty rates are
integer USD cents per whole percentage point of PPM against
target, so a regime's money consequence is arithmetic, not
opinion. Attribution minutes are bounded by the delay they explain
in the domain layer, where the running record is in hand; the
schema bounds each row to a sane span and keeps one live row per
(record, cause, responsibility) so a split cannot be stated twice.
"""

from __future__ import annotations

from railora import migrations_sql as ms

_VOCAB_STATUS_DRAFT = ms.checked("status", "'draft', 'active', 'closed'", "draft")
_VOCAB_CAUSE_SIGNAL = ms.checked(
    "cause",
    "'signal', 'track', 'stock', 'crew', 'weather', 'passenger', 'congestion', "
    "'late_inbound', 'trespass', 'level_crossing', 'power', 'possession', "
    "'other'",
)
_VOCAB_RESPONSIBILITY_OPERATOR = ms.checked(
    "responsibility",
    "'operator', 'infrastructure', 'third_party', 'weather', 'passenger', 'shared'",
)

#: Scope columns the regime, plan and pack registers share: what
#: slice of the network the row judges. ``network`` carries no
#: code; ``route`` carries ``ORIGIN-DESTINATION``; ``station`` a
#: station code; ``service_kind`` a service kind.
_SCOPE_COLUMNS = """
                scope_kind TEXT NOT NULL CHECK (scope_kind IN (
                    'network', 'route', 'station', 'service_kind')),
                scope_code TEXT,"""

PERFORMANCE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        59,
        (
            # The yardstick: one regime holds one scope to stated
            # targets over one period. The PPM threshold is part
            # of the regime because a long-distance route judged
            # at ten minutes and a suburban route judged at five
            # are different promises; the target percents travel
            # with it so evaluation never borrows another regime's
            # numbers. A regime is drafted, activated for its
            # period, then closed; overlapping active regimes for
            # one scope are refused in the domain layer, where the
            # overlap can be named.
            f"""
            CREATE TABLE performance_regimes (
                {ms.REFERENCE_ID}
                name TEXT NOT NULL,{_SCOPE_COLUMNS}
                period_from TEXT NOT NULL,
                period_to TEXT NOT NULL,
                ppm_threshold_min INTEGER NOT NULL DEFAULT 5
                    CHECK (ppm_threshold_min BETWEEN 1 AND 60),
                target_right_time_tenths INTEGER NOT NULL
                    CHECK (target_right_time_tenths BETWEEN 0 AND 1000),
                target_ppm_tenths INTEGER NOT NULL
                    CHECK (target_ppm_tenths BETWEEN 0 AND 1000),
                max_cancellation_tenths INTEGER NOT NULL
                    CHECK (max_cancellation_tenths BETWEEN 0 AND 1000),
                max_mean_delay_tenths INTEGER NOT NULL
                    CHECK (max_mean_delay_tenths BETWEEN 0 AND 6000),
                bonus_cents_per_point INTEGER NOT NULL DEFAULT 0
                    CHECK (bonus_cents_per_point BETWEEN 0 AND 100000000),
                penalty_cents_per_point INTEGER NOT NULL DEFAULT 0
                    CHECK (penalty_cents_per_point BETWEEN 0 AND 100000000),
                {_VOCAB_STATUS_DRAFT}
                {ms.CREATED_BY_AT}
                activated_by TEXT, activated_at TEXT,
                closed_by TEXT, closed_at TEXT,
                CHECK (period_to >= period_from),
                CHECK ((scope_kind = 'network') = (scope_code IS NULL)),
                CHECK (target_ppm_tenths >= target_right_time_tenths)
            )
            """,
            (
                "CREATE INDEX performance_regimes_scope_idx "
                "ON performance_regimes(scope_kind, scope_code, status, period_from)"
            ),
            # Who owns the minutes. One row attributes part of one
            # running record's delay to a cause and a responsible
            # party; splits are several rows whose minutes sum to
            # at most the delay. The lifecycle is the argument:
            # proposed, then agreed or disputed, then final once
            # both sides stop arguing, or withdrawn when the
            # proposal was simply wrong. An incident link is
            # optional evidence, never a substitute for the
            # running record whose delay is being explained.
            f"""
            CREATE TABLE delay_attributions (
                {ms.REFERENCE_ID}
                running_record_id INTEGER NOT NULL
                    REFERENCES running_records(id),
                incident_id INTEGER REFERENCES incidents(id),
                {_VOCAB_CAUSE_SIGNAL}
                {_VOCAB_RESPONSIBILITY_OPERATOR}
                minutes INTEGER NOT NULL
                    CHECK (minutes BETWEEN 1 AND 1440),
                {
                ms.checked(
                    "status",
                    "'proposed', 'agreed', 'disputed', 'final', 'withdrawn'",
                    "proposed",
                )
            }
                {ms.NOTE}
                proposed_by TEXT NOT NULL, proposed_at TEXT NOT NULL,
                decided_by TEXT, decided_at TEXT,
                decision_note TEXT NOT NULL DEFAULT ''
            )
            """,
            (
                "CREATE UNIQUE INDEX delay_attributions_live_idx "
                "ON delay_attributions(running_record_id, cause, responsibility) "
                "WHERE status <> 'withdrawn'"
            ),
            (
                "CREATE INDEX delay_attributions_status_idx "
                "ON delay_attributions(status, responsibility, cause)"
            ),
            # The response to a breach: a plan names its scope,
            # owner, window and the measure it must move, with the
            # baseline frozen at opening so improvement is judged
            # against where things stood, not where memory says
            # they stood. The regime link is optional because a
            # plan may answer a trend rather than a formal breach.
            f"""
            CREATE TABLE improvement_plans (
                {ms.REFERENCE_ID}
                {ms.TITLE}
                regime_id INTEGER REFERENCES performance_regimes(id),{_SCOPE_COLUMNS}
                owner TEXT NOT NULL,
                starts_on TEXT NOT NULL,
                {ms.DUE_ON}
                {ms.checked("target_measure", "'right_time', 'ppm', 'cancellations', 'mean_delay'")}
                baseline_tenths INTEGER
                    CHECK (baseline_tenths BETWEEN 0 AND 100000),
                target_tenths INTEGER NOT NULL
                    CHECK (target_tenths BETWEEN 0 AND 100000),
                {ms.checked("status", "'draft', 'active', 'completed', 'abandoned'", "draft")}
                {ms.CREATED_BY_AT}
                {ms.CLOSED}
                outcome_note TEXT NOT NULL DEFAULT '',
                CHECK (due_on >= starts_on),
                CHECK ((scope_kind = 'network') = (scope_code IS NULL))
            )
            """,
            "CREATE INDEX improvement_plans_status_idx ON improvement_plans(status, due_on)",
            # One owned step of a plan. Evidence is required to
            # close an action done in the domain layer: "done"
            # without saying what changed is how plans complete
            # on paper while the trains stay late.
            f"""
            CREATE TABLE improvement_actions (
                {ms.REFERENCE_ID}
                plan_id INTEGER NOT NULL
                    REFERENCES improvement_plans(id) ON DELETE CASCADE,
                {ms.TITLE}
                owner TEXT NOT NULL,
                {ms.DUE_ON}
                {ms.checked("status", "'open', 'in_progress', 'done', 'cancelled'", "open")}
                evidence TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                closed_by TEXT, closed_at TEXT
            )
            """,
            (
                "CREATE INDEX improvement_actions_plan_idx "
                "ON improvement_actions(plan_id, status, due_on)"
            ),
            # The frozen submission. Measures are copied in at
            # preparation and checksummed, so what was sent to
            # the regulator stays exactly what was sent even if a
            # running record is corrected afterwards; the live
            # measures remain one query away for comparison. A
            # returned pack may be re-prepared as a new pack --
            # this row is the audit trail of the first attempt.
            f"""
            CREATE TABLE regulatory_packs (
                {ms.REFERENCE_ID}
                title TEXT NOT NULL,{_SCOPE_COLUMNS}
                period_from TEXT NOT NULL,
                period_to TEXT NOT NULL,
                {
                ms.checked(
                    "status",
                    "'draft', 'ready', 'submitted', 'accepted', 'returned'",
                    "draft",
                )
            }
                services INTEGER NOT NULL CHECK (services >= 0),
                cancelled INTEGER NOT NULL CHECK (cancelled >= 0),
                measured_arrivals INTEGER NOT NULL
                    CHECK (measured_arrivals >= 0),
                right_time_tenths INTEGER
                    CHECK (right_time_tenths BETWEEN 0 AND 1000),
                ppm_tenths INTEGER
                    CHECK (ppm_tenths BETWEEN 0 AND 1000),
                mean_delay_tenths INTEGER
                    CHECK (mean_delay_tenths BETWEEN -7200 AND 14400),
                total_delay_min INTEGER NOT NULL,
                attributed_minutes INTEGER NOT NULL
                    CHECK (attributed_minutes >= 0),
                compensation_cents INTEGER NOT NULL
                    CHECK (compensation_cents >= 0),
                checksum TEXT NOT NULL,
                prepared_by TEXT NOT NULL, prepared_at TEXT NOT NULL,
                submitted_by TEXT, submitted_at TEXT,
                decided_by TEXT, decided_at TEXT,
                decision_note TEXT NOT NULL DEFAULT '',
                CHECK (period_to >= period_from),
                CHECK (cancelled <= services),
                CHECK ((scope_kind = 'network') = (scope_code IS NULL))
            )
            """,
            (
                "CREATE INDEX regulatory_packs_period_idx "
                "ON regulatory_packs(period_from, period_to, status)"
            ),
        ),
    ),
)

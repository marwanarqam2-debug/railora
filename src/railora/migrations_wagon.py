"""Schema migration 61: wagon fleet and freight terminal operations.

Append-only; see migrations.py. A wagon was, until now, only a stock
unit with a capacity: the formation knew it could carry tonnes, but
nothing said what kind of wagon it was, whether its brakes matched
the train, whether it was fit to load, where it had been detained,
or how long its loaded and empty legs actually took. Terminals
likewise capped tonnage per day but had no handling slots, no
shunting links to the depot, and no demurrage clock of their own.

What needs storing is the fleet register proper (one profile per
wagon unit: type, tare, volume, brake and coupler, loading gauge,
owner, permitted hazards, inspection interval), the evidence that a
wagon is fit (inspections, defects, detentions), each loaded or
empty assignment between terminals with its planned and actual
dates, the terminal's handling slots and bookings, its shunting
links and jobs, demurrage assessed when a wagon outstays its free
time, the dangerous-goods segregation rules a consist is judged
against, and the service levels promised to freight customers with
their measured assessments.

Money is integer USD cents, weights whole kilograms, spans whole
days and clock windows whole minutes, the same exact-integer rule
the rest of the product applies. Cycle times, utilisation and
availability are judged live from assignments, detentions and
inspections, never stored, so a report can never disagree with the
dates it summarises.
"""

from __future__ import annotations

from railora import migrations_sql as ms

_VOCAB_WAGON_TYPE_OPEN = ms.checked(
    "wagon_type",
    "'open', 'covered', 'flat', 'tank', 'hopper', 'container', 'refrigerated', "
    "'bulk', 'car_carrier', 'timber'",
)
_VOCAB_BRAKE_SYSTEM_AIR = ms.checked(
    "brake_system", "'air', 'vacuum', 'electropneumatic', 'dual', 'none'", "air"
)
_VOCAB_COUPLER_KIND_SCREW = ms.checked(
    "coupler_kind", "'screw', 'automatic', 'buckeye', 'bar'", "screw"
)

_WAGON_FK = "unit_id INTEGER NOT NULL REFERENCES stock_units(id),"
_TERMINAL_FK = "terminal_code TEXT NOT NULL REFERENCES freight_terminals(code),"
_HAZARD = (
    "hazard_class TEXT NOT NULL DEFAULT 'none' CHECK (hazard_class IN "
    "('none', 'flammable', 'corrosive', 'toxic', 'explosive')),"
)


_OUTCOME = "outcome_note TEXT NOT NULL DEFAULT '',"
_CAPACITY = "capacity_wagons INTEGER NOT NULL CHECK (capacity_wagons BETWEEN 1 AND 500),"
_WINDOW = (
    "starts_min INTEGER NOT NULL CHECK (starts_min BETWEEN 0 AND 1439),\n"
    "                ends_min INTEGER NOT NULL CHECK (ends_min BETWEEN 1 AND 1440),"
)
_WINDOW_CHECK = "CHECK (ends_min > starts_min)"
_INSPECTION_KIND = ms.checked(
    "kind",
    "'periodic', 'pre_departure', 'brake_test', 'damage', 'overhaul', 'acceptance'",
)
_INSPECTION_RESULT = ms.checked("result", "'pass', 'conditional', 'fail'")
_DEFECT_CATEGORY = ms.checked(
    "category",
    "'brake', 'wheel', 'body', 'coupler', 'door', 'load_securing', 'lighting', 'other'",
)
_DEFECT_SEVERITY = ms.checked("severity", "'minor', 'major', 'critical'")
_DEFECT_STATUS = ms.checked("status", "'open', 'repairing', 'rectified', 'deferred'", "open")
_DETENTION_REASON = ms.checked(
    "reason",
    "'defect', 'inspection', 'customs', 'loading', 'damage', 'documentation', 'other'",
)
_DETENTION_STATUS = ms.checked("status", "'detained', 'released'", "detained")
_LOAD_STATE = ms.checked("load_state", "'loaded', 'empty'")
_ASSIGNMENT_STATUS = ms.checked(
    "status",
    "'planned', 'loaded', 'in_transit', 'arrived', 'unloading', 'released', 'cancelled'",
    "planned",
)
_SLOT_KIND = ms.checked("kind", "'loading', 'unloading', 'inspection', 'shunting'")
_SLOT_STATUS = ms.checked("status", "'open', 'closed', 'cancelled'", "open")
_BOOKING_STATUS = ms.checked("status", "'booked', 'completed', 'cancelled', 'no_show'", "booked")
_LINK_STATUS = ms.checked("status", "'open', 'closed'", "open")
_DIRECTION = ms.checked("direction", "'inbound', 'outbound', 'internal'")
_JOB_STATUS = ms.checked("status", "'planned', 'authorised', 'completed', 'cancelled'", "planned")
_DEMURRAGE_STATUS = ms.checked("status", "'assessed', 'waived', 'disputed', 'settled'", "assessed")
_HAZARD_A = ms.checked("hazard_a", "'flammable', 'corrosive', 'toxic', 'explosive'")
_HAZARD_B = ms.checked("hazard_b", "'flammable', 'corrosive', 'toxic', 'explosive'")
_RULE_KIND = ms.checked("rule", "'forbidden', 'separation'")
_RULE_STATUS = ms.checked("status", "'active', 'retired'", "active")
_SLA_METRIC = ms.checked("metric", "'on_time_percent', 'transit_days', 'wagon_supply_percent'")
_SLA_STATUS = ms.checked("status", "'active', 'suspended', 'ended'", "active")
_ASSESSMENT_STATUS = ms.checked(
    "status", "'assessed', 'acknowledged', 'disputed', 'settled'", "assessed"
)

WAGON_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        61,
        (
            # One profile per wagon stock unit. The unit row keeps
            # identity, capacity, gauge, height and status; the
            # profile says what sort of wagon it is and what it may
            # carry. Permitted hazards are a comma list judged in
            # the domain layer against the closed hazard vocabulary.
            f"""
            CREATE TABLE wagon_profiles (
                {_WAGON_FK}
                {_VOCAB_WAGON_TYPE_OPEN}
                tare_kg INTEGER NOT NULL DEFAULT 0
                    CHECK (tare_kg BETWEEN 0 AND 200000),
                volume_litres INTEGER NOT NULL DEFAULT 0
                    CHECK (volume_litres BETWEEN 0 AND 10000000),
                {_VOCAB_BRAKE_SYSTEM_AIR}
                {_VOCAB_COUPLER_KIND_SCREW}
                loading_gauge TEXT NOT NULL DEFAULT 'standard',
                owner_code TEXT REFERENCES freight_customers(code),
                permitted_hazards TEXT NOT NULL DEFAULT 'none',
                inspection_interval_days INTEGER NOT NULL DEFAULT 180
                    CHECK (inspection_interval_days BETWEEN 1 AND 3650),
                built_year INTEGER CHECK (built_year IS NULL
                    OR built_year BETWEEN 1900 AND 2100),
                {ms.CREATED_BY_AT}
                updated_by TEXT, updated_at TEXT,
                PRIMARY KEY (unit_id)
            )
            """,
            "CREATE INDEX wagon_profiles_type_idx ON wagon_profiles(wagon_type, brake_system)",
            "CREATE INDEX wagon_profiles_owner_idx ON wagon_profiles(owner_code)",
            # An inspection is evidence with a result and a next-due
            # date derived from the profile interval unless stated.
            # A failed or conditional result does not itself detain
            # the wagon; defects and detentions do that, explicitly.
            f"""
            CREATE TABLE wagon_inspections (
                {ms.REFERENCE_ID}
                {_WAGON_FK}
                {_INSPECTION_KIND}
                {ms.INSPECTED_BY}
                {_INSPECTION_RESULT}
                next_due_on TEXT NOT NULL,
                brake_force_kn INTEGER CHECK (brake_force_kn IS NULL
                    OR brake_force_kn BETWEEN 0 AND 10000),
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (next_due_on >= inspected_on)
            )
            """,
            (
                "CREATE INDEX wagon_inspections_unit_idx "
                "ON wagon_inspections(unit_id, inspected_on DESC)"
            ),
            "CREATE INDEX wagon_inspections_due_idx ON wagon_inspections(next_due_on, result)",
            # A defect found on a wagon, owned to a due date and
            # closed only with rectification evidence, or deferred
            # under a stated reason while remaining visible.
            f"""
            CREATE TABLE wagon_defects (
                {ms.REFERENCE_ID}
                {_WAGON_FK}
                inspection_id INTEGER REFERENCES wagon_inspections(id),
                {_DEFECT_CATEGORY}
                {_DEFECT_SEVERITY}
                {ms.DESCRIPTION}
                reported_on TEXT NOT NULL, due_on TEXT NOT NULL,
                {_DEFECT_STATUS}
                evidence TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                {ms.CLOSED}
                CHECK (due_on >= reported_on)
            )
            """,
            "CREATE INDEX wagon_defects_unit_idx ON wagon_defects(unit_id, status, severity)",
            "CREATE INDEX wagon_defects_due_idx ON wagon_defects(status, due_on)",
            # Detention: the wagon may not be assigned while held,
            # whoever holds it -- the railway for a defect, customs
            # for papers, the terminal for loading. Release is a
            # dated act by a named person, not a status edit.
            f"""
            CREATE TABLE wagon_detentions (
                {ms.REFERENCE_ID}
                {_WAGON_FK}
                terminal_code TEXT REFERENCES freight_terminals(code),
                {_DETENTION_REASON}
                authority TEXT NOT NULL, detained_on TEXT NOT NULL,
                {_DETENTION_STATUS}
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                released_on TEXT, released_by TEXT,
                CHECK (released_on IS NULL OR released_on >= detained_on)
            )
            """,
            (
                "CREATE INDEX wagon_detentions_unit_idx "
                "ON wagon_detentions(unit_id, status, detained_on)"
            ),
            # One loaded or empty movement of one wagon between two
            # terminals, optionally the wagon behind a freight flow
            # and for a named customer. Planned dates judge the
            # service level; actual dates judge the cycle time and
            # the demurrage clock. An empty leg carries no weight
            # and no hazard, enforced in the domain layer.
            f"""
            CREATE TABLE wagon_assignments (
                {ms.REFERENCE_ID}
                {_WAGON_FK}
                flow_id INTEGER REFERENCES freight_flows(id),
                customer_code TEXT REFERENCES freight_customers(code),
                origin_terminal TEXT NOT NULL
                    REFERENCES freight_terminals(code),
                destination_terminal TEXT NOT NULL
                    REFERENCES freight_terminals(code),
                {_LOAD_STATE}
                commodity TEXT NOT NULL DEFAULT '',
                {_HAZARD}
                weight_kg INTEGER NOT NULL DEFAULT 0
                    CHECK (weight_kg BETWEEN 0 AND 200000),
                planned_depart_on TEXT NOT NULL,
                planned_arrive_on TEXT NOT NULL,
                departed_on TEXT, arrived_on TEXT, released_on TEXT,
                {_ASSIGNMENT_STATUS}
                {ms.CREATED_BY_AT}
                CHECK (origin_terminal <> destination_terminal),
                CHECK (planned_arrive_on >= planned_depart_on),
                CHECK (arrived_on IS NULL OR departed_on IS NULL
                    OR arrived_on >= departed_on),
                CHECK (released_on IS NULL OR arrived_on IS NULL
                    OR released_on >= arrived_on)
            )
            """,
            (
                "CREATE INDEX wagon_assignments_unit_idx "
                "ON wagon_assignments(unit_id, status, planned_depart_on)"
            ),
            (
                "CREATE INDEX wagon_assignments_customer_idx "
                "ON wagon_assignments(customer_code, planned_arrive_on)"
            ),
            "CREATE INDEX wagon_assignments_flow_idx ON wagon_assignments(flow_id)",
            # A terminal handling slot: a dated clock window in
            # which a stated number of wagons can be loaded,
            # unloaded, inspected or shunted. Bookings consume the
            # capacity; the slot itself never overbooks.
            f"""
            CREATE TABLE terminal_handling_slots (
                {ms.REFERENCE_ID}
                {_TERMINAL_FK}
                slot_date TEXT NOT NULL,
                {_WINDOW}
                {_SLOT_KIND}
                {_CAPACITY}
                {_SLOT_STATUS}
                {ms.CREATED_BY_AT}
                {_WINDOW_CHECK}
            )
            """,
            (
                "CREATE INDEX terminal_slots_day_idx "
                "ON terminal_handling_slots(terminal_code, slot_date, kind)"
            ),
            f"""
            CREATE TABLE terminal_slot_bookings (
                {ms.REFERENCE_ID}
                slot_id INTEGER NOT NULL
                    REFERENCES terminal_handling_slots(id) ON DELETE CASCADE,
                assignment_id INTEGER REFERENCES wagon_assignments(id),
                {_WAGON_FK}
                {_BOOKING_STATUS}
                {ms.CREATED_BY_AT}
                {ms.CLOSED[:-1]}
            )
            """,
            "CREATE INDEX terminal_bookings_slot_idx ON terminal_slot_bookings(slot_id, status)",
            "CREATE INDEX terminal_bookings_unit_idx ON terminal_slot_bookings(unit_id, status)",
            # A shunting link joins a terminal to a depot or siding
            # with a wagon capacity and a length limit; jobs move
            # one wagon over it under named, qualified crew, with
            # second-person authorisation like depot shunt moves.
            f"""
            CREATE TABLE terminal_shunt_links (
                {ms.REFERENCE_ID}
                {_TERMINAL_FK}
                code TEXT NOT NULL, name TEXT NOT NULL,
                depot_code TEXT REFERENCES depots(code),
                {_CAPACITY}
                max_length_m INTEGER NOT NULL DEFAULT 0
                    CHECK (max_length_m BETWEEN 0 AND 10000),
                {_LINK_STATUS}
                {ms.CREATED_BY_AT}
                UNIQUE (terminal_code, code)
            )
            """,
            f"""
            CREATE TABLE terminal_shunt_jobs (
                {ms.REFERENCE_ID}
                link_id INTEGER NOT NULL REFERENCES terminal_shunt_links(id),
                {_WAGON_FK}
                {_DIRECTION}
                planned_on TEXT NOT NULL,
                {_WINDOW}
                driver_code TEXT NOT NULL, shunter_code TEXT NOT NULL,
                {_JOB_STATUS}
                reason TEXT NOT NULL DEFAULT '',
                {ms.CREATED_BY_AT}
                authorised_by TEXT, completed_by TEXT, completed_at TEXT,
                {_WINDOW_CHECK}
            )
            """,
            (
                "CREATE INDEX terminal_shunt_jobs_link_idx "
                "ON terminal_shunt_jobs(link_id, planned_on, status)"
            ),
            (
                "CREATE INDEX terminal_shunt_jobs_unit_idx "
                "ON terminal_shunt_jobs(unit_id, planned_on, status)"
            ),
            # Demurrage: free days after arrival, then a daily rate
            # until release. Assessed once per assignment, waived
            # only by a second person with a reason, settled or
            # disputed explicitly; the amount is frozen at assess.
            f"""
            CREATE TABLE demurrage_assessments (
                {ms.REFERENCE_ID}
                assignment_id INTEGER NOT NULL UNIQUE
                    REFERENCES wagon_assignments(id),
                {_TERMINAL_FK}
                free_days INTEGER NOT NULL CHECK (free_days BETWEEN 0 AND 90),
                chargeable_days INTEGER NOT NULL
                    CHECK (chargeable_days BETWEEN 0 AND 3650),
                rate_cents_per_day INTEGER NOT NULL
                    CHECK (rate_cents_per_day BETWEEN 0 AND 10000000),
                {ms.AMOUNT_NONNEG}
                assessed_on TEXT NOT NULL,
                {_DEMURRAGE_STATUS}
                {ms.CREATED_BY_AT}
                {ms.CLOSED}
                outcome_note TEXT NOT NULL DEFAULT ''
            )
            """,
            "CREATE INDEX demurrage_status_idx ON demurrage_assessments(status, assessed_on)",
            # Segregation rules as data, seeded with the pairs the
            # wagonload code enforced as a constant, so a consist
            # check and a load check read the same rules and an
            # operator can tighten them without a release. A rule
            # either forbids the pair in one consist or demands a
            # stated number of barrier wagons between them.
            f"""
            CREATE TABLE dg_segregation_rules (
                {ms.REFERENCE_ID}
                {_HAZARD_A}
                {_HAZARD_B}
                {_RULE_KIND}
                separation_wagons INTEGER NOT NULL DEFAULT 0
                    CHECK (separation_wagons BETWEEN 0 AND 50),
                {ms.NOTE}
                {_RULE_STATUS}
                {ms.CREATED_BY_AT}
                CHECK (hazard_a < hazard_b),
                CHECK (rule <> 'separation' OR separation_wagons >= 1)
            )
            """,
            (
                "CREATE UNIQUE INDEX dg_rules_pair_idx ON dg_segregation_rules"
                "(hazard_a, hazard_b) WHERE status = 'active'"
            ),
            (
                "INSERT INTO dg_segregation_rules(reference, hazard_a, hazard_b, "
                "rule, separation_wagons, note, status, created_by, created_at) VALUES "
                "('DGSEED0001', 'explosive', 'flammable', 'forbidden', 0, "
                "'seeded from wagonload segregation', 'active', 'system', "
                "'2026-01-01T00:00:00+00:00'), "
                "('DGSEED0002', 'corrosive', 'explosive', 'forbidden', 0, "
                "'seeded from wagonload segregation', 'active', 'system', "
                "'2026-01-01T00:00:00+00:00'), "
                "('DGSEED0003', 'explosive', 'toxic', 'forbidden', 0, "
                "'seeded from wagonload segregation', 'active', 'system', "
                "'2026-01-01T00:00:00+00:00'), "
                "('DGSEED0004', 'corrosive', 'flammable', 'forbidden', 0, "
                "'seeded from wagonload segregation', 'active', 'system', "
                "'2026-01-01T00:00:00+00:00')"
            ),
            # A service level promised to one freight customer,
            # optionally on one corridor: a metric, a target in
            # tenths (percent or days), and money per whole point
            # or day of miss, with a bonus for beating it.
            f"""
            CREATE TABLE freight_service_levels (
                {ms.REFERENCE_ID}
                customer_code TEXT NOT NULL
                    REFERENCES freight_customers(code),
                origin_terminal TEXT REFERENCES freight_terminals(code),
                destination_terminal TEXT REFERENCES freight_terminals(code),
                {_SLA_METRIC}
                target_tenths INTEGER NOT NULL
                    CHECK (target_tenths BETWEEN 0 AND 10000),
                penalty_cents_per_point INTEGER NOT NULL DEFAULT 0
                    CHECK (penalty_cents_per_point BETWEEN 0 AND 10000000),
                bonus_cents_per_point INTEGER NOT NULL DEFAULT 0
                    CHECK (bonus_cents_per_point BETWEEN 0 AND 10000000),
                starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
                {_SLA_STATUS}
                {ms.CREATED_BY_AT}
                CHECK (ends_on >= starts_on),
                CHECK (origin_terminal IS NULL OR destination_terminal IS NULL
                    OR origin_terminal <> destination_terminal)
            )
            """,
            (
                "CREATE INDEX freight_sla_customer_idx "
                "ON freight_service_levels(customer_code, status)"
            ),
            # One measured period against one service level: the
            # sample, the measured value in tenths, breaches, and
            # the penalty or bonus money the measurement earns.
            f"""
            CREATE TABLE freight_sla_assessments (
                {ms.REFERENCE_ID}
                sla_id INTEGER NOT NULL REFERENCES freight_service_levels(id),
                period_from TEXT NOT NULL, period_to TEXT NOT NULL,
                sample_count INTEGER NOT NULL CHECK (sample_count >= 0),
                measured_tenths INTEGER NOT NULL
                    CHECK (measured_tenths BETWEEN 0 AND 100000),
                breach_count INTEGER NOT NULL DEFAULT 0
                    CHECK (breach_count >= 0),
                penalty_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (penalty_cents >= 0),
                bonus_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (bonus_cents >= 0),
                {_ASSESSMENT_STATUS}
                {ms.CREATED_BY_AT}
                {ms.CLOSED}
                {_OUTCOME}
                CHECK (period_to >= period_from),
                UNIQUE (sla_id, period_from, period_to)
            )
            """,
            (
                "CREATE INDEX freight_sla_assessments_idx "
                "ON freight_sla_assessments(sla_id, period_from)"
            ),
        ),
    ),
)

"""Conditional families: a stated word and its companion field.

Beside the residual families: a status that claims a
register closed, cleared or lifted while the date that
proves it is absent (or the reverse), a scope that names
a section it does not carry, a kind whose measure or link
is missing, a pair of companion fields only one of which
is stated, a stop with neither arrival nor departure, an
approval nobody approved. Each pairing here carries an
equivalence CHECK in its migration, so a stored mismatch
arrived after the checks were dropped -- declared over
the column pairs the live schema exposes, counting only,
in a module sized under the guard from the start. A pair
is claimed only where every register holding both columns
declares the same equivalence, so an honest register
whose writer states the companion differently -- a
completed maintenance record, a departed wagon still in
transit -- is never flagged by a neighbour's rule.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Status dates, by the spelling each register uses: a
# programme, defect or trespass report closed, a crossing
# event cleared, an allocation settled, a structure watch
# stood down, a restriction lifted, a validator repaired.
# Each migration CHECKs the status and its date together:
# the word is stated exactly when the date is. A closed
# register with no closed date cannot be aged, and a
# lifted date beside a live restriction lifts it in every
# report that reads the date while the register counts it
# in force.
STATUS_DATES = {
    ("status", "closed_on"): ("closed", True),
    ("status", "cleared_on"): ("cleared", True),
    ("status", "settled_on"): ("settled", True),
    ("status", "stood_down_on"): ("stood_down", True),
    ("status", "lifted_on"): ("lifted", True),
    ("status", "repaired_on"): ("repaired", True),
}


def status_date_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Lifecycle statuses and their proving dates, apart.

    A restriction's lifted date is CHECKed present
    exactly when its status says lifted, a defect's
    closed date exactly when closed. A stored mismatch
    is a status advanced by hand without its date, or a
    date written against a register still in force, yet
    a board reading either half plans against a closure
    that never happened or misses one that did while
    the register counts the row stated. Warning beside
    the inverted deadline: the row stays addressable,
    only its stated ending cannot be read.
    """
    return core._paired_family(
        store, schema, tuple(STATUS_DATES), core._value_equivalence(STATUS_DATES)
    )


# Status actors, by the spelling each register uses: a
# weather notice or reading withdrawn by somebody, a
# diagram swap applied by somebody. Each migration
# CHECKs the status and its actor together, so a
# withdrawn notice nobody withdrew is an attribution
# the audit trail cannot answer for.
STATUS_ACTORS = {
    ("status", "withdrawn_by"): ("withdrawn", True),
    ("status", "applied_by"): ("applied", True),
}


def status_actor_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Lifecycle statuses and their acting actor, apart.

    A notice's withdrawn-by is CHECKed present exactly
    when its status says withdrawn, a swap's applied-by
    exactly when applied. A stored mismatch withdraws a
    notice in every status list while naming nobody who
    withdrew it, or names an actor for a swap the
    register still counts pending. Warning beside the
    blank actor: the row stays addressable, only its
    stated action cannot be attributed.
    """
    return core._paired_family(
        store, schema, tuple(STATUS_ACTORS), core._value_equivalence(STATUS_ACTORS)
    )


# Scope targets, by the spelling each register uses: a
# network-scoped plan, regime or pack carries no scope
# code, while a section- or station-scoped hazard
# carries exactly the section or station it scopes.
# Each migration CHECKs the scope word against its
# target, so a mismatch scopes work to nowhere, or to
# a place the scope word denies.
SCOPE_TARGETS = {
    ("scope_kind", "scope_code"): ("network", False),
    ("scope", "section_id"): ("section", True),
    ("scope", "station_code"): ("station", True),
}


def scope_target_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Scope words and the target they scope, apart.

    A regime scoped to the network is CHECKed to carry
    no scope code, a hazard scoped to a section to
    carry that section. A stored mismatch is a plan
    scoped everywhere and somewhere at once, yet a
    board grouping by scope code files it under a
    place its scope word never stated while the
    register counts it scoped. Warning beside the
    blank classification: the row stays addressable,
    only its stated reach cannot be read.
    """
    return core._paired_family(
        store, schema, tuple(SCOPE_TARGETS), core._value_equivalence(SCOPE_TARGETS)
    )


# Remedial dates, by the spelling the inspection
# registers use: no remedial work means no due date,
# remedial work done means a done date. Each migration
# CHECKs both equivalences, so a mismatch is a remedy
# owed with no date to chase, or a completion nobody
# recorded as done.
REMEDIAL_DATES = {
    ("remedial_status", "remedial_due_on"): ("none", False),
    ("remedial_status", "remedial_done_on"): ("done", True),
}


def remedial_date_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Remedial statuses and their due or done dates, apart.

    An inspection's remedial due date is CHECKed absent
    exactly when no remedy is owed, its done date
    present exactly when the remedy is done. A stored
    mismatch leaves a defect board chasing a remedy
    with no due date, or reading a completion the
    status still counts outstanding, while the
    register counts the inspection stated. Warning
    beside the status date: the row stays addressable,
    only its stated remedy cannot be planned against.
    """
    return core._paired_family(
        store, schema, tuple(REMEDIAL_DATES), core._value_equivalence(REMEDIAL_DATES)
    )


# Area targets, by the spelling each register uses: a
# facility or retail cleaning inspection names the
# facility or unit it inspected, a platform crowd count
# names its platform. Each migration CHECKs the area
# word against its target, so a mismatch counts a
# crowd on no platform, or cleans a unit it denies.
AREA_TARGETS = {
    ("area", "facility_code"): ("facility", True),
    ("area", "platform"): ("platform", True),
    ("area", "retail_unit_code"): ("retail", True),
}


def area_target_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Area words and the target they name, apart.

    A crowd count's platform is CHECKed present
    exactly when its area says platform, a cleaning
    inspection's facility exactly when its area says
    facility. A stored mismatch is a count taken
    somewhere the register refuses to say, yet a board
    grouping by platform files it apart from every
    platform total while the register counts it taken.
    Warning beside the scope target: the row stays
    addressable, only its stated place cannot be read.
    """
    return core._paired_family(
        store, schema, tuple(AREA_TARGETS), core._value_equivalence(AREA_TARGETS)
    )


# Kind measures, by the spelling each register uses: a
# gauge restriction states its height, an overhead
# section its contact height, a fuel delivery its unit
# price, a cross-passage system its spacing. Each
# migration CHECKs the kind word against its measure,
# so a mismatch is a restriction with nothing to
# restrict against. The speed and axle-load kinds stay
# out: their measures are stated honestly beside other
# kinds in neighbouring registers.
KIND_MEASURES = {
    ("kind", "max_height_mm"): ("gauge", True),
    ("kind", "contact_height_mm"): ("overhead", True),
    ("kind", "unit_price_cents_per_litre"): ("delivery", True),
    ("system", "spacing_m"): ("cross_passage", True),
}


def kind_measure_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Kind words and the measure they declare, apart.

    A restriction's gauge height is CHECKed present
    exactly when its kind says gauge, a delivery's
    unit price exactly when its kind says delivery. A
    stored mismatch prices a movement that is not a
    delivery, or restricts a gauge it never states,
    while the register counts the row classified.
    Warning beside the area target: the row stays
    addressable, only its stated measure cannot be
    judged against.
    """
    return core._paired_family(
        store, schema, tuple(KIND_MEASURES), core._value_equivalence(KIND_MEASURES)
    )


# Conditional links, by the spelling each register
# uses: a service leg names its service, a penalty
# outcome its penalty reference, a valid ticket result
# carries no reason. Each migration CHECKs the word
# against its link, so a mismatch is a leg running no
# service, or a penalty nobody can collect.
CONDITIONAL_LINKS = {
    ("leg_kind", "service_id"): ("service", True),
    ("outcome", "penalty_reference"): ("penalty", True),
    ("result", "reason"): ("valid", False),
}


def conditional_link_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Kind, outcome and result words and their links, apart.

    A diagram leg's service is CHECKed present exactly
    when its leg kind says service, a ticket outcome's
    penalty reference exactly when the outcome says
    penalty. A stored mismatch diagrams a service leg
    no timetable holds, or fines a passenger against
    a reference that was never issued, while the
    register counts the row stated. Warning beside
    the kind measure: the row stays addressable, only
    its stated link cannot be followed.
    """
    return core._paired_family(
        store, schema, tuple(CONDITIONAL_LINKS), core._value_equivalence(CONDITIONAL_LINKS)
    )


# Companion pairs, by the spellings the registers use:
# a facility's opening and closing minutes, a station's
# staffed window, an event's date and minute, an
# actor and the stamp of their action. Each migration
# CHECKs the pair stated together or not at all, so a
# lone half is a window with one end, or an action
# with a time and nobody who took it.
COMPANION_PAIRS = (
    ("opens_min", "closes_min"),
    ("staffed_from_min", "staffed_to_min"),
    ("cleared_on", "cleared_min"),
    ("departed_on", "departed_min"),
    ("ended_on", "ended_min"),
    ("isolated_on", "isolated_min"),
    ("lifted_on", "lifted_min"),
    ("planned_out_on", "planned_out_min"),
    ("resolved_on", "resolved_min"),
    ("closed_by", "closed_min"),
    ("completed_by", "completed_end_min"),
    ("applied_by", "applied_at"),
    ("published_by", "published_at"),
)


def companion_pair_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Companion fields stated one without the other.

    A facility's closing minute is CHECKed present
    exactly when its opening minute is, a swap's
    applied-at exactly when its applied-by is. A
    stored lone half opens a facility that never
    closes, or stamps an action nobody took, yet a
    board reading the stated half plans against a
    window with one end while the register counts it
    stated. Warning beside the status actor: the row
    stays addressable, only its stated pair cannot
    be read whole.
    """
    return core._paired_family(store, schema, COMPANION_PAIRS, core._presence_mismatch)


# Either-or pairs, by the spellings the registers use:
# a stop states an arrival, a departure or both; a
# component life states kilometres, days or both.
# Each migration CHECKs at least one present, so a
# pair with neither is a stop no train calls at, or
# a life nothing bounds.
EITHER_OR_PAIRS = (
    ("arrival_min", "departure_min"),
    ("life_km", "life_days"),
)


def either_or_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Either-or fields stated as neither.

    A stop's arrival and departure are CHECKed not
    both absent, a component's life kilometres and
    days the same. A stored pair with neither is a
    call no timetable can time and a life no renewal
    can fall due against, while each register counts
    the row stated. Error beside the identical pair:
    no board can read the row as the call or the
    bound it claims to be.
    """
    return core._paired_family(store, schema, EITHER_OR_PAIRS, core._both_absent)


def approval_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Approvals stated with nobody who approved them.

    Registers that carry an approver CHECK an approved
    status against a named approver, in the spellings
    each migration states. A stored approval with the
    approver absent or blank is authority nobody
    exercised, yet every board filtering on approved
    spends, possesses or publishes against it while
    the register counts the decision taken. Error
    beside the blank actor: the row's stated authority
    cannot be answered for, so the answer is partial.
    """
    return core._paired_family(
        store,
        schema,
        (("status", "approved_by"),),
        lambda status, approver: (
            f"\"{status}\" = 'approved' AND trim(coalesce(\"{approver}\", '')) = ''"
        ),
    )


# (family name, severity, runner) for the conditional
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
CONDITION_FAMILIES = (
    ("status_date_mismatch", "warning", status_date_checks),
    ("status_actor_mismatch", "warning", status_actor_checks),
    ("scope_target_mismatch", "warning", scope_target_checks),
    ("remedial_date_mismatch", "warning", remedial_date_checks),
    ("area_target_mismatch", "warning", area_target_checks),
    ("kind_measure_mismatch", "warning", kind_measure_checks),
    ("conditional_link_mismatch", "warning", conditional_link_checks),
    ("companion_pair_mismatch", "warning", companion_pair_checks),
    ("either_or_missing", "error", either_or_checks),
    ("approval_without_approver", "error", approval_checks),
)

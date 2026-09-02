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

from collections.abc import Callable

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


def _equivalence_runner(
    stated: dict[tuple[str, str], tuple[str, bool]],
) -> Callable[[Store, core.Schema], list[values.Report]]:
    """One conditional family over its declared pairs, stated once.

    The seven equivalence families differ only in the pairs
    they declare above; stating the runner once keeps each
    family its table and the comment that justifies it,
    rather than a restated walk per family.
    """

    def runner(store: Store, schema: core.Schema) -> list[values.Report]:
        return core._paired_family(store, schema, tuple(stated), core._value_equivalence(stated))

    return runner


status_date_checks = _equivalence_runner(STATUS_DATES)
status_actor_checks = _equivalence_runner(STATUS_ACTORS)
scope_target_checks = _equivalence_runner(SCOPE_TARGETS)
remedial_date_checks = _equivalence_runner(REMEDIAL_DATES)
area_target_checks = _equivalence_runner(AREA_TARGETS)
kind_measure_checks = _equivalence_runner(KIND_MEASURES)
conditional_link_checks = _equivalence_runner(CONDITIONAL_LINKS)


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

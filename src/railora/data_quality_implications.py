"""Implication families: a stated word and what it owes.

Beside the conditional families: where those judge an
equivalence -- a closed status exactly when its closed
date is stated -- these judge one direction only. An
escalated case owes its reason, a surrendered permit its
surrender date, a bridge its span, a result that is not
a pass its findings, an invoice line exactly one of the
things it bills, a window that closes after it opens.
Each implication here is a CHECK in its migration, so a
stored breach arrived after the checks were dropped --
declared over the column pairs and groups the live
schema exposes, counting only, in a module sized under
the guard from the start. A pair is claimed only where
every register holding both columns declares the same
implication, so an honest register whose writer states
the companion differently -- a structure closure whose
limit is never null, an asset inspection whose severity
owes no findings -- is never flagged by a neighbour's
rule.
"""

from __future__ import annotations

from collections.abc import Callable

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# A declared implication: the words that trigger it, what
# the companion must then be, and whether the words named
# are instead the ones that excuse it.
Implication = tuple[tuple[str, ...], str, bool]


def _implication_runner(
    stated: dict[tuple[str, str], Implication],
) -> core.Runner:
    return core._paired_runner(stated, core._word_requires(stated))


# Status reasons, by the spelling each register uses: a
# vulnerable case escalated for a reason, a dispatch held
# for a reason, a case reunited with somebody. Each
# migration CHECKs the word against a non-blank reason,
# so a breach is a decision every board acts on -- the
# case escalated, the dispatch held -- with the grounds
# nowhere recorded.
STATUS_REASONS: dict[tuple[str, str], Implication] = {
    ("status", "escalation_reason"): (("escalated",), "nonblank", False),
    ("status", "hold_reason"): (("held",), "nonblank", False),
    ("status", "reunited_with"): (("reunited",), "nonblank", False),
}


# Status evidence, by the spelling each register uses: a
# permit surrendered on a date, a dispatch dispatched at
# a minute, a tranche confirmed or drawn by somebody, a
# charge invoiced or paid against a reference, a case
# reunited at a minute, a drill completed in a duration.
# Each migration CHECKs the word against its evidence;
# the converse stays unjudged, because a surrender date
# beside a reinstated permit is the owning register's
# history, not this family's breach.
STATUS_EVIDENCE: dict[tuple[str, str], Implication] = {
    ("status", "surrendered_on"): (("surrendered",), "present", False),
    ("status", "dispatched_min"): (("dispatched",), "present", False),
    ("status", "confirmed_by"): (("confirmed", "drawn"), "present", False),
    ("status", "invoice_reference"): (("invoiced", "paid"), "present", False),
    ("status", "found_min"): (("reunited",), "present", False),
    ("status", "duration_min"): (("completed",), "present", False),
}


# Kind requirements, by the spelling each register uses:
# a retaining wall states its height, a bridge or
# viaduct its span, a tunnel, bridge or viaduct its
# clearance, a scour or flood watch its river level and
# threshold, a neutral section no feeder at all. Each
# migration CHECKs the kind against its measure; a
# closure's limit stays out, because a structure closure
# states its limit honestly where a weather closure
# forbids one.
KIND_REQUIREMENTS: dict[tuple[str, str], Implication] = {
    ("kind", "height_m"): (("retaining_wall",), "present", False),
    ("kind", "span_m"): (("bridge", "viaduct"), "present", False),
    ("kind", "clearance_mm"): (("tunnel", "bridge", "viaduct"), "present", False),
    ("kind", "river_level_mm"): (("scour", "flood"), "present", False),
    ("kind", "threshold_mm"): (("scour", "flood"), "present", False),
    ("kind", "feeder_code"): (("neutral",), "absent", False),
}


# Trigger links, by the spelling each register uses: a
# support case triggered by an incident or a spad names
# it, a stabling or maintenance leg names its depot.
# Each migration CHECKs the trigger word against its
# link, so a breach is support owed to an event nobody
# can open, or a leg stabling nowhere.
TRIGGER_LINKS: dict[tuple[str, str], Implication] = {
    ("trigger_kind", "incident_id"): (("incident",), "present", False),
    ("trigger_kind", "spad_id"): (("spad",), "present", False),
    ("leg_kind", "depot_code"): (("stabling", "maintenance"), "present", False),
}


# Explanation requirements, by the spelling each register
# uses: a result that is not a pass states its findings,
# damage that is not none its description. Each
# migration CHECKs the excusing word against a non-blank
# explanation, so a breach is a failure recorded with
# nothing said about what failed. An asset inspection's
# severity stays out: its register declares no such
# CHECK, and a major severity with blank findings is
# that register's own judgement.
EXPLANATIONS: dict[tuple[str, str], Implication] = {
    ("result", "findings"): (("pass",), "nonblank", True),
    ("damage", "description"): (("none",), "nonblank", True),
}


status_reason_checks = _implication_runner(STATUS_REASONS)
status_evidence_checks = _implication_runner(STATUS_EVIDENCE)
kind_requirement_checks = _implication_runner(KIND_REQUIREMENTS)
trigger_link_checks = _implication_runner(TRIGGER_LINKS)
explanation_checks = _implication_runner(EXPLANATIONS)


def _group_family(
    store: Store,
    schema: core.Schema,
    groups: tuple[tuple[str, ...], ...],
    condition: Callable[[tuple[str, ...]], str],
) -> list[values.Report]:
    """One check family over declared column groups, stated once.

    An invoice line naming exactly one of consignment,
    flow or lease, an action naming at least one of its
    hazard, incident or review: the group is the unit,
    not the pair, so the walk matches tables holding
    every column of a group and findings spell the group
    joined, beside the pair spelling.
    """
    return core._count_family(
        store,
        [
            (table, "+".join(group), condition(group))
            for group in groups
            for table, columns in schema.items()
            if all(column in columns for column in group)
        ],
    )


def _present_count(group: tuple[str, ...]) -> str:
    """How many of a group are stated, as a SQL sum."""
    return " + ".join(f'("{column}" IS NOT NULL)' for column in group)


def _not_exactly_one(group: tuple[str, ...]) -> str:
    """A group stated as none, or as more than one."""
    return f"({_present_count(group)}) <> 1"


def _none_present(group: tuple[str, ...]) -> str:
    """A group stated as none of its members."""
    return f"({_present_count(group)}) = 0"


# Exactly-one groups, by the spellings the register uses:
# a freight invoice line bills a consignment, a flow or
# a lease, exactly one of the three. The migration
# CHECKs the count, so a line naming none bills nothing
# and a line naming two bills the same money twice.
EXACTLY_ONE_GROUPS = (("consignment_id", "flow_id", "lease_id"),)


def exactly_one_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Groups stated as none, or as more than one.

    A freight invoice line is CHECKed to name exactly
    one of its consignment, flow or lease. A stored line
    naming none is revenue no customer owes, and one
    naming two is the same charge counted against two
    contracts, while the register counts it billed.
    Error beside the duplicate key: no board can read
    the line as the single billing it claims to be.
    """
    return _group_family(store, schema, EXACTLY_ONE_GROUPS, _not_exactly_one)


# At-least-one groups, by the spellings the registers
# use: a safety action answers a hazard, an incident or
# a review; a seasonal plan states a weather threshold
# and a mitigation. Each migration CHECKs at least one
# present, so a group with none is an action answering
# nothing, or a plan that triggers on nothing and does
# nothing when it triggers.
AT_LEAST_ONE_GROUPS = (
    ("hazard_id", "incident_id", "review_id"),
    (
        "adhesion_risk_at_least",
        "temp_at_least_tenths",
        "temp_at_most_tenths",
        "gust_at_least_kmh",
        "precip_at_least_tenths_mm",
    ),
    ("speed_cap_kmh", "extra_minutes_per_leg", "treatment_interval_days"),
)


def at_least_one_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Groups stated as none of their members.

    A safety action is CHECKed to name its hazard,
    incident or review, a seasonal plan to state a
    threshold and a mitigation. A stored group with none
    is work tracked against no cause, or a plan no
    weather can trigger, while each register counts the
    row stated. Error beside the either-or pair: the
    row cannot be read as the answer it claims to be.
    """
    return _group_family(store, schema, AT_LEAST_ONE_GROUPS, _none_present)


# Minute windows, by the spellings the registers use: a
# facility and a staffed profile close strictly after
# they open, while a path window, a correction, a
# finding, a repair and a dispatch may land in the same
# minute they start from. Each migration CHECKs its
# order, so these claimed pairs -- not clock pairs in
# general, which may run past midnight -- are judged.
STRICT_WINDOWS = (
    ("opens_min", "closes_min"),
    ("staffed_from_min", "staffed_to_min"),
)
ORDERED_WINDOWS = (
    ("earliest_min", "latest_min"),
    ("checked_min", "corrected_min"),
    ("reported_min", "found_min"),
    ("failed_min", "repaired_min"),
    ("ready_min", "dispatched_min"),
)


def inverted_window_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Minute windows stated closing before they open.

    A facility's closing minute is CHECKed after its
    opening, a correction at or after its check, a
    dispatch at or after its readiness. A stored window
    running backwards is a facility that closes before
    it opens and a correction made before the check it
    corrects, yet every board subtracting the pair
    publishes a negative duration while the register
    counts the window stated. Warning beside the
    companion pair: the row stays addressable, only its
    stated window cannot be read forwards.
    """
    return core._paired_family(
        store, schema, STRICT_WINDOWS, core._ordered_pair(strict=True)
    ) + core._paired_family(store, schema, ORDERED_WINDOWS, core._ordered_pair(strict=False))


# Event date pairs, by the spellings the registers use:
# a defect or trespass report closed after its report, a
# work completed after its plan, a proposal decided
# after its proposal, an asset inspected, renewed or
# removed after its installation, a supply or lift
# restored after it occurred or started, a wagon
# released after its detention or arrival. Each
# migration CHECKs the order; equal dates stay unjudged,
# as a same-day closure is stated honestly.
EVENT_DATE_PAIRS = (
    ("reported_on", "closed_on"),
    ("planned_on", "completed_on"),
    ("proposed_on", "decided_on"),
    ("installed_on", "last_inspected_on"),
    ("installed_on", "last_renewed_on"),
    ("installed_on", "removed_on"),
    ("occurred_on", "restored_on"),
    ("started_on", "restored_on"),
    ("detained_on", "released_on"),
    ("arrived_on", "released_on"),
)


def inverted_event_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Event dates stated before the day they follow.

    A defect's closure is CHECKed no earlier than its
    report, a component's removal no earlier than its
    installation, a wagon's release no earlier than its
    detention. A stored event before its cause is a
    year written a digit short, yet a board ageing the
    work from the pair publishes a negative age while
    the register counts it closed, removed or released.
    Warning beside the inverted deadline: the row stays
    addressable, only its stated history runs backwards.
    """
    return core._paired_family(store, schema, EVENT_DATE_PAIRS, core._inverted_date_pair)


# Measure order pairs, by the spellings the registers
# use: a gust at least its wind, an advance window's
# maximum at least its minimum, a punctuality target's
# ppm figure at least its right-time figure. Each
# migration CHECKs the order, so a stored pair running
# backwards is a reading no instrument states and a
# window no booking can satisfy.
MEASURE_ORDER_PAIRS = (
    ("wind_kmh", "gust_kmh"),
    ("advance_min_days", "advance_max_days"),
    ("target_right_time_tenths", "target_ppm_tenths"),
)


def measure_order_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Ordered measures stated running backwards.

    A reading's gust is CHECKed at least its wind, a
    fare's advance maximum at least its minimum, a
    regime's ppm target at least its right-time target.
    A stored pair inverted is a gust calmer than the
    wind it gusts from and a booking window that closes
    before it opens, yet boards reading the pair plan
    against both figures while the register counts them
    stated. Warning beside the part and whole: only the
    owning register can say which figure was mistyped.
    """
    return core._paired_family(store, schema, MEASURE_ORDER_PAIRS, core._ordered_pair(strict=False))


# (family name, severity, runner) for the implication
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the conditional runners.
IMPLICATION_FAMILIES = (
    ("status_reason_missing", "warning", status_reason_checks),
    ("status_evidence_missing", "warning", status_evidence_checks),
    ("kind_requirement_missing", "warning", kind_requirement_checks),
    ("trigger_link_missing", "warning", trigger_link_checks),
    ("explanation_missing", "warning", explanation_checks),
    ("exactly_one_link", "error", exactly_one_checks),
    ("at_least_one_link", "error", at_least_one_checks),
    ("inverted_window_minute", "warning", inverted_window_checks),
    ("inverted_event_date", "warning", inverted_event_checks),
    ("measure_order_inverted", "warning", measure_order_checks),
)

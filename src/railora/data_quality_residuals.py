"""Residual families: the declared shapes no neighbour states.

Beside the amount families: a signed pricing adjustment
outside its span, an early running earlier than any register
declares, a compensation tier no ladder states, an amount
that must be positive stated as zero, a vocabulary column
recorded as blank or padded, a part larger than its whole,
a pair whose ends are the same, a deadline before its start.
Each column here carries a CHECK in its migration, so a
stored value outside it arrived after the checks were
dropped -- declared over the column shapes the live schema
exposes, counting only, in a module sized under the guard
from the start. Where a neighbour already judges one side
of a shape, this leaf judges only the side left over.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# The signed basis points: a pricing adjustment CHECKed
# -9000..20000 and never zero, the one basis-point column
# the share family deliberately leaves alone because a
# negative adjustment is a discount and one past 10000 a
# surcharge larger than the fare. What remains is the
# adjustment outside even that span, and the zero rule
# that adjusts nothing.
ADJUSTMENT_SPAN = (-9000, 20000)

_is_adjustment = core._named("adjustment_bp")


def adjustment_bp_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Pricing adjustments outside the signed span declared.

    A dynamic pricing rule's adjustment is CHECKed
    -9000..20000 basis points and never zero, the span
    pricing boards state a surcharge or discount against.
    A stored adjustment past it is a percent written as
    basis points, yet a board reading the figure prices
    the train at three times its fare while the register
    counts the rule stated; a zero adjustment is a rule
    that fires and changes nothing. Warning beside the
    basis points: the rule stays addressable, only its
    stated adjustment cannot be priced against.
    """
    return core._shaped_family(
        store, schema, _is_adjustment, core._outside_span_or_zero(*ADJUSTMENT_SPAN)
    )


# Early running, by the floor each signed column declares:
# a predicted delay to -720 minutes, a pack's mean delay
# to -7200 tenths. The delay family judges delay_min past
# its widest ceiling and the regime family mean delay
# tenths past theirs; the signed families beside them
# leave the negative side alone because early is a fact.
# What remains is earlier than any register can mean.
DELAY_FLOOR = -720
MEAN_DELAY_FLOOR = -7200

_is_delay = core._named("delay_min")
_is_mean_delay = core._named("mean_delay_tenths")


def early_delay_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Delays earlier than the signed floor declared.

    A prediction's delay is CHECKed -720..1440 minutes,
    the earliest a service can honestly run, and no other
    delay register declares a wider negative side. A
    stored delay below the floor is seconds written as
    minutes, yet a punctuality board reading the figure
    averages a train that arrived yesterday into today's
    mean while the register counts it predicted. Warning
    beside the delay ceiling: the record stays
    addressable, only its stated earliness cannot be
    averaged.
    """
    return core._shaped_family(store, schema, _is_delay, core._below_floor(DELAY_FLOOR))


def early_mean_delay_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Mean delays earlier than the signed floor declared.

    A regulatory pack's mean delay is CHECKed -7200..14400
    tenths, twelve hours early to a day late, the span
    regime boards average a period against. A stored mean
    below the floor is hundredths in a tenths column, yet
    a board reading the figure passes a regime on
    earliness no service ran while the register counts
    the pack prepared. Warning beside the regime tenths:
    the pack stays addressable, only its stated mean
    cannot be judged against.
    """
    return core._shaped_family(
        store, schema, _is_mean_delay, core._below_floor(MEAN_DELAY_FLOOR)
    )


# Compensation tiers: the bare percent column is CHECKed
# to the set 25, 50, 100 -- a quarter, a half or the whole
# fare -- so the percent family, which claims the
# suffixed spellings, never sees it. A tier between the
# stated ones is a ladder no policy declares.
COMPENSATION_PERCENTS = (25, 50, 100)

_is_compensation_percent = core._named("percent")


def compensation_percent_checks(
    store: Store, schema: core.Schema
) -> list[values.Report]:
    """Compensation percents outside the declared tier set.

    A compensation claim's percent is CHECKed to 25, 50
    or 100, the tiers delay boards pay against. A stored
    40 is a tier no ladder states, yet a board reading
    the figure pays it as if a policy had declared it
    while the register counts the claim filed. Warning
    beside the percents: the claim stays addressable,
    only its stated tier cannot be paid against.
    """
    return core._shaped_family(
        store,
        schema,
        _is_compensation_percent,
        core._not_in_values(COMPENSATION_PERCENTS),
    )


# Amounts that must be positive, by spelling: an hourly
# rate, a catering unit price, a voucher's value and a
# monthly rent are each CHECKed above zero, and a
# component life in kilometres the same. The money and
# quantity families judge each below zero; what remains
# is the zero that states a rate, a price, a value, a
# rent or a life of nothing. A bare price_cents stays
# out: some registers honestly state it at zero.
POSITIVE_COLUMNS = (
    "hourly_cents",
    "unit_price_cents",
    "value_cents",
    "rent_cents_monthly",
    "life_km",
)

_is_positive = core._named(*POSITIVE_COLUMNS)


def _at_zero(column: str) -> str:
    """Exactly zero: the side the negative families leave."""
    return f'"{column}" = 0'


def positive_amount_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Positive amounts stated as zero.

    A pay rate's hourly cents, a voucher's value cents
    and a lease's monthly rent are each CHECKed above
    zero, the amounts payroll, loyalty and letting boards
    state a claim against. A stored zero rate pays a
    shift at nothing, a zero voucher redeems against
    nothing and a zero rent lets a unit for nothing,
    while each register counts the row stated. Warning
    beside the minimum: the row stays addressable, only
    its stated amount cannot be claimed against.
    """
    return core._shaped_family(store, schema, _is_positive, _at_zero)


# Vocabulary spellings no neighbour claims: an outage
# cause, a bridge-strike damage, a feed format, a
# dangerous-goods hazard pair, a wagon load state, a
# service-level metric, a robustness rating, an
# inspection regime, a segregation rule, a hazard scope.
# Each is CHECKed to a word list with no blank member.
# The bare level spelling stays out: it is a protection
# level integer in one register and a watch level word
# in another, so neither a numeric nor a text predicate
# can judge the spelling honestly.
VOCABULARY_COLUMNS = (
    "cause",
    "damage",
    "format",
    "hazard_a",
    "hazard_b",
    "load_state",
    "metric",
    "rating",
    "regime",
    "rule",
    "scope",
)

_is_vocabulary = core._named(*VOCABULARY_COLUMNS)


def blank_vocabulary_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Vocabulary columns filled in with blank text.

    An outage states its cause, a strike its damage and
    a hazard its scope, each from a CHECK vocabulary
    with no blank member, and boards group by exactly
    that word. A blank cause claims the outage was
    classified and records none of it, so it falls out
    of every per-cause list while the register counts
    it opened. Warning beside the blank classification:
    the row is readable, only its stated word is
    missing.
    """
    return core._shaped_family(store, schema, _is_vocabulary, core._blank_text)


def padded_vocabulary_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Vocabulary spellings padded with whitespace.

    A ``' fault'`` outage passes presence, yet no board
    filtering on ``fault`` will ever list it, and the
    cause is replanned as if power faults had none while
    the register counts the cause stated. The
    vocabularies are CHECKed exact, so a padded spelling
    arrived after the checks were dropped. Error beside
    the padded classification: word-based reports lose
    the row while totals keep counting it classified,
    the grouping lie at register scale.
    """
    return core._shaped_family(store, schema, _is_vocabulary, core._padded_text)


# Part and whole pairs, by the spellings the registers
# use: cancelled of services, invalid of checked,
# firm of capacity, evacuated of participants, minimum
# of total buffer, regenerated of quantity, remaining
# of points, reorder of capacity. Each migration
# CHECKs the part no larger than the whole; a stored
# part past it counts more than there was.
PART_WHOLE_PAIRS = (
    ("services", "cancelled"),
    ("checked_count", "invalid_count"),
    ("capacity_kw", "firm_capacity_kw"),
    ("participants", "evacuated"),
    ("total_buffer_min", "min_buffer_min"),
    ("quantity_milli", "regenerated_milli"),
    ("points", "remaining"),
    ("capacity_milli_litres", "reorder_milli_litres"),
    ("capacity_kg", "reorder_kg"),
)


def part_exceeds_whole_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Parts larger than the whole they are part of.

    A pack's cancelled services are CHECKed no more than
    its services, a survey's invalid tickets no more
    than its checked, a lot's remaining points no more
    than its points. A stored part past its whole is a
    cumulative total written as one period, yet a board
    reading the figure cancels more trains than ran
    while the register counts the pack prepared.
    Warning beside the tallies: the row stays
    addressable, only its stated part cannot be read
    against its whole.
    """
    return core._paired_family(
        store,
        schema,
        PART_WHOLE_PAIRS,
        lambda whole, part: (
            f'"{whole}" IS NOT NULL AND "{part}" IS NOT NULL AND "{part}" > "{whole}"'
        ),
    )


def _equal_pair(start: str, end: str) -> str:
    """Pair ends stated as the same end twice, stated once.

    A journey's origin and destination, a requester and
    authoriser: equal non-blank ends state the movement
    or check to itself. An unset end stays unjudged.
    """
    return (
        f'"{start}" IS NOT NULL AND "{end}" IS NOT NULL '
        f'AND trim("{start}") <> \'\' AND "{start}" = "{end}"'
    )


# Pair ends that must differ, by the spellings the
# registers use: a journey's origin and destination, a
# section's ends, a flow's terminals, a requester and
# authoriser, a swap's units, a route's signals, a
# shunt's driver and shunter, a swap's roads and crew.
# Each migration CHECKs the ends apart; equal ends
# state a journey, a section or a handover to itself.
IDENTICAL_PAIRS = (
    ("origin_code", "destination_code"),
    ("from_code", "to_code"),
    ("origin_terminal", "destination_terminal"),
    ("requested_by", "authorised_by"),
    ("out_unit_id", "in_unit_id"),
    ("from_signal", "to_signal"),
    ("driver_code", "shunter_code"),
    ("from_road_id", "to_road_id"),
    ("from_crew_id", "to_crew_id"),
)


def identical_pair_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Pair ends stated as the same end twice.

    A ticket's origin and destination are CHECKed
    apart, a section's ends apart, a degraded
    authorisation's requester and authoriser apart --
    the separation is the fact each register exists to
    state. A stored pair with equal ends sells a
    journey to its own origin, or authorises a request
    by its own requester, while the register counts it
    stated. Error beside the duplicate key: no board
    can read the pair as the movement or the check it
    claims to be. An unset end stays unjudged.
    """
    return core._paired_family(store, schema, IDENTICAL_PAIRS, _equal_pair)


# Deadline pairs, by the spellings the registers use:
# an expiry after its issue, imposition, earning,
# check, joining, fitting or audit; a validity after
# its assessment; a due date after its issue, report
# or start; a remedial, next or review due after its
# report, inspection or assessment; a planned arrival
# after its departure. Each migration CHECKs the
# deadline no earlier than its start, so a stored
# deadline before it expired before it began. Equal
# dates stay unjudged: one restriction honestly
# expires the day it is imposed, by its minute.
DEADLINE_PAIRS = (
    ("issued_on", "expires_on"),
    ("imposed_on", "expires_on"),
    ("earned_on", "expires_on"),
    ("checked_on", "expires_on"),
    ("joined_on", "expires_on"),
    ("fitted_on", "expires_on"),
    ("audited_on", "expires_on"),
    ("assessed_on", "valid_until"),
    ("issued_on", "due_on"),
    ("reported_on", "due_on"),
    ("starts_on", "due_on"),
    ("reported_on", "remedial_due_on"),
    ("inspected_on", "next_due_on"),
    ("assessed_on", "next_review_on"),
    ("planned_depart_on", "planned_arrive_on"),
)


def inverted_deadline_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Deadlines stated before the day they run from.

    A certificate's expiry is CHECKed after its issue,
    a defect's remedial due after its report, a
    wagon's next due after its inspection. A stored
    deadline before its start is a year written a
    digit short, yet a board reading the figure calls
    the certificate expired before it was issued while
    the register counts it held. Warning beside the
    inverted date range: the row stays addressable,
    only its stated deadline cannot be planned
    against. An unset deadline is a stated fact.
    """
    return core._paired_family(store, schema, DEADLINE_PAIRS, core._inverted_date_pair)


# (family name, severity, runner) for the residual
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
RESIDUAL_FAMILIES = (
    ("adjustment_bp_out_of_range", "warning", adjustment_bp_checks),
    ("early_delay_out_of_range", "warning", early_delay_checks),
    ("early_mean_delay_out_of_range", "warning", early_mean_delay_checks),
    ("compensation_percent_out_of_range", "warning", compensation_percent_checks),
    ("positive_amount_out_of_range", "warning", positive_amount_checks),
    ("blank_vocabulary_spelling", "warning", blank_vocabulary_checks),
    ("padded_vocabulary_spelling", "error", padded_vocabulary_checks),
    ("part_exceeds_whole", "warning", part_exceeds_whole_checks),
    ("identical_pair_ends", "error", identical_pair_checks),
    ("inverted_deadline_date", "warning", inverted_deadline_checks),
)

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

_family = core._shaped_family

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
    return _family(store, schema, _is_adjustment, core._outside_span_or_zero(*ADJUSTMENT_SPAN))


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
    return _family(store, schema, _is_delay, core._below_floor(DELAY_FLOOR))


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
    return _family(store, schema, _is_mean_delay, core._below_floor(MEAN_DELAY_FLOOR))


# Compensation tiers: the bare percent column is CHECKed
# to the set 25, 50, 100 -- a quarter, a half or the whole
# fare -- so the percent family, which claims the
# suffixed spellings, never sees it. A tier between the
# stated ones is a ladder no policy declares.
COMPENSATION_PERCENTS = (25, 50, 100)

_is_compensation_percent = core._named("percent")


def compensation_percent_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Compensation percents outside the declared tier set.

    A compensation claim's percent is CHECKed to 25, 50
    or 100, the tiers delay boards pay against. A stored
    40 is a tier no ladder states, yet a board reading
    the figure pays it as if a policy had declared it
    while the register counts the claim filed. Warning
    beside the percents: the claim stays addressable,
    only its stated tier cannot be paid against.
    """
    return _family(
        store, schema, _is_compensation_percent, core._not_in_values(COMPENSATION_PERCENTS)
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
    return _family(store, schema, _is_positive, _at_zero)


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
)

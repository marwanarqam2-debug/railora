"""Amount families: stated amounts past their declared top.

Beside the count families: a capital amount past the
ceiling every money register declares, an appraisal
ratio in tenths past its span, a scaled energy total
past the meter's top. Each column here carries a CHECK
span in its migration, so a stored value past it
arrived after the checks were dropped -- declared over
the column shapes the live schema exposes, counting
only, in a module sized under the guard from the
start. Where a negative side already belongs to the
money, minute, measure or tenths family claiming the
column, this leaf judges only the top; a declared
minimum no neighbour states is judged here beside it.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

# Capital and maintenance money, by the widest ceiling
# each spelling declares: amount, budget, estimated,
# estimated cost and actual cents each to 100000000000,
# narrower registers stating less. The negative side
# stays with negative_money where its tokens claim the
# spelling, and signed amount columns keep their sign;
# this family judges only the top a funding board sums.
MONEY_CEILINGS = {
    "amount_cents": 100000000000,
    "budget_cents": 100000000000,
    "estimated_cents": 100000000000,
    "estimated_cost_cents": 100000000000,
    "actual_cents": 100000000000,
}

_is_money_amount = core._named(*MONEY_CEILINGS)
_family = core._shaped_family


def money_amount_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Money amounts past the widest ceiling declared.

    A programme's budget, a candidate's estimated cost
    and a structure's actual cents are each CHECKed to
    100000000000 at their widest, the ceiling funding
    boards state a portfolio against. A stored amount
    past it is whole units in a cents column, yet a
    funding board reading the figure commits a century
    of capital to one scheme while the register counts
    it appraised. Warning beside the money: the scheme
    stays addressable, only its stated amount cannot
    be funded against.
    """
    return _family(store, schema, _is_money_amount, core._past_named_ceilings(MONEY_CEILINGS))


# Appraisal tenths, by the widest ceiling each spelling
# declares: baseline, benefit-cost, measured and target
# tenths each to 100000, the freight target stating
# less. The negative side stays with tenths_out_of_range,
# whose suffix claims each spelling.
APPRAISAL_CEILINGS = {
    "baseline_tenths": 100000,
    "benefit_cost_tenths": 100000,
    "measured_tenths": 100000,
    "target_tenths": 100000,
}

_is_appraisal_tenths = core._named(*APPRAISAL_CEILINGS)


def appraisal_tenths_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Appraisal tenths past the widest ceiling declared.

    An improvement plan's baseline and target, a
    candidate's benefit-cost ratio and a freight
    measurement are each CHECKed to 100000 tenths at
    their widest, the span appraisal boards rank a
    scheme against. A stored ratio past the ceiling is
    hundredths in a tenths column, yet a board reading
    the figure funds the scheme ahead of every honest
    rival while the register counts it appraised.
    Warning beside the tenths: the scheme stays
    addressable, only its stated ratio cannot be
    ranked against.
    """
    return _family(
        store, schema, _is_appraisal_tenths, core._past_named_ceilings(APPRAISAL_CEILINGS)
    )


# Performance regime tenths, by the ceiling each column
# declares: cancellations to 1000, mean delay allowed
# to 6000, mean delay measured to 14400. The negative
# side stays with tenths_out_of_range, whose suffix
# claims each spelling; this family judges the top a
# regime board breaches against.
REGIME_CEILINGS = {
    "max_cancellation_tenths": 1000,
    "max_mean_delay_tenths": 6000,
    "mean_delay_tenths": 14400,
}

_is_regime_tenths = core._named(*REGIME_CEILINGS)


def regime_tenths_checks(store: Store, schema: core.Schema) -> list[values.Report]:
    """Regime tenths past the ceiling each column declares.

    A performance regime's cancellation cap is CHECKed
    to 1000 tenths, its mean-delay cap to 6000 and a
    measured mean delay to 14400, the ceilings breach
    boards judge a period against. A stored cap past
    its ceiling is a share no service can breach, yet
    a board reading the figure passes a regime that
    failed every passenger while the register counts
    it governed. Warning beside the tenths: the regime
    stays addressable, only its stated cap cannot be
    breached against.
    """
    return _family(store, schema, _is_regime_tenths, core._past_named_ceilings(REGIME_CEILINGS))


# (family name, severity, runner) for the amount
# families, in catalogue order, extended into
# SHAPE_FAMILIES by railora.data_quality_shapes beside
# the shape runners.
AMOUNT_FAMILIES = (
    ("money_amount_out_of_range", "warning", money_amount_checks),
    ("appraisal_tenths_out_of_range", "warning", appraisal_tenths_checks),
    ("regime_tenths_out_of_range", "warning", regime_tenths_checks),
)

"""Demurrage: the arrival-to-release clock, assessed once and frozen.

Free days run first, then a daily rate in integer cents. Assessment
happens once, on a released assignment, and the amount is frozen so
the money a customer argues about is the money that was assessed.
Waiving takes a second person and a reason; disputing and settling
are explicit acts with their own audit entries.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import railora.errors as errors
from railora import records, values, wagon_cycles
from railora.records import insert_register, money_fields
from railora.store import Store

DEMURRAGE_STATUSES = ("assessed", "waived", "disputed", "settled")
_DEMURRAGE_TRANSITIONS: errors.Transitions = {
    "assessed": ("waived", "disputed", "settled"),
    "disputed": ("waived", "settled"),
    "waived": (),
    "settled": (),
}
DEFAULT_FREE_DAYS = 2
DEFAULT_RATE_CENTS_PER_DAY = 2500


@dataclass(frozen=True)
class Demurrage(records.ReferencedRecord):
    id: int
    reference: str
    assignment_reference: str
    unit_code: str
    customer_code: str | None
    terminal_code: str
    free_days: int
    chargeable_days: int
    rate_cents_per_day: int
    amount_cents: int
    assessed_on: str
    status: str
    created_by: str
    closed_by: str | None
    outcome_note: str

    presentation_drop_extra = ("rate_cents_per_day", "amount_cents")
    presentation_money = (
        ("amount", "amount_cents"),
        ("rate_per_day", "rate_cents_per_day"),
    )


_DEMURRAGE_SELECT = (
    "SELECT d.id, d.reference, a.reference AS assignment_reference, "
    "u.code AS unit_code, a.customer_code, d.terminal_code, d.free_days, "
    "d.chargeable_days, d.rate_cents_per_day, d.amount_cents, d.assessed_on, "
    "d.status, d.created_by, d.closed_by, d.outcome_note "
    "FROM demurrage_assessments d "
    "JOIN wagon_assignments a ON a.id = d.assignment_id "
    "JOIN stock_units u ON u.id = a.unit_id "
)
_demurrage_from_row = records.row_factory(Demurrage)
get_demurrage = records.reference_getter(
    _DEMURRAGE_SELECT + "WHERE d.reference = ?",
    _demurrage_from_row,
    "demurrage assessment",
)
list_demurrage = records.list_factory(
    _DEMURRAGE_SELECT,
    _demurrage_from_row,
    "d.assessed_on DESC, d.reference",
    (
        records.choice_filter("status", "d.status", DEMURRAGE_STATUSES, field="status"),
        records.code_filter("terminal_code", "d.terminal_code", field="terminal code"),
        records.code_filter("customer_code", "a.customer_code", field="customer code"),
    ),
)


def demurrage_quote(
    assignment: wagon_cycles.WagonAssignment,
    *,
    free_days: int = DEFAULT_FREE_DAYS,
    rate_cents_per_day: int = DEFAULT_RATE_CENTS_PER_DAY,
    as_of: str | None = None,
) -> values.Report:
    """Chargeable days and money for an assignment, assessed or not."""
    free = values.int_range(free_days, "free_days", 0, 90)
    rate = values.int_range(rate_cents_per_day, "rate_cents_per_day", 0, 10000000)
    if assignment.arrived_on is None:
        raise errors.StateError(
            f"assignment {assignment.reference} has not arrived; no demurrage clock",
            code="demurrage_not_arrived",
        )
    end_text = assignment.released_on or as_of
    if end_text is None:
        raise errors.StateError(
            "demurrage needs a release date or an as-of date",
            code="demurrage_open_clock",
        )
    end = values.parse_date(end_text, field="as-of date")
    arrived = date.fromisoformat(assignment.arrived_on)
    if end < arrived:
        raise errors.ConflictError(
            "as-of date is before arrival", code="demurrage_dates"
        )
    dwell = (end - arrived).days
    chargeable = max(0, dwell - free)
    return {
        "assignment": assignment.reference,
        "wagon": assignment.unit_code,
        "terminal": assignment.destination_terminal,
        "arrived_on": assignment.arrived_on,
        "released_on": assignment.released_on,
        "as_of": end.isoformat(),
        "dwell_days": dwell,
        "free_days": free,
        "chargeable_days": chargeable,
        **money_fields(rate_per_day=rate, amount=chargeable * rate),
    }


def assess_demurrage(
    store: Store,
    actor: str | None,
    assignment_reference: str,
    *,
    free_days: int = DEFAULT_FREE_DAYS,
    rate_cents_per_day: int = DEFAULT_RATE_CENTS_PER_DAY,
    assessed_on: str | None = None,
) -> Demurrage:
    """Assess demurrage once, on a released assignment, amount frozen."""
    assessed = (
        values.parse_date(assessed_on, field="assessed date")
        if assessed_on
        else date.today()
    )
    with store.mutation(actor) as who:
        assignment = wagon_cycles.get_assignment(store, assignment_reference)
        if assignment.status != "released":
            raise errors.StateError(
                f"assignment {assignment.reference} is {assignment.status}; "
                "demurrage assesses on release",
                code="demurrage_not_released",
            )
        quote = demurrage_quote(
            assignment, free_days=free_days, rate_cents_per_day=rate_cents_per_day
        )
        existing = store.fetchone(
            "SELECT reference FROM demurrage_assessments WHERE assignment_id = ?",
            (assignment.id,),
        )
        if existing is not None:
            raise errors.ConflictError(
                f"{existing['reference']} already assesses this assignment",
                code="demurrage_already_assessed",
            )
        reference = records.new_reference(store, "demurrage_assessments", "DEM")
        insert_register(
            store,
            who,
            "demurrage_assessments",
            (
                "wagon.demurrage_assess",
                "demurrage_assessment",
                reference,
                f"{assignment.reference} {quote['amount']}",
            ),
            reference,
            assignment_id=assignment.id,
            terminal_code=assignment.destination_terminal,
            free_days=records.as_int(quote["free_days"]),
            chargeable_days=records.as_int(quote["chargeable_days"]),
            rate_cents_per_day=records.as_int(quote["rate_per_day_cents"]),
            amount_cents=records.as_int(quote["amount_cents"]),
            assessed_on=assessed.isoformat(),
        )
    return get_demurrage(store, reference)


def transition_demurrage(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> Demurrage:
    """Waive (second person, reason), dispute or settle an assessment."""
    outcome = values.optional_text(note, field="note", max_length=500)
    if target == "waived" and not outcome:
        raise errors.ConflictError(
            "demurrage is waived only with a reason", code="demurrage_waiver_reason"
        )

    def guard(who: str, assessment: Demurrage, wanted: str) -> None:
        if wanted == "waived":
            errors.second_person(
                who, assessment.created_by, "demurrage is waived by a second person"
            )

    demurrage_assessment_spec = records.TransitionSpec(
        statuses=DEMURRAGE_STATUSES,
        transitions=_DEMURRAGE_TRANSITIONS,
        table="demurrage_assessments",
        label="demurrage",
        action_prefix="wagon.demurrage",
        entity="demurrage_assessment",
    )
    return demurrage_assessment_spec.move(
        store,
        actor,
        target,
        lambda: get_demurrage(store, reference),
        lambda row, _wanted: row.assignment_reference,
        guard,
        records.closing_extra(outcome),
    )

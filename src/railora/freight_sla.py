"""Freight customer service levels: promised, measured, settled.

A service level is a promise to one freight customer, optionally on
one corridor: on-time percent, mean transit days, or wagon-supply
percent, a target in exact tenths, and money per whole point or
day of miss with a bonus for beating it. Assessment measures a
period from the wagon assignments themselves -- planned against
actual arrival for on-time, departed to arrived for transit,
planned departures that actually departed for supply -- so the
number a customer is billed or credited on is the number the
operation produced, with its sample stated beside it.

An assessment is frozen once made, acknowledged or disputed by
the customer conversation, then settled; a period is assessed
once per service level, so re-running a report can never restate
money already argued over.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import (
    freight_terminals,
    invoicing_customers,
    records,
    values,
    wagon_cycles,
)
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso

METRICS = ("on_time_percent", "transit_days", "wagon_supply_percent")
# Whether a higher measured value is better, per metric.
_HIGHER_BETTER = {"on_time_percent": True, "transit_days": False, "wagon_supply_percent": True}
SLA_STATUSES = ("active", "suspended", "ended")
ASSESSMENT_STATUSES = ("assessed", "acknowledged", "disputed", "settled")
_ASSESSMENT_TRANSITIONS: Transitions = {
    "assessed": ("acknowledged", "disputed", "settled"),
    "acknowledged": ("disputed", "settled"),
    "disputed": ("settled",),
    "settled": (),
}


@dataclass(frozen=True)
class ServiceLevel(records.ReferencedRecord):
    id: int
    reference: str
    customer_code: str
    origin_terminal: str | None
    destination_terminal: str | None
    metric: str
    target_tenths: int
    penalty_cents_per_point: int
    bonus_cents_per_point: int
    starts_on: str
    ends_on: str
    status: str
    created_by: str

    presentation_drop_extra = (
        "target_tenths",
        "penalty_cents_per_point",
        "bonus_cents_per_point",
    )

    def presentation_extra(self) -> values.Report:
        return {
            "target": round(self.target_tenths / 10, 1),
            "target_tenths": self.target_tenths,
            **records.money_presentation(
                penalty_per_point=self.penalty_cents_per_point,
                bonus_per_point=self.bonus_cents_per_point,
            ),
        }


_sla_from_row = records.row_factory(ServiceLevel)
get_sla = records.reference_getter(
    "SELECT * FROM freight_service_levels WHERE reference = ?", _sla_from_row, "service level"
)
list_slas = records.list_factory(
    "SELECT * FROM freight_service_levels ",
    _sla_from_row,
    "customer_code, reference",
    (
        records.code_filter("customer_code", "customer_code", field="customer code"),
        records.choice_filter("status", "status", SLA_STATUSES, field="status"),
        records.choice_filter("metric", "metric", METRICS, field="metric"),
    ),
)


@dataclass(frozen=True)
class SlaDraft:
    customer_code: str
    metric: str
    target_tenths: int
    starts_on: str
    ends_on: str
    origin_terminal: str | None = None
    destination_terminal: str | None = None
    penalty_cents_per_point: int = 0
    bonus_cents_per_point: int = 0


def create_sla(store: Store, actor: str | None, draft: SlaDraft) -> ServiceLevel:
    """Promise a service level; one live promise per customer metric corridor."""
    metric = values.require_choice(draft.metric, METRICS, field="metric")
    target = values.int_range(draft.target_tenths, "target_tenths", 0, 10000)
    if metric != "transit_days" and target > 1000:
        raise ConflictError(
            f"a {metric} target is a percent, at most 100.0", code="sla_target_percent"
        )
    penalty = values.int_range(
        draft.penalty_cents_per_point, "penalty_cents_per_point", 0, 10000000
    )
    bonus = values.int_range(draft.bonus_cents_per_point, "bonus_cents_per_point", 0, 10000000)
    starts = values.parse_date(draft.starts_on, field="start date")
    ends = values.parse_date(draft.ends_on, field="end date")
    if ends < starts:
        raise ConflictError("service level ends before it starts", code="sla_dates")
    with store.mutation(actor) as who:
        customer = invoicing_customers.get_customer(store, draft.customer_code)
        if customer.status != "active":
            raise StateError(f"customer {customer.code} is suspended", code="customer_suspended")
        origin = (
            freight_terminals.get_terminal(store, draft.origin_terminal).code
            if draft.origin_terminal
            else None
        )
        destination = (
            freight_terminals.get_terminal(store, draft.destination_terminal).code
            if draft.destination_terminal
            else None
        )
        if origin is not None and origin == destination:
            raise ConflictError("service level corridor is one terminal", code="sla_corridor")
        clash = store.fetchone(
            "SELECT reference FROM freight_service_levels WHERE customer_code = ? "
            "AND metric = ? AND status = 'active' "
            "AND COALESCE(origin_terminal, '') = COALESCE(?, '') "
            "AND COALESCE(destination_terminal, '') = COALESCE(?, '') "
            "AND starts_on <= ? AND ? <= ends_on",
            (
                customer.code,
                metric,
                origin,
                destination,
                ends.isoformat(),
                starts.isoformat(),
            ),
        )
        if clash is not None:
            raise ConflictError(
                f"{clash['reference']} already promises {metric} to {customer.code} "
                "over this period",
                code="sla_overlap",
            )
        reference = records.new_reference(store, "freight_service_levels", "SLA")
        store.insert_audited(
            who,
            "INSERT INTO freight_service_levels(reference, customer_code, "
            "origin_terminal, destination_terminal, metric, target_tenths, "
            "penalty_cents_per_point, bonus_cents_per_point, starts_on, ends_on, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                customer.code,
                origin,
                destination,
                metric,
                target,
                penalty,
                bonus,
                starts.isoformat(),
                ends.isoformat(),
            ),
            ("wagon.sla_create", "freight_service_level", reference, f"{customer.code} {metric}"),
        )
    return get_sla(store, reference)


def set_sla_status(store: Store, actor: str | None, reference: str, status: str) -> ServiceLevel:
    wanted = values.require_choice(status, SLA_STATUSES, field="status")
    with store.mutation(actor) as who:
        sla = get_sla(store, reference)
        if sla.status == wanted:
            raise StateError(
                f"service level {sla.reference} is already {wanted}", code="sla_unchanged"
            )
        if sla.status == "ended":
            raise StateError(f"service level {sla.reference} has ended", code="sla_ended")
        store.execute("UPDATE freight_service_levels SET status = ? WHERE id = ?", (wanted, sla.id))
        store.audit(who, f"wagon.sla_{wanted}", "freight_service_level", sla.reference, sla.metric)
    return get_sla(store, reference)


def _sample(
    store: Store, sla: ServiceLevel, first: date, last: date
) -> list[wagon_cycles.WagonAssignment]:
    return [
        leg
        for leg in wagon_cycles.list_assignments(store, customer_code=sla.customer_code)
        if leg.status != "cancelled"
        and first.isoformat() <= leg.planned_arrive_on <= last.isoformat()
        and (sla.origin_terminal is None or leg.origin_terminal == sla.origin_terminal)
        and (
            sla.destination_terminal is None or leg.destination_terminal == sla.destination_terminal
        )
    ]


def measure(store: Store, sla: ServiceLevel, from_date: str, to_date: str) -> values.Report:
    """Measured tenths, sample and breaches for a period, unassessed."""
    first, last = values.year_range(from_date, to_date)
    legs = _sample(store, sla, first, last)
    if sla.metric == "on_time_percent":
        judged = [leg for leg in legs if leg.arrived_on is not None]
        breaches = [leg for leg in judged if (leg.late_days or 0) > 0]
        measured = round((len(judged) - len(breaches)) * 1000 / len(judged)) if judged else 0
        sample = len(judged)
    elif sla.metric == "transit_days":
        judged = [leg for leg in legs if leg.transit_days is not None]
        total = sum(leg.transit_days or 0 for leg in judged)
        measured = round(total * 10 / len(judged)) if judged else 0
        breaches = [leg for leg in judged if (leg.transit_days or 0) * 10 > sla.target_tenths]
        sample = len(judged)
    else:
        judged = legs
        supplied = [leg for leg in legs if leg.departed_on is not None]
        breaches = [leg for leg in legs if leg.departed_on is None]
        measured = round(len(supplied) * 1000 / len(legs)) if legs else 0
        sample = len(legs)
    higher = _HIGHER_BETTER[sla.metric]
    gap_tenths = (sla.target_tenths - measured) if higher else (measured - sla.target_tenths)
    whole_points = max(0, gap_tenths) // 10
    beat_points = max(0, -gap_tenths) // 10
    return {
        **values.range_fields(first, last),
        "sla": sla.reference,
        "customer": sla.customer_code,
        "metric": sla.metric,
        "target": round(sla.target_tenths / 10, 1),
        "measured": round(measured / 10, 1),
        "measured_tenths": measured,
        "sample_count": sample,
        "breach_count": len(breaches),
        "breaches": [leg.reference for leg in breaches],
        "met": gap_tenths <= 0 and sample > 0,
        "penalty_cents": whole_points * sla.penalty_cents_per_point,
        "bonus_cents": beat_points * sla.bonus_cents_per_point if sample else 0,
        "partial": sample == 0 or gap_tenths > 0,
    }


@dataclass(frozen=True)
class SlaAssessment(records.ReferencedRecord):
    id: int
    reference: str
    sla_reference: str
    customer_code: str
    metric: str
    period_from: str
    period_to: str
    sample_count: int
    measured_tenths: int
    breach_count: int
    penalty_cents: int
    bonus_cents: int
    status: str
    created_by: str
    closed_by: str | None
    outcome_note: str

    presentation_drop_extra = ("measured_tenths", "penalty_cents", "bonus_cents")

    def presentation_extra(self) -> values.Report:
        return {
            "measured": round(self.measured_tenths / 10, 1),
            "measured_tenths": self.measured_tenths,
            **records.money_presentation(penalty=self.penalty_cents, bonus=self.bonus_cents),
            "net_cents": self.bonus_cents - self.penalty_cents,
        }


_ASSESSMENT_SELECT = (
    "SELECT a.id, a.reference, s.reference AS sla_reference, s.customer_code, "
    "s.metric, a.period_from, a.period_to, a.sample_count, a.measured_tenths, "
    "a.breach_count, a.penalty_cents, a.bonus_cents, a.status, a.created_by, "
    "a.closed_by, a.outcome_note FROM freight_sla_assessments a "
    "JOIN freight_service_levels s ON s.id = a.sla_id "
)
_assessment_from_row = records.row_factory(SlaAssessment)
get_assessment = records.reference_getter(
    _ASSESSMENT_SELECT + "WHERE a.reference = ?", _assessment_from_row, "SLA assessment"
)
list_assessments = records.list_factory(
    _ASSESSMENT_SELECT,
    _assessment_from_row,
    "a.period_from DESC, a.reference",
    (
        records.choice_filter("status", "a.status", ASSESSMENT_STATUSES, field="status"),
        records.code_filter("customer_code", "s.customer_code", field="customer code"),
    ),
)


def assess_sla(
    store: Store, actor: str | None, reference: str, from_date: str, to_date: str
) -> SlaAssessment:
    """Freeze one period's measurement and money against a service level."""
    first, last = values.year_range(from_date, to_date)
    with store.mutation(actor) as who:
        sla = get_sla(store, reference)
        if sla.status == "ended":
            raise StateError(f"service level {sla.reference} has ended", code="sla_ended")
        if first.isoformat() < sla.starts_on or last.isoformat() > sla.ends_on:
            raise ConflictError(
                f"period sits outside the promise {sla.starts_on} to {sla.ends_on}",
                code="sla_period_outside",
            )
        measured = measure(store, sla, from_date, to_date)
        if not measured["sample_count"]:
            raise StateError(
                "no assignments in the period; nothing to assess", code="sla_no_sample"
            )
        existing = store.fetchone(
            "SELECT reference FROM freight_sla_assessments WHERE sla_id = ? "
            "AND period_from = ? AND period_to = ?",
            (sla.id, first.isoformat(), last.isoformat()),
        )
        if existing is not None:
            raise ConflictError(
                f"{existing['reference']} already assesses this period",
                code="sla_already_assessed",
            )
        assessment_reference = records.new_reference(store, "freight_sla_assessments", "SLM")
        store.insert_audited(
            who,
            "INSERT INTO freight_sla_assessments(reference, sla_id, period_from, "
            "period_to, sample_count, measured_tenths, breach_count, penalty_cents, "
            "bonus_cents, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                assessment_reference,
                sla.id,
                first.isoformat(),
                last.isoformat(),
                records.as_int(measured["sample_count"]),
                records.as_int(measured["measured_tenths"]),
                records.as_int(measured["breach_count"]),
                records.as_int(measured["penalty_cents"]),
                records.as_int(measured["bonus_cents"]),
            ),
            (
                "wagon.sla_assess",
                "freight_sla_assessment",
                assessment_reference,
                f"{sla.reference} measured {measured['measured']}",
            ),
        )
    return get_assessment(store, assessment_reference)


def transition_assessment(
    store: Store, actor: str | None, reference: str, target: str, *, note: str = ""
) -> SlaAssessment:
    wanted = values.require_choice(target, ASSESSMENT_STATUSES, field="status")
    outcome = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        assessment = get_assessment(store, reference)
        require_transition(
            f"SLA assessment {assessment.reference}",
            assessment.status,
            wanted,
            _ASSESSMENT_TRANSITIONS,
        )
        store.execute(
            "UPDATE freight_sla_assessments SET status = ?, closed_by = ?, "
            "closed_at = ?, outcome_note = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), outcome, assessment.id),
        )
        store.audit(
            who,
            f"wagon.sla_assessment_{wanted}",
            "freight_sla_assessment",
            assessment.reference,
            assessment.sla_reference,
        )
    return get_assessment(store, reference)


def sla_board(store: Store, on_date: str) -> values.Report:
    """Live promises judged over their elapsed span, money outstanding."""
    day = values.parse_date(on_date, field="on date")
    rows: list[values.Report] = []
    any_partial = False
    for sla in list_slas(store, status="active"):
        if day.isoformat() < sla.starts_on:
            continue
        period_to = min(day, date.fromisoformat(sla.ends_on))
        measured = measure(store, sla, sla.starts_on, period_to.isoformat())
        any_partial = any_partial or (bool(measured["partial"]) and bool(measured["sample_count"]))
        rows.append({**sla.to_dict(), "measured_so_far": measured})
    outstanding = [
        row
        for row in list_assessments(store)
        if row.status in ("assessed", "acknowledged", "disputed")
    ]
    return {
        **values.dated_entry(day),
        "service_levels": rows,
        "assessments_outstanding": [row.to_dict() for row in outstanding],
        "penalty_outstanding_cents": sum(row.penalty_cents for row in outstanding),
        "bonus_outstanding_cents": sum(row.bonus_cents for row in outstanding),
        "partial": any_partial,
    }

"""Risk assessments and the safety performance report.

An assessment judges one planned change -- an engineering
possession or a service change -- against the hazards it touches:
the assessor states the controls and the residual likelihood and
severity they leave, a second person decides, and an extreme
residual risk cannot be approved at all, however senior the
approver; the change must be redesigned or refused. A possession
whose section (or either end station) carries an open or mitigated
hazard at high residual risk or worse may not be approved until an
approved assessment for that possession covers the hazard, so the
register gates real work instead of merely describing it. The
performance report rolls the register, overdue actions, expired
reviews and the incident rate per service-kilometre into one dated
answer; service-kilometres are summed from the sections published
and completed services actually traverse in the range.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import possessions, records, safety, safety_actions, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

ASSESSMENT_KINDS = ("possession", "service_change")
ASSESSMENT_STATUSES = ("draft", "submitted", "approved", "refused")
ASSESSMENT_DECISIONS = ("approved", "refused")


@dataclass(frozen=True)
class RiskAssessment(records.ReferencedRecord):
    id: int
    reference: str
    kind: str
    possession_id: int | None
    title: str
    description: str
    controls: str
    residual_likelihood: int
    residual_severity: int
    status: str
    created_by: str
    submitted_by: str | None
    decided_by: str | None
    decision_note: str | None
    hazard_references: tuple[str, ...] = ()

    presentation_drop_extra = ("hazard_references",)

    @property
    def residual_score(self) -> int:
        return safety.risk_score(self.residual_likelihood, self.residual_severity)

    def presentation_extra(self) -> values.Report:
        band = safety.risk_band(self.residual_score)
        return {
            "residual_score": self.residual_score,
            "residual_band": band,
            "hazards": list(self.hazard_references),
        }


_ASSESSMENT_SELECT = "SELECT * FROM safety_assessments "


def _audit_assessment(
    store: Store, who: str, verb: str, reference: str, detail: str
) -> None:
    store.audit(
        who, f"safety.assessment_{verb}", "safety_assessment", reference, detail
    )


_assessment_from_row = records.row_factory(RiskAssessment)


def _with_hazards(store: Store, assessment: RiskAssessment) -> RiskAssessment:
    hazard_rows = store.fetchall(
        "SELECT h.reference AS reference FROM safety_assessment_hazards link "
        "JOIN safety_hazards h ON h.id = link.hazard_id "
        "WHERE link.assessment_id = ? ORDER BY h.reference",
        (assessment.id,),
    )
    refs = tuple(str(row["reference"]) for row in hazard_rows)
    return RiskAssessment(**{**assessment.__dict__, "hazard_references": refs})


def get_assessment(store: Store, reference: str) -> RiskAssessment:
    found: RiskAssessment = safety.by_reference(
        store,
        _ASSESSMENT_SELECT + "WHERE reference = ?",
        reference,
        _assessment_from_row,
        "risk assessment",
    )
    return _with_hazards(store, found)


def create_assessment(
    store: Store,
    actor: str | None,
    *,
    kind: str,
    title: str,
    hazard_references: tuple[str, ...],
    residual_likelihood: int,
    residual_severity: int,
    possession_id: int | None = None,
    description: str = "",
    controls: str = "",
) -> RiskAssessment:
    """Draft an assessment over named hazards; none may be closed."""
    chosen_kind = values.require_choice(kind, ASSESSMENT_KINDS, field="kind")
    heading = values.require_text(title, field="assessment title", max_length=200)
    if not hazard_references:
        raise ValidationError(
            "an assessment must name at least one hazard it judges",
            code="assessment_no_hazards",
        )
    if (chosen_kind == "possession") != (possession_id is not None):
        raise ValidationError(
            "a possession assessment names its possession; a service-change assessment names none",
            code="assessment_possession_link",
        )
    res_like, res_sev = safety.score_pair(
        residual_likelihood, residual_severity, prefix="residual_"
    )
    detail = values.optional_text(description, field="description", max_length=1000)
    control_text = values.optional_text(
        controls, field="assessment controls", max_length=1000
    )
    with store.mutation(actor) as who:
        if possession_id is not None:
            possession = possessions.get_possession(store, possession_id)
            if possession.status in ("completed", "cancelled"):
                raise StateError(
                    f"possession {possession.id} is {possession.status}; "
                    "assessing it now changes nothing",
                    code="possession_closed",
                )
        hazards = [
            safety.live_hazard(store, ref, "assessed") for ref in hazard_references
        ]
        if len({hazard.id for hazard in hazards}) != len(hazards):
            raise ValidationError(
                "each hazard may be named once", code="assessment_duplicate"
            )
        reference = records.new_reference(store, "safety_assessments", "RA")
        assessment_id = store.insert_id(
            "INSERT INTO safety_assessments(reference, kind, possession_id, title, "
            "description, controls, residual_likelihood, residual_severity, status, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
            (
                reference,
                chosen_kind,
                possession_id,
                heading,
                detail,
                control_text,
                res_like,
                res_sev,
                who,
                utc_now_iso(),
            ),
        )
        for hazard in hazards:
            store.execute(
                "INSERT INTO safety_assessment_hazards(assessment_id, hazard_id) VALUES (?, ?)",
                (assessment_id, hazard.id),
            )
        _audit_assessment(
            store,
            who,
            "create",
            reference,
            f"{chosen_kind} residual {res_like * res_sev} "
            f"({safety.risk_band(res_like * res_sev)}) hazards {len(hazards)}",
        )
    return get_assessment(store, reference)


def submit_assessment(
    store: Store, actor: str | None, reference: str
) -> RiskAssessment:
    with store.mutation(actor) as who:
        assessment = get_assessment(store, reference)
        if assessment.status != "draft":
            raise StateError(
                f"a {assessment.status} assessment cannot be submitted",
                code="assessment_not_draft",
            )
        store.execute(
            "UPDATE safety_assessments SET status = 'submitted', submitted_by = ?, "
            "submitted_at = ? WHERE id = ?",
            (who, utc_now_iso(), assessment.id),
        )
        _audit_assessment(store, who, "submit", assessment.reference, assessment.title)
    return get_assessment(store, assessment.reference)


def decide_assessment(
    store: Store, actor: str | None, reference: str, *, decision: str, note: str = ""
) -> RiskAssessment:
    """Approve or refuse a submitted assessment; never your own work.

    Approval is refused outright at extreme residual risk: the
    controls must be strengthened and a fresh assessment drafted.
    Refusal needs a note saying what would have to change.
    """
    wanted = values.require_choice(decision, ASSESSMENT_DECISIONS, field="decision")
    decision_note = values.note_text(note, max_length=500)
    if wanted == "refused" and not decision_note:
        raise ValidationError(
            "refusing an assessment needs a note saying what must change",
            code="assessment_refusal_note_required",
        )
    with store.mutation(actor) as who:
        assessment = get_assessment(store, reference)
        if assessment.status != "submitted":
            raise StateError(
                f"only a submitted assessment can be decided; this one is {assessment.status}",
                code="assessment_not_submitted",
            )
        if who in (assessment.created_by, assessment.submitted_by):
            raise ConflictError(
                "an assessment is decided by someone other than its author",
                code="segregation_of_duties",
            )
        if (
            wanted == "approved"
            and safety.risk_band(assessment.residual_score) == "extreme"
        ):
            raise ConflictError(
                f"assessment {assessment.reference} leaves extreme residual risk "
                f"({assessment.residual_score}); strengthen the controls and "
                "assess again instead of approving it",
                code="safety_residual_too_high",
            )
        store.execute(
            "UPDATE safety_assessments SET status = ?, decided_by = ?, decided_at = ?, "
            "decision_note = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), decision_note or None, assessment.id),
        )
        _audit_assessment(
            store, who, wanted, assessment.reference, decision_note or assessment.title
        )
    return get_assessment(store, assessment.reference)


_list_assessments = records.list_factory(
    _ASSESSMENT_SELECT,
    _assessment_from_row,
    "id",
    (
        records.choice_filter("status", "status", ASSESSMENT_STATUSES, field="status"),
        records.choice_filter("kind", "kind", ASSESSMENT_KINDS, field="kind"),
        records.value_filter("possession_id", "possession_id"),
    ),
)


def list_assessments(
    store: Store,
    *,
    status: str | None = None,
    kind: str | None = None,
    possession_id: int | None = None,
) -> list[RiskAssessment]:
    rows = _list_assessments(
        store, status=status, kind=kind, possession_id=possession_id
    )
    return [_with_hazards(store, assessment) for assessment in rows]


def _band_counts(store: Store) -> dict[str, int]:
    counts = dict.fromkeys(safety.RISK_BANDS, 0)
    for row in store.fetchall(
        "SELECT residual_likelihood * residual_severity AS score, COUNT(*) AS n "
        "FROM safety_hazards WHERE status <> 'closed' GROUP BY score"
    ):
        counts[safety.risk_band(int(row["score"]))] += int(row["n"])
    return counts


def _service_kilometres(store: Store, first: str, last: str) -> float:
    row = records.require_row(
        store.fetchone(
            "SELECT COALESCE(SUM(sec.length_m), 0) AS metres FROM services s "
            "JOIN stops a ON a.service_id = s.id "
            "JOIN stops b ON b.service_id = s.id AND b.seq = a.seq + 1 "
            "JOIN sections sec ON (sec.from_code = a.station_code "
            " AND sec.to_code = b.station_code) "
            "OR (sec.from_code = b.station_code AND sec.to_code = a.station_code) "
            "WHERE s.status IN ('published', 'completed') "
            "AND s.service_date BETWEEN ? AND ?",
            (first, last),
        ),
        "service kilometres aggregate",
    )
    return round(int(row["metres"]) / 1000, 3)


def performance_report(
    store: Store, from_date: str, to_date: str, *, on_date: str
) -> values.Report:
    """Safety performance over a range, judged as of ``on_date``."""
    first, last = values.parse_date_range(from_date, to_date)
    report_day = values.on_day(on_date)
    overdue = safety_actions.overdue_actions(store, report_day.isoformat())
    register = safety.list_hazards(store, on_date=report_day.isoformat())
    live = [entry for entry in register if entry["status"] != "closed"]
    incidents_in_range = store.scalar_int(
        "SELECT COUNT(*) AS n FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ?",
        (first.isoformat(), last.isoformat()),
        "n",
    )
    kilometres = _service_kilometres(store, first.isoformat(), last.isoformat())
    rate = round(incidents_in_range / kilometres * 100000, 3) if kilometres else None
    by_escalation: dict[str, int] = {}
    for entry in overdue:
        audience = str(entry["escalate_to"])
        by_escalation[audience] = by_escalation.get(audience, 0) + 1
    assessments = list_assessments(store)
    return {
        **values.range_fields(first, last),
        "on_date": report_day.isoformat(),
        "open_hazards": len(live),
        "hazards_by_residual_band": _band_counts(store),
        "hazards_review_overdue": sum(1 for entry in live if entry["review_overdue"]),
        "overdue_actions": len(overdue),
        "overdue_by_escalation": by_escalation,
        "assessments_by_status": {
            status: sum(1 for item in assessments if item.status == status)
            for status in ASSESSMENT_STATUSES
        },
        "incidents": incidents_in_range,
        "service_km": kilometres,
        "incidents_per_100k_service_km": rate,
        "partial": bool(overdue)
        or any(entry["residual_band"] == "extreme" for entry in live),
    }

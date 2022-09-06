"""Incident root-cause reviews: findings, approval and recurrence.

Reporting an incident records what happened; a review records why.
One review per incident moves draft -> submitted -> approved, with a
returned path when the approver sends findings back for more work.
The submitter never approves their own findings. A critical incident
cannot be resolved until its review is approved, so the most serious
events cannot be closed on a shrug; major incidents are queued for
review but not gated. Recurrence reporting groups approved findings
by root-cause category so repeated causes are visible as a pattern,
not as isolated bad days.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import incidents, records, values
from railora.errors import ConflictError, StateError
from railora.records import get_one
from railora.store import Store, utc_now_iso

ROOT_CAUSE_CATEGORIES = (
    "equipment",
    "infrastructure",
    "human_factors",
    "process",
    "external",
    "undetermined",
)
REVIEW_STATUSES = ("draft", "submitted", "approved", "returned")
REVIEW_DECISIONS = ("approved", "returned")


@dataclass(frozen=True)
class IncidentReview(records.Record):
    id: int
    incident_id: int
    status: str
    root_cause_category: str | None
    root_cause: str | None
    contributing_factors: str | None
    lessons: str | None
    opened_by: str
    submitted_by: str | None
    decided_by: str | None
    decision_note: str | None

    @property
    def findings_complete(self) -> bool:
        return bool(self.root_cause_category and self.root_cause and self.lessons)

    def presentation_extra(self) -> dict[str, object]:
        return {"findings_complete": self.findings_complete}


_from_row = records.row_factory(IncidentReview)


def get_review(store: Store, review_id: int) -> IncidentReview:
    return get_one(
        store,
        "SELECT * FROM incident_reviews WHERE id = ?",
        review_id,
        _from_row,
        "incident review",
    )


def review_for_incident(store: Store, incident_id: int) -> IncidentReview | None:
    incidents.get_incident(store, incident_id)
    row = store.fetchone("SELECT * FROM incident_reviews WHERE incident_id = ?", (incident_id,))
    return _from_row(row) if row is not None else None


def open_review(store: Store, actor: str | None, incident_id: int) -> IncidentReview:
    """Open the one root-cause review an incident may have."""
    with store.mutation(actor) as who:
        incident = incidents.get_incident(store, incident_id)
        if incident.status == "open":
            raise StateError(
                f"incident {incident.id} is still open; investigate it before review",
                code="incident_not_investigating",
            )
        existing = store.fetchone(
            "SELECT id FROM incident_reviews WHERE incident_id = ?", (incident.id,)
        )
        if existing is not None:
            raise ConflictError(
                f"incident {incident.id} already has review {existing['id']}",
                code="review_exists",
            )
        review_id = store.insert_id(
            "INSERT INTO incident_reviews(incident_id, status, opened_by, opened_at) "
            "VALUES (?, 'draft', ?, ?)",
            (incident.id, who, utc_now_iso()),
        )
        store.audit(who, "incident.review_open", "incident", str(incident.id), incident.severity)
    return get_review(store, review_id)


def record_findings(
    store: Store,
    actor: str | None,
    review_id: int,
    *,
    root_cause_category: str,
    root_cause: str,
    contributing_factors: str = "",
    lessons: str,
) -> IncidentReview:
    """Record or revise findings while the review is draft or returned."""
    category = values.require_choice(
        root_cause_category, ROOT_CAUSE_CATEGORIES, field="root cause category"
    )
    cause = values.require_text(root_cause, field="root_cause", max_length=1000)
    factors = (
        values.require_text(contributing_factors, field="contributing_factors", max_length=1000)
        if contributing_factors.strip()
        else ""
    )
    learned = values.require_text(lessons, field="lessons", max_length=1000)
    with store.mutation(actor) as who:
        review = get_review(store, review_id)
        if review.status not in ("draft", "returned"):
            raise StateError(
                f"findings cannot change on a {review.status} review",
                code="review_not_editable",
            )
        store.execute(
            "UPDATE incident_reviews SET status = 'draft', root_cause_category = ?, "
            "root_cause = ?, contributing_factors = ?, lessons = ?, "
            "submitted_by = NULL, submitted_at = NULL WHERE id = ?",
            (category, cause, factors or None, learned, review.id),
        )
        store.audit(who, "incident.review_findings", "incident_review", str(review.id), category)
    return get_review(store, review_id)


def submit_review(store: Store, actor: str | None, review_id: int) -> IncidentReview:
    """Submit complete findings for a second person's decision."""
    with store.mutation(actor) as who:
        review = get_review(store, review_id)
        if review.status not in ("draft", "returned"):
            raise StateError(
                f"a {review.status} review cannot be submitted", code="review_not_submittable"
            )
        if not review.findings_complete:
            raise ConflictError(
                f"review {review.id} has no complete findings to submit",
                code="review_findings_incomplete",
            )
        store.execute(
            "UPDATE incident_reviews SET status = 'submitted', submitted_by = ?, "
            "submitted_at = ? WHERE id = ?",
            (who, utc_now_iso(), review.id),
        )
        store.audit(
            who,
            "incident.review_submit",
            "incident_review",
            str(review.id),
            str(review.root_cause_category),
        )
    return get_review(store, review_id)


def decide_review(
    store: Store, actor: str | None, review_id: int, *, decision: str, note: str = ""
) -> IncidentReview:
    """Approve findings, or return them for more work; never your own."""
    wanted = values.require_choice(decision, REVIEW_DECISIONS, field="decision")
    decision_note = note.strip()[:500]
    if wanted == "returned" and not decision_note:
        raise ConflictError(
            "returning a review needs a note saying what is missing",
            code="review_return_note_required",
        )
    with store.mutation(actor) as who:
        review = get_review(store, review_id)
        if review.status != "submitted":
            raise StateError(
                f"only a submitted review can be decided; this one is {review.status}",
                code="review_not_submitted",
            )
        if who == review.submitted_by:
            raise ConflictError(
                "the submitter cannot decide their own review",
                code="segregation_of_duties",
            )
        store.execute(
            "UPDATE incident_reviews SET status = ?, decided_by = ?, decided_at = ?, "
            "decision_note = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), decision_note or None, review.id),
        )
        store.audit(
            who, f"incident.review_{wanted}", "incident_review", str(review.id), decision_note
        )
    return get_review(store, review_id)


def list_reviews(
    store: Store, *, status: str | None = None, root_cause_category: str | None = None
) -> list[IncidentReview]:
    wanted_status = (
        values.require_choice(status, REVIEW_STATUSES, field="status") if status else None
    )
    wanted_category = (
        values.require_choice(
            root_cause_category, ROOT_CAUSE_CATEGORIES, field="root cause category"
        )
        if root_cause_category
        else None
    )
    return store.query(
        "SELECT * FROM incident_reviews WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR root_cause_category = ?) ORDER BY id",
        (wanted_status, wanted_status, wanted_category, wanted_category),
        _from_row,
    )


def review_queue(store: Store) -> dict[str, object]:
    """Major/critical incidents without an approved review, worst first."""
    rows = store.fetchall(
        "SELECT i.id AS incident_id, i.category AS category, i.severity AS severity, "
        "i.delay_min AS delay_min, i.status AS incident_status, "
        "s.code AS service, s.service_date AS date, r.id AS review_id, "
        "r.status AS review_status FROM incidents i "
        "JOIN services s ON s.id = i.service_id "
        "LEFT JOIN incident_reviews r ON r.incident_id = i.id "
        "WHERE i.severity IN ('major', 'critical') AND i.status <> 'open' "
        "AND (r.id IS NULL OR r.status <> 'approved') "
        "ORDER BY CASE i.severity WHEN 'critical' THEN 0 ELSE 1 END, "
        "i.delay_min DESC, i.id"
    )
    entries = [dict(row) for row in rows]
    return {
        "entries": entries,
        "queued": len(entries),
        "critical_queued": sum(1 for entry in entries if entry["severity"] == "critical"),
        "partial": bool(entries),
    }


def recurrence_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Approved root causes over a service-date range, repeats flagged."""
    summary, groups = records.range_report(
        store,
        "SELECT r.root_cause_category AS root_cause_category, "
        "i.category AS incident_category, COUNT(*) AS reviews, "
        "COALESCE(SUM(i.delay_min), 0) AS total_delay_min, "
        "COALESCE(MAX(i.delay_min), 0) AS worst_delay_min "
        "FROM incident_reviews r JOIN incidents i ON i.id = r.incident_id "
        "JOIN services s ON s.id = i.service_id "
        "WHERE r.status = 'approved' AND s.service_date BETWEEN ? AND ? "
        "GROUP BY r.root_cause_category, i.category "
        "ORDER BY reviews DESC, r.root_cause_category, i.category",
        from_date,
        to_date,
        "root_cause_category",
        "incident_category",
        "reviews",
        "total_delay_min",
        "worst_delay_min",
        int_fields=("reviews", "total_delay_min", "worst_delay_min"),
        total_fields=("reviews", "total_delay_min"),
    )
    by_cause: dict[str, int] = {}
    for group in groups:
        cause = str(group["root_cause_category"])
        by_cause[cause] = by_cause.get(cause, 0) + records.as_int(group["reviews"])
    summary["by_root_cause"] = by_cause
    summary["recurring_causes"] = sorted(cause for cause, count in by_cause.items() if count >= 2)
    summary["partial"] = bool(summary["recurring_causes"])
    return summary

"""Safety management: the hazard register and its safety actions.

A hazard is scoped to one station, one track section or the whole
network and scored likelihood x severity (each 1-5) before controls
and again as residual risk after them; the band -- low, medium,
high, extreme -- is always derived from the score, never stored, so
re-scoring a hazard cannot leave a stale band behind. Every hazard
carries an owner and a review date, and an open hazard past that
date is flagged wherever the register is read. Safety actions are
the dated, owned work that brings risk down, linked to a hazard, an
incident or a root-cause review; overdue actions escalate by age --
supervisor, manager, then executive -- derived from the due date so
the escalation can never be edited away. Risk assessments for
possessions and service changes live in
:mod:`railora.safety_assessments`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from railora import incidents, network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

HAZARD_CATEGORIES = (
    "infrastructure",
    "operations",
    "rolling_stock",
    "level_crossing",
    "station",
    "weather",
    "human_factors",
    "other",
)
HAZARD_SCOPES = ("station", "section", "network")
HAZARD_STATUSES = ("open", "mitigated", "closed")
ACTION_STATUSES = incidents.ACTION_STATUSES
RISK_BANDS = ("low", "medium", "high", "extreme")
# Residual score at or above this blocks a possession approval on the
# affected section unless an approved assessment covers the hazard.
BLOCKING_RESIDUAL_SCORE = 10


def risk_band(score: int) -> str:
    """Band for a likelihood x severity score on the 1-25 matrix."""
    if score >= 17:
        return "extreme"
    if score >= BLOCKING_RESIDUAL_SCORE:
        return "high"
    return "medium" if score >= 5 else "low"


def score_pair(likelihood: int, severity: int, *, prefix: str = "") -> tuple[int, int]:
    """A validated 1-5 likelihood/severity pair, shared with assessments."""
    return (
        values.int_range(likelihood, f"{prefix}likelihood", 1, 5),
        values.int_range(severity, f"{prefix}severity", 1, 5),
    )


@dataclass(frozen=True)
class Hazard(records.Record):
    id: int
    reference: str
    title: str
    category: str
    scope: str
    station_code: str | None
    section_id: int | None
    section: str | None
    likelihood: int
    severity: int
    controls: str
    residual_likelihood: int
    residual_severity: int
    owner: str
    status: str
    review_due_on: str
    last_reviewed_on: str | None
    created_by: str
    open_actions: int = 0

    presentation_drop = ("id", "section_id")

    @property
    def risk_score(self) -> int:
        return self.likelihood * self.severity

    @property
    def residual_score(self) -> int:
        return self.residual_likelihood * self.residual_severity

    def presentation_extra(self) -> dict[str, object]:
        return {
            "risk_score": self.risk_score,
            "risk_band": risk_band(self.risk_score),
            "residual_score": self.residual_score,
            "residual_band": risk_band(self.residual_score),
        }

    def dated_dict(self, on_day: date) -> dict[str, object]:
        """Presentation as of a day, with the expired-review flag."""
        entry = self.to_dict()
        entry["review_overdue"] = self.status != "closed" and self.review_due_on < str(on_day)
        return entry


_HAZARD_SELECT = (
    "SELECT h.*, CASE WHEN s.id IS NULL THEN NULL "
    "ELSE s.from_code || '-' || s.to_code END AS section, "
    "(SELECT COUNT(*) FROM safety_actions a WHERE a.hazard_id = h.id "
    "AND a.status = 'open') AS open_actions "
    "FROM safety_hazards h LEFT JOIN sections s ON s.id = h.section_id "
)
_hazard_from_row = records.row_factory(Hazard)


def by_reference(store: Store, select: str, reference: str, factory: Any, what: str) -> Any:
    code = f"{what.replace(' ', '_')}_not_found"
    return records.get_by_reference(store, select, reference, factory, what, code)


def get_hazard(store: Store, reference: str) -> Hazard:
    found: Hazard = by_reference(
        store, _HAZARD_SELECT + "WHERE h.reference = ?", reference, _hazard_from_row, "hazard"
    )
    return found


def _audit_hazard(store: Store, who: str, verb: str, reference: str, detail: str) -> None:
    store.audit(who, f"safety.hazard_{verb}", "safety_hazard", reference, detail)


def register_hazard(
    store: Store,
    actor: str | None,
    *,
    title: str,
    category: str,
    scope: str,
    station_code: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    likelihood: int,
    severity: int,
    controls: str = "",
    residual_likelihood: int | None = None,
    residual_severity: int | None = None,
    owner: str,
    review_due_on: str,
) -> Hazard:
    """Register a hazard; residual defaults to the uncontrolled score."""
    heading = values.require_text(title, field="hazard title", max_length=200)
    chosen_category = values.require_choice(category, HAZARD_CATEGORIES, field="category")
    chosen_scope = values.require_choice(scope, HAZARD_SCOPES, field="scope")
    like, sev = score_pair(likelihood, severity)
    res_like, res_sev = score_pair(
        like if residual_likelihood is None else residual_likelihood,
        sev if residual_severity is None else residual_severity,
        prefix="residual_",
    )
    if res_like * res_sev > like * sev:
        raise ValidationError(
            "residual risk cannot exceed the uncontrolled risk; "
            "controls bring risk down or the scoring is wrong",
            code="residual_exceeds_risk",
        )
    control_text = values.optional_text(controls, field="controls", max_length=1000)
    hazard_owner = values.require_text(owner, field="hazard owner", max_length=80)
    review_due = values.parse_date(review_due_on, field="review_due_on").isoformat()
    with store.mutation(actor) as who:
        station, section_id = _scoped_location(
            store, chosen_scope, station_code, section_from, section_to
        )
        reference = records.new_reference(store, "safety_hazards", "HZ")
        store.execute(
            "INSERT INTO safety_hazards(reference, title, category, scope, station_code, "
            "section_id, likelihood, severity, controls, residual_likelihood, "
            "residual_severity, owner, status, review_due_on, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
            (
                reference,
                heading,
                chosen_category,
                chosen_scope,
                station,
                section_id,
                like,
                sev,
                control_text,
                res_like,
                res_sev,
                hazard_owner,
                review_due,
                who,
                utc_now_iso(),
            ),
        )
        _audit_hazard(
            store,
            who,
            "register",
            reference,
            f"{chosen_scope} {chosen_category} residual {res_like * res_sev} "
            f"({risk_band(res_like * res_sev)}) owner {hazard_owner}",
        )
    return get_hazard(store, reference)


def _scoped_location(
    store: Store,
    scope: str,
    station_code: str | None,
    section_from: str | None,
    section_to: str | None,
) -> tuple[str | None, int | None]:
    """Resolve the one location a scope names, refusing stray extras."""
    named = [part for part in (station_code, section_from, section_to) if part]
    if scope == "network" and not named:
        return None, None
    if scope == "station" and station_code and len(named) == 1:
        return network.require_station_code(store, station_code), None
    if scope == "section" and section_from and section_to and not station_code:
        first = network.require_station_code(store, section_from)
        second = network.require_station_code(store, section_to)
        section = network.section_between(store, first, second)
        if section is None:
            raise ConflictError(
                f"no track section connects {first} and {second}", code="no_section"
            )
        return None, section.id
    raise ValidationError(
        f"a {scope} hazard must name exactly its own location", code="hazard_scope_location"
    )


def list_hazards(
    store: Store,
    *,
    on_date: str,
    status: str | None = None,
    scope: str | None = None,
    category: str | None = None,
    station_code: str | None = None,
) -> list[dict[str, object]]:
    """The register as of a day, worst residual risk first."""
    as_of = values.parse_date(on_date, field="on_date")
    filters = (
        values.choice_or_none(status, HAZARD_STATUSES, field="status"),
        values.choice_or_none(scope, HAZARD_SCOPES, field="scope"),
        values.choice_or_none(category, HAZARD_CATEGORIES, field="category"),
        network.require_station_code(store, station_code) if station_code else None,
    )
    hazards = store.query(
        _HAZARD_SELECT + "WHERE (? IS NULL OR h.status = ?) AND (? IS NULL OR h.scope = ?) "
        "AND (? IS NULL OR h.category = ?) AND (? IS NULL OR h.station_code = ?) "
        "ORDER BY h.residual_likelihood * h.residual_severity DESC, h.review_due_on, h.id",
        tuple(value for item in filters for value in (item, item)),
        _hazard_from_row,
    )
    return [hazard.dated_dict(as_of) for hazard in hazards]


def live_hazard(store: Store, reference: str, action: str) -> Hazard:
    hazard = get_hazard(store, reference)
    if hazard.status == "closed":
        raise StateError(
            f"hazard {hazard.reference} is closed and cannot be {action}", code="hazard_closed"
        )
    return hazard


# One literal UPDATE per hazard verb: no caller-supplied SQL text.
_HAZARD_UPDATES = {
    "mitigate": "UPDATE safety_hazards SET controls = ?, residual_likelihood = ?, "
    "residual_severity = ?, status = 'mitigated' WHERE id = ?",
    "review": "UPDATE safety_hazards SET last_reviewed_on = ?, review_due_on = ? WHERE id = ?",
    "close": "UPDATE safety_hazards SET status = 'closed', closed_by = ?, closed_at = ? "
    "WHERE id = ?",
    "reopen": "UPDATE safety_hazards SET status = 'open', closed_by = NULL, "
    "closed_at = NULL, review_due_on = ? WHERE id = ?",
}


def _update_hazard(
    store: Store, who: str, hazard: Hazard, verb: str, params: tuple[object, ...], detail: str
) -> Hazard:
    store.execute(_HAZARD_UPDATES[verb], (*params, hazard.id))
    _audit_hazard(store, who, verb, hazard.reference, detail)
    return get_hazard(store, hazard.reference)


def mitigate_hazard(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    controls: str,
    residual_likelihood: int,
    residual_severity: int,
) -> Hazard:
    """Record stronger controls and the residual risk they leave."""
    control_text = values.require_text(controls, field="controls", max_length=1000)
    res_like, res_sev = score_pair(residual_likelihood, residual_severity, prefix="residual_")
    with store.mutation(actor) as who:
        hazard = live_hazard(store, reference, "mitigated")
        if res_like * res_sev >= hazard.residual_score:
            raise ConflictError(
                f"hazard {hazard.reference} already sits at residual "
                f"{hazard.residual_score}; mitigation must bring it below that",
                code="mitigation_not_lower",
            )
        return _update_hazard(
            store,
            who,
            hazard,
            "mitigate",
            (control_text, res_like, res_sev),
            f"residual {hazard.residual_score}->{res_like * res_sev}",
        )


def review_hazard(
    store: Store, actor: str | None, reference: str, *, on_date: str, next_review_on: str
) -> Hazard:
    """Record a hazard review and set the next review date."""
    reviewed = values.parse_date(on_date, field="on_date")
    next_due = values.parse_date(next_review_on, field="next_review_on")
    if next_due <= reviewed:
        raise ValidationError("the next review must fall after this one", code="review_order")
    with store.mutation(actor) as who:
        hazard = live_hazard(store, reference, "reviewed")
        return _update_hazard(
            store,
            who,
            hazard,
            "review",
            (reviewed.isoformat(), next_due.isoformat()),
            f"reviewed {reviewed} next {next_due}",
        )


def close_hazard(store: Store, actor: str | None, reference: str) -> Hazard:
    """Close a hazard once no safety action against it is still open."""
    with store.mutation(actor) as who:
        hazard = live_hazard(store, reference, "closed again")
        if hazard.open_actions:
            raise ConflictError(
                f"hazard {hazard.reference} has {hazard.open_actions} open safety "
                "action(s); finish them before closing it",
                code="hazard_open_actions",
            )
        return _update_hazard(
            store,
            who,
            hazard,
            "close",
            (who, utc_now_iso()),
            hazard.title,
        )


def reopen_hazard(store: Store, actor: str | None, reference: str, *, review_due_on: str) -> Hazard:
    """Reopen a closed hazard with a fresh review date."""
    review_due = values.parse_date(review_due_on, field="review_due_on").isoformat()
    with store.mutation(actor) as who:
        hazard = get_hazard(store, reference)
        if hazard.status != "closed":
            raise StateError(
                f"hazard {hazard.reference} is {hazard.status}, not closed",
                code="hazard_not_closed",
            )
        return _update_hazard(
            store,
            who,
            hazard,
            "reopen",
            (review_due,),
            f"review {review_due}",
        )


def blocking_hazards(
    store: Store, *, possession_id: int, section_id: int, from_code: str, to_code: str
) -> list[dict[str, object]]:
    """High-residual hazards gating this possession's approval.

    A hazard blocks when it is scoped to the possession's section or
    either end station, is not closed, sits at high residual risk or
    worse, and no approved assessment for this possession covers it.
    Network hazards warn through the performance report instead of
    gating every possession on the railway.
    """
    rows = store.fetchall(
        "SELECT h.reference AS reference, h.title AS title, h.scope AS scope, "
        "h.residual_likelihood * h.residual_severity AS residual_score "
        "FROM safety_hazards h WHERE h.status <> 'closed' "
        "AND h.residual_likelihood * h.residual_severity >= ? "
        "AND (h.section_id = ? OR h.station_code IN (?, ?)) "
        "AND NOT EXISTS (SELECT 1 FROM safety_assessment_hazards link "
        " JOIN safety_assessments a ON a.id = link.assessment_id "
        " WHERE link.hazard_id = h.id AND a.possession_id = ? AND a.status = 'approved') "
        "ORDER BY residual_score DESC, h.reference",
        (
            BLOCKING_RESIDUAL_SCORE,
            section_id,
            from_code,
            to_code,
            possession_id,
        ),
    )
    return [{**dict(row), "residual_band": risk_band(int(row["residual_score"]))} for row in rows]

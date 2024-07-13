"""Competence assessments, knowledge currency and medical fitness.

A certificate says a member is permitted; an assessment says
someone watched them do it. Route and traction knowledge also decay
with disuse in a way no expiry date captures, so currency here
reads three facts together: the latest live assessment per kind
and subject, the certificate behind it, and when the member last
actually worked the route or the traction type. Medical fitness is
stated as a board of its own -- who is current, who expires inside
thirty, sixty and ninety days, who has lapsed, and whether a
medical review check is already scheduled for each of them --
because a lapsed medical discovered at sign-on helps nobody.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import certifications, crew, crew_welfare, records, values
from railora.errors import ConflictError, StateError
from railora.store import Store

ASSESSMENT_KINDS = ("route", "traction", "safety", "rules", "first_aid")
ASSESSMENT_RESULTS = ("competent", "competent_with_development", "not_yet_competent")
ASSESSMENT_STATUSES = ("live", "superseded", "revoked")
PASS_MARK_PERCENT = 70
DUE_SOON_DAYS = 60
ROUTE_STALE_DAYS = 180
TRACTION_STALE_DAYS = 180
#: Assessment kind to the certificate kind it can evidence.
CERT_FOR_KIND = {
    "route": "route",
    "traction": "traction",
    "safety": "safety",
    "rules": "safety",
    "first_aid": "first_aid",
}
_SUBJECT_KINDS = ("route", "traction")


@dataclass(frozen=True)
class Assessment(records.ReferencedRecord):
    id: int
    reference: str
    crew_code: str
    certification_id: int | None
    kind: str
    subject: str
    assessed_on: str
    valid_until: str
    assessor: str
    result: str
    score_percent: int | None
    status: str
    note: str
    created_by: str

    def state_on(self, day: date) -> str:
        if self.status != "live":
            return self.status
        if self.result == "not_yet_competent":
            return "not_yet_competent"
        expiry = date.fromisoformat(self.valid_until)
        if expiry < day:
            return "expired"
        if expiry - day <= timedelta(days=DUE_SOON_DAYS):
            return "due_soon"
        return "current"

    def view(self, day: date) -> values.Report:
        shown = self.to_dict()
        shown["state"] = self.state_on(day)
        shown["days_left"] = (date.fromisoformat(self.valid_until) - day).days
        return shown


_SELECT = (
    "SELECT a.id, a.reference, m.code AS crew_code, a.certification_id, "
    "a.kind, a.subject, a.assessed_on, a.valid_until, a.assessor, "
    "a.result, a.score_percent, a.status, a.note, a.created_by "
    "FROM competence_assessments a JOIN crew_members m ON m.id = a.crew_id "
)
_from_row = records.row_factory(Assessment)
get_assessment = records.reference_getter(
    _SELECT + "WHERE a.reference = ?", _from_row, "competence assessment"
)
list_assessments = records.list_factory(
    _SELECT,
    _from_row,
    "m.code, a.kind, a.subject, a.assessed_on DESC",
    (
        records.store_filter(
            "crew_code",
            "a.crew_id",
            lambda store, code: crew.get_member(store, code).id if code else None,
        ),
        *records.choice_filters(
            ("kind", "a.kind", ASSESSMENT_KINDS),
            ("status", "a.status", ASSESSMENT_STATUSES),
            ("result", "a.result", ASSESSMENT_RESULTS),
        ),
    ),
)


@dataclass(frozen=True)
class AssessmentDraft:
    """One assessment as its assessor states it."""

    crew_code: str
    kind: str
    assessed_on: str
    valid_days: int
    assessor: str
    result: str
    subject: str = ""
    score_percent: int | None = None
    certification_id: int | None = None
    note: str = ""


def record_assessment(store: Store, actor: str | None, draft: AssessmentDraft) -> Assessment:
    """Record an assessment, superseding the live one it replaces.

    Route and traction judgements name their subject; a competent
    result with a stated score must reach the pass mark, and a
    not-yet-competent result carries the reassessment deadline in
    its validity window. A linked certificate must belong to the
    same member and evidence the same kind.
    """
    kind = values.require_choice(draft.kind, ASSESSMENT_KINDS, field="kind")
    result = values.require_choice(draft.result, ASSESSMENT_RESULTS, field="result")
    assessed = values.parse_date(draft.assessed_on, field="assessed date")
    span = values.require_int_range(draft.valid_days, field="valid_days", minimum=1, maximum=3650)
    assessor = values.require_text(draft.assessor, field="assessor", max_length=80)
    subject = values.optional_text(draft.subject, field="subject", max_length=80).upper()
    note = values.optional_text(draft.note, field="note", max_length=500)
    if kind in _SUBJECT_KINDS and not subject:
        raise ConflictError(f"a {kind} assessment names its subject", code="competence_subject")
    if draft.score_percent is not None:
        values.require_int_range(draft.score_percent, field="score_percent", minimum=0, maximum=100)
        if result != "not_yet_competent" and draft.score_percent < PASS_MARK_PERCENT:
            raise ConflictError(
                f"a competent result needs {PASS_MARK_PERCENT}% or more, "
                f"not {draft.score_percent}%",
                code="competence_pass_mark",
            )
        if result == "not_yet_competent" and draft.score_percent >= PASS_MARK_PERCENT:
            raise ConflictError(
                "a passing score cannot record not-yet-competent",
                code="competence_pass_mark",
            )
    valid_until = assessed + timedelta(days=span)
    with store.mutation(actor) as who:
        member = crew.get_member(store, draft.crew_code)
        if draft.certification_id is not None:
            cert = certifications.get_certification(store, draft.certification_id)
            if cert.crew_code != member.code or cert.kind != CERT_FOR_KIND[kind]:
                raise ConflictError(
                    f"certificate {draft.certification_id} does not evidence "
                    f"{member.code} {kind} competence",
                    code="competence_certificate_link",
                )
        store.execute(
            "UPDATE competence_assessments SET status = 'superseded' "
            "WHERE crew_id = ? AND kind = ? AND subject = ? AND status = 'live'",
            (member.id, kind, subject),
        )
        reference = records.new_reference(store, "competence_assessments", "CMP")
        store.insert_audited(
            who,
            "INSERT INTO competence_assessments(reference, crew_id, "
            "certification_id, kind, subject, assessed_on, valid_until, "
            "assessor, result, score_percent, note, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                member.id,
                draft.certification_id,
                kind,
                subject,
                assessed.isoformat(),
                valid_until.isoformat(),
                assessor,
                result,
                draft.score_percent,
                note,
            ),
            (
                "competence.assess",
                "competence_assessment",
                reference,
                f"{member.code} {kind} {subject} {result}".strip(),
            ),
        )
    return get_assessment(store, reference)


def revoke_assessment(
    store: Store, actor: str | None, reference: str, *, reason: str
) -> Assessment:
    """Withdraw a live assessment as a positive act, with its reason."""
    stated = values.require_text(reason, field="revoke reason", max_length=300)
    with store.mutation(actor) as who:
        assessment = get_assessment(store, reference)
        if assessment.status != "live":
            raise StateError(
                f"assessment {assessment.reference} is {assessment.status}",
                code="competence_not_live",
            )
        store.execute(
            "UPDATE competence_assessments SET status = 'revoked', "
            "revoked_by = ?, revoke_reason = ? WHERE id = ?",
            (who, stated, assessment.id),
        )
        store.audit(who, "competence.revoke", "competence_assessment", assessment.reference, stated)
    return get_assessment(store, reference)


def _judged_day(on_date: str | None) -> date:
    return values.date_or_today(on_date, field="on date")


def member_currency(store: Store, crew_code: str, *, on_date: str | None = None) -> values.Report:
    """Assessment and certificate standing side by side, per kind."""
    member = crew.get_member(store, crew_code)
    judged = _judged_day(on_date)
    live = list_assessments(store, crew_code=member.code, status="live")
    by_kind: dict[str, list[values.Report]] = {}
    for assessment in live:
        by_kind.setdefault(assessment.kind, []).append(assessment.view(judged))
    compliance = certifications.member_compliance(store, member.code, on_date=judged.isoformat())
    gaps = [
        kind
        for kind in ASSESSMENT_KINDS
        if kind in certifications.REQUIRED_CERTS.get(member.role, ())
        or CERT_FOR_KIND[kind] in certifications.REQUIRED_CERTS.get(member.role, ())
        if not any(row["state"] in ("current", "due_soon") for row in by_kind.get(kind, []))
    ]
    return {
        "crew": member.code,
        "role": member.role,
        "on_date": judged.isoformat(),
        "assessments_by_kind": by_kind,
        "certificate_compliance": compliance,
        "assessment_gaps": sorted(set(gaps)),
        "partial": bool(gaps) or not compliance["compliant"],
    }


def _last_worked(store: Store, member: crew.CrewMember) -> tuple[dict[str, str], dict[str, str]]:
    """Last date the member worked each station and traction kind."""
    station_last: dict[str, str] = {}
    for service, _window in crew.duties_for(store, member):
        for stop in service.stops:
            if service.service_date > station_last.get(stop.station_code, ""):
                station_last[stop.station_code] = service.service_date
    traction_rows = store.fetchall(
        "SELECT u.kind AS kind, MAX(s.service_date) AS last_on FROM roster r "
        "JOIN services s ON s.id = r.service_id "
        "JOIN formations f ON f.service_id = s.id "
        "JOIN stock_units u ON u.id = f.unit_id "
        "WHERE r.crew_id = ? AND s.status <> 'cancelled' GROUP BY u.kind",
        (member.id,),
    )
    traction_last = {str(row["kind"]): str(row["last_on"]) for row in traction_rows}
    return station_last, traction_last


def knowledge_currency(
    store: Store, crew_code: str, *, on_date: str | None = None
) -> values.Report:
    """Route and traction knowledge: assessed, qualified, last used."""
    member = crew.get_member(store, crew_code)
    judged = _judged_day(on_date)
    station_last, traction_last = _last_worked(store, member)
    live = list_assessments(store, crew_code=member.code, status="live")

    def assessed_subjects(kind: str) -> dict[str, values.Report]:
        return {item.subject: item.view(judged) for item in live if item.kind == kind}

    route_rows: list[values.Report] = []
    for station in member.qualifications:
        last_on = station_last.get(station)
        idle_days = None if last_on is None else (judged - date.fromisoformat(last_on)).days
        route_rows.append(
            {
                "station": station,
                "last_worked_on": last_on,
                "idle_days": idle_days,
                "stale": idle_days is None or idle_days > ROUTE_STALE_DAYS,
            }
        )
    traction_rows: list[values.Report] = []
    for kind_name, last_on in sorted(traction_last.items()):
        idle = (judged - date.fromisoformat(last_on)).days
        traction_rows.append(
            {
                "traction": kind_name,
                "last_worked_on": last_on,
                "idle_days": idle,
                "stale": idle > TRACTION_STALE_DAYS,
                "assessment": assessed_subjects("traction").get(kind_name.upper()),
            }
        )
    stale_routes = [row["station"] for row in route_rows if row["stale"]]
    stale_traction = [row["traction"] for row in traction_rows if row["stale"]]
    return {
        "crew": member.code,
        "role": member.role,
        "on_date": judged.isoformat(),
        "route_knowledge": route_rows,
        "route_assessments": assessed_subjects("route"),
        "traction_knowledge": traction_rows,
        "stale_routes": stale_routes,
        "stale_traction": stale_traction,
        "route_stale_days": ROUTE_STALE_DAYS,
        "traction_stale_days": TRACTION_STALE_DAYS,
        "partial": bool(stale_routes or stale_traction),
    }


def medical_board(store: Store, *, on_date: str | None = None) -> values.Report:
    """Medical fitness expiry for everyone, with reviews scheduled."""
    judged = _judged_day(on_date)
    scheduled = {
        check.crew_code
        for check in crew_welfare.list_checks(store, status="scheduled", kind="medical_review")
    }
    rows: list[values.Report] = []
    for member in crew.list_members(store):
        certs = certifications.list_certifications(
            store, crew_code=member.code, kind="medical", on_date=judged.isoformat()
        )
        live = [cert for cert in certs if cert["status"] == "live"]
        latest = max(live, key=lambda cert: str(cert["expires_on"]), default=None)
        if latest is None:
            state, expires, days_left = "missing", None, None
        else:
            expires = str(latest["expires_on"])
            days_left = (date.fromisoformat(expires) - judged).days
            state = (
                "expired"
                if days_left < 0
                else "expires_30"
                if days_left <= 30
                else "expires_60"
                if days_left <= 60
                else "expires_90"
                if days_left <= 90
                else "current"
            )
        rows.append(
            {
                "crew": member.code,
                "role": member.role,
                "medical_state": state,
                "expires_on": expires,
                "days_left": days_left,
                "medical_required": "medical" in certifications.REQUIRED_CERTS.get(member.role, ()),
                "review_scheduled": member.code in scheduled,
            }
        )
    rows.sort(key=lambda row: (row["days_left"] is None, row["days_left"] or 0, str(row["crew"])))
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["medical_state"])] = counts.get(str(row["medical_state"]), 0) + 1
    attention = [
        row
        for row in rows
        if row["medical_required"] and row["medical_state"] in ("missing", "expired", "expires_30")
    ]
    return {
        "on_date": judged.isoformat(),
        "members": rows,
        "counts": counts,
        "attention": attention,
        "partial": bool(attention),
    }


def reassessment_due(
    store: Store, *, on_date: str | None = None, within_days: int = 90
) -> values.Report:
    """Live assessments expiring or awaiting reassessment, soonest first."""
    judged = _judged_day(on_date)
    span = values.require_int_range(within_days, field="within_days", minimum=0, maximum=3650)
    horizon = judged + timedelta(days=span)
    due = [
        assessment.view(judged)
        for assessment in list_assessments(store, status="live")
        if assessment.valid_until <= horizon.isoformat() or assessment.result == "not_yet_competent"
    ]
    due.sort(key=lambda row: (str(row["valid_until"]), str(row["crew_code"])))
    return {
        "on_date": judged.isoformat(),
        "within_days": span,
        "due": due,
        "count": len(due),
        "not_yet_competent": sum(1 for row in due if row["result"] == "not_yet_competent"),
        "partial": bool(due),
    }

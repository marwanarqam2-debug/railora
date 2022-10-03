"""Crew certifications: medical, traction, route and safety currency.

Route qualification says a member knows a line; certification says they
are currently allowed to work it. Each role needs a set of certificate
kinds, each certificate carries an expiry, and compliance is derived
from the latest live certificate of each kind -- never stored, so a
revocation or a lapsed renewal shows up everywhere immediately.
Renewing early extends from the current expiry, not from today, so
nobody is punished for renewing ahead of time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import crew, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

CERT_KINDS = ("medical", "traction", "route", "safety", "first_aid")
REQUIRED_CERTS: dict[str, tuple[str, ...]] = {
    "driver": ("medical", "traction", "safety"),
    "conductor": ("medical", "safety", "first_aid"),
    "shunter": ("safety", "route"),
}
DUE_SOON_DAYS = 60


@dataclass(frozen=True)
class Certification(records.Record):
    id: int
    crew_code: str
    kind: str
    issued_on: str
    expires_on: str
    issuer: str
    status: str
    revoked_by: str | None = None
    revoke_reason: str | None = None

    def state_on(self, day: date) -> str:
        if self.status == "revoked":
            return "revoked"
        expiry = date.fromisoformat(self.expires_on)
        if expiry < day:
            return "expired"
        if expiry - day <= timedelta(days=DUE_SOON_DAYS):
            return "due_soon"
        return "current"

    def view(self, day: date) -> dict[str, object]:
        shown = self.to_dict()
        shown["state"] = self.state_on(day)
        shown["days_left"] = (date.fromisoformat(self.expires_on) - day).days
        return shown


_cert_from_row = records.row_factory(Certification)
_CERT_SELECT = (
    "SELECT c.id, m.code AS crew_code, c.kind, c.issued_on, c.expires_on, "
    "c.issuer, c.status, c.revoked_by, c.revoke_reason "
    "FROM crew_certifications c JOIN crew_members m ON m.id = c.crew_id "
)


def _live_cert(store: Store, crew_id: int, kind: str) -> Certification | None:
    row = store.fetchone(
        _CERT_SELECT + "WHERE c.crew_id = ? AND c.kind = ? AND c.status = 'live' "
        "ORDER BY c.expires_on DESC, c.id DESC LIMIT 1",
        (crew_id, kind),
    )
    return _cert_from_row(row) if row is not None else None


def get_certification(store: Store, cert_id: int) -> Certification:
    return get_one(store, _CERT_SELECT + "WHERE c.id = ?", cert_id, _cert_from_row, "certification")


def _valid_days(valid_days: int) -> int:
    return values.require_int_range(valid_days, field="valid_days", minimum=1, maximum=36500)


def grant_certification(
    store: Store,
    actor: str | None,
    crew_code: str,
    kind: str,
    *,
    issued_on: str,
    valid_days: int,
    issuer: str,
) -> Certification:
    """Grant a certificate; a live one of the kind must not already cover it."""
    chosen_kind = values.require_choice(kind, CERT_KINDS, field="kind")
    issued = values.parse_date(issued_on, field="issued date")
    grant_span = _valid_days(valid_days)
    named_issuer = values.require_text(issuer, field="issuer", max_length=120)
    expires = issued + timedelta(days=grant_span)
    with store.mutation(actor) as who:
        member = crew.get_member(store, crew_code)
        held_already = _live_cert(store, member.id, chosen_kind)
        if held_already is not None and held_already.expires_on >= issued.isoformat():
            raise ConflictError(
                f"{member.code} already holds a live {chosen_kind} certificate "
                f"until {held_already.expires_on}; renew or revoke it instead",
                code="certification_live",
            )
        cert_id = store.insert_id(
            "INSERT INTO crew_certifications"
            "(crew_id, kind, issued_on, expires_on, issuer, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                member.id,
                chosen_kind,
                issued.isoformat(),
                expires.isoformat(),
                named_issuer,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "crew.cert_grant",
            "crew_member",
            member.code,
            f"{chosen_kind} until {expires.isoformat()}",
        )
    return get_certification(store, cert_id)


def renew_certification(
    store: Store,
    actor: str | None,
    cert_id: int,
    *,
    renewed_on: str,
    valid_days: int,
) -> Certification:
    """Extend a live certificate from its expiry (or renewal date if lapsed)."""
    renewed = values.parse_date(renewed_on, field="renewed date")
    renew_span = _valid_days(valid_days)
    with store.mutation(actor) as who:
        cert = get_certification(store, cert_id)
        if cert.status != "live":
            raise StateError(
                f"certification {cert_id} was revoked and cannot be renewed",
                code="certification_revoked",
            )
        if renewed.isoformat() < cert.issued_on:
            raise ValidationError("a certificate cannot be renewed before it was issued")
        extension_base = max(date.fromisoformat(cert.expires_on), renewed)
        new_expiry = extension_base + timedelta(days=renew_span)
        store.execute(
            "UPDATE crew_certifications SET expires_on = ? WHERE id = ?",
            (new_expiry.isoformat(), cert_id),
        )
        store.audit(
            who,
            "crew.cert_renew",
            "crew_member",
            cert.crew_code,
            f"{cert.kind} until {new_expiry.isoformat()}",
        )
    return get_certification(store, cert_id)


def revoke_certification(
    store: Store, actor: str | None, cert_id: int, *, reason: str
) -> Certification:
    stated = values.require_text(reason, field="revoke reason", max_length=300)
    with store.mutation(actor) as who:
        cert = get_certification(store, cert_id)
        if cert.status != "live":
            raise StateError(
                f"certification {cert_id} is already revoked",
                code="certification_revoked",
            )
        store.execute(
            "UPDATE crew_certifications SET status = 'revoked', "
            "revoked_by = ?, revoke_reason = ? WHERE id = ?",
            (who, stated, cert_id),
        )
        store.audit(who, "crew.cert_revoke", "crew_member", cert.crew_code, stated)
    return get_certification(store, cert_id)


def _standing_day(on_date: str | None) -> date:
    if on_date is None:
        return date.today()
    return values.parse_date(on_date, field="on date")


def list_certifications(
    store: Store,
    *,
    crew_code: str | None = None,
    kind: str | None = None,
    on_date: str | None = None,
) -> list[dict[str, object]]:
    as_of = _standing_day(on_date)
    clauses: list[str] = []
    params: list[object] = []
    if crew_code is not None:
        clauses.append("c.crew_id = ?")
        params.append(crew.get_member(store, crew_code).id)
    if kind is not None:
        clauses.append("c.kind = ?")
        params.append(values.require_choice(kind, CERT_KINDS, field="kind"))
    where = ("WHERE " + " AND ".join(clauses) + " ") if clauses else ""
    listed_certs = store.query(
        _CERT_SELECT + where + "ORDER BY m.code, c.kind, c.expires_on",
        tuple(params),
        _cert_from_row,
    )
    return [cert.view(as_of) for cert in listed_certs]


def member_compliance(
    store: Store, crew_code: str, *, on_date: str | None = None
) -> dict[str, object]:
    """Whether a member holds every certificate their role requires."""
    assessed = crew.get_member(store, crew_code)
    checked_on = _standing_day(on_date)
    held: list[dict[str, object]] = []
    missing: list[dict[str, object]] = []
    for required_kind in REQUIRED_CERTS.get(assessed.role, ()):
        live = _live_cert(store, assessed.id, required_kind)
        if live is None:
            missing.append({"kind": required_kind, "state": "missing"})
            continue
        shown = live.view(checked_on)
        if shown["state"] == "expired":
            missing.append({"kind": required_kind, "state": "expired", "cert_id": live.id})
        else:
            held.append(shown)
    return {
        "crew": assessed.code,
        "role": assessed.role,
        "on_date": checked_on.isoformat(),
        "compliant": not missing,
        "held": held,
        "gaps": missing,
        "due_soon": [shown["kind"] for shown in held if shown["state"] == "due_soon"],
    }


def compliance_gaps(store: Store, *, on_date: str | None = None) -> dict[str, object]:
    """Every member who may not work their role on the given day."""
    census_day = _standing_day(on_date)
    members = crew.list_members(store)
    blocked = [
        standing
        for member in members
        if not (standing := member_compliance(store, member.code, on_date=census_day.isoformat()))[
            "compliant"
        ]
    ]
    return {
        "on_date": census_day.isoformat(),
        "members": len(members),
        "blocked": len(blocked),
        "partial": bool(blocked),
        "gaps": blocked,
    }


def expiry_horizon(store: Store, *, on_date: str, within_days: int = 90) -> dict[str, object]:
    """Live certificates expiring inside the horizon, soonest first."""
    horizon_start = values.parse_date(on_date, field="on date")
    span = values.require_int_range(within_days, field="within_days", minimum=0, maximum=3650)
    horizon = horizon_start + timedelta(days=span)
    certs = store.query(
        _CERT_SELECT + "WHERE c.status = 'live' AND c.expires_on >= ? AND c.expires_on <= ? "
        "ORDER BY c.expires_on, m.code",
        (horizon_start.isoformat(), horizon.isoformat()),
        _cert_from_row,
    )
    return {
        "on_date": horizon_start.isoformat(),
        "within_days": span,
        "expiring": [cert.view(horizon_start) for cert in certs],
        "count": len(certs),
        "partial": bool(certs),
    }


def certification_report(store: Store, *, on_date: str | None = None) -> dict[str, object]:
    report_day = _standing_day(on_date)
    certs = store.query(_CERT_SELECT + "ORDER BY c.kind", (), _cert_from_row)
    by_kind: dict[str, dict[str, int]] = {}
    states = {"current": 0, "due_soon": 0, "expired": 0, "revoked": 0}
    for cert in certs:
        bucket = by_kind.setdefault(
            cert.kind, {"current": 0, "due_soon": 0, "expired": 0, "revoked": 0}
        )
        state = cert.state_on(report_day)
        bucket[state] += 1
        states[state] += 1
    standing = compliance_gaps(store, on_date=report_day.isoformat())
    return {
        "on_date": report_day.isoformat(),
        "certificates": len(certs),
        "by_kind": by_kind,
        "states": states,
        "members_blocked": standing["blocked"],
        "partial": bool(standing["blocked"]),
    }


def requirement_matrix(store: Store, *, on_date: str | None = None) -> dict[str, object]:
    """Required kinds per role with how many members currently satisfy each."""
    matrix_day = _standing_day(on_date)
    roster = crew.list_members(store)
    roles: dict[str, dict[str, object]] = {}
    for role_name, kinds in REQUIRED_CERTS.items():
        holders = [person for person in roster if person.role == role_name]
        per_kind: dict[str, int] = {}
        for needed in kinds:
            satisfied = 0
            for person in holders:
                live = _live_cert(store, person.id, needed)
                if live is not None and live.state_on(matrix_day) != "expired":
                    satisfied += 1
            per_kind[needed] = satisfied
        roles[role_name] = {
            "members": len(holders),
            "required": list(kinds),
            "satisfied_by_kind": per_kind,
            "fully_compliant": sum(
                1
                for person in holders
                if member_compliance(store, person.code, on_date=matrix_day.isoformat())[
                    "compliant"
                ]
            ),
        }
    return {"on_date": matrix_day.isoformat(), "roles": roles, "partial": False}

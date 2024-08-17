"""Duty swaps, fatigue scoring and uncovered-duty escalation.

Split from :mod:`railora.rostering` at the change-and-report seam:
periods and templates plan the roster there, while everything that
changes a published roster or judges it lives here. A swap is
requested, then approved by someone other than the requester after
the full rule engine revalidates the incoming member at approval
time, so a swap approved days later cannot smuggle in a duty that has
since become illegal. Fatigue and escalation are derived reports over
the same roster payroll prices, never stored scores that could drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import (
    crew,
    crew_coverage,
    crew_roster,
    duty_rules,
    records,
    timetable,
    values,
)
from railora.errors import (
    ConflictError,
    NotFoundError,
    StateError,
    ValidationError,
    second_person,
)
from railora.records import store_filter
from railora.store import Store, utc_now_iso

SWAP_STATUSES = ("requested", "approved", "rejected", "cancelled")


@dataclass(frozen=True)
class DutySwap(records.Record):
    id: int
    reference: str
    service_code: str
    service_date: str
    from_crew: str
    to_crew: str
    reason: str
    status: str
    requested_by: str
    decided_by: str | None = None
    decision_note: str | None = None


_swap_from_row = records.row_factory(DutySwap)
_SWAP_SELECT = (
    "SELECT s.id, s.reference, s.service_code, s.service_date, "
    "f.code AS from_crew, t.code AS to_crew, s.reason, s.status, "
    "s.requested_by, s.decided_by, s.decision_note FROM duty_swap_requests s "
    "JOIN crew_members f ON f.id = s.from_crew_id "
    "JOIN crew_members t ON t.id = s.to_crew_id "
)


def roster_check(
    store: Store, service_code: str, service_date: str, crew_code: str
) -> values.Report:
    """Dry-run the rule engine for one prospective rostering."""
    checked_service = timetable.get_service(store, service_code, service_date)
    checked_member = crew.get_member(store, crew_code)
    violations = crew_roster.violations_for(store, checked_service, checked_member)
    rules = duty_rules.rules_for_date(
        store, date.fromisoformat(checked_service.service_date)
    )
    return checked_service.entry(
        crew=checked_member.code,
        role=checked_member.role,
        eligible=not violations,
        violations=[item.to_dict() for item in violations],
        rules=rules.to_dict(),
        partial=bool(violations),
    )


def get_swap(store: Store, reference: str) -> DutySwap:
    wanted = values.normalise_reference(reference)
    swap_row = store.fetchone(_SWAP_SELECT + "WHERE s.reference = ?", (wanted,))
    found = records.require_found(
        swap_row, f"duty swap {wanted} does not exist", "swap_not_found"
    )
    return _swap_from_row(found)


def _incoming_violations(store: Store, swap: DutySwap) -> list[duty_rules.Violation]:
    swap_service = timetable.get_service(store, swap.service_code, swap.service_date)
    incoming_member = crew.get_member(store, swap.to_crew)
    return crew_roster.violations_for(store, swap_service, incoming_member)


def _swap_view(store: Store, swap: DutySwap) -> values.Report:
    current = _incoming_violations(store, swap)
    return {
        **swap.to_dict(),
        "violations": [item.to_dict() for item in current],
        "approvable": swap.status == "requested" and not current,
    }


def request_swap(
    store: Store,
    actor: str | None,
    service_code: str,
    service_date: str,
    from_crew: str,
    to_crew: str,
    *,
    reason: str,
) -> values.Report:
    """Ask to hand one rostered duty to another member of the same role.

    The request records even when the incoming member currently breaks
    a rule -- the violations ride along in the answer -- because the
    binding judgement is the revalidation at approval time.
    """
    stated = values.require_text(reason, field="swap reason", max_length=300)
    with store.mutation(actor) as who:
        swap_service = timetable.get_service(store, service_code, service_date)
        outgoing = crew.get_member(store, from_crew)
        incoming = crew.get_member(store, to_crew)
        if outgoing.code == incoming.code:
            raise ValidationError(
                "a duty cannot swap to its own holder", code="swap_with_self"
            )
        if outgoing.role != incoming.role:
            raise ValidationError(
                f"{outgoing.code} is a {outgoing.role}, {incoming.code} a {incoming.role}",
                code="swap_role_mismatch",
            )
        rostered = {member.code for member in crew.roster_for(store, swap_service)}
        if outgoing.code not in rostered:
            raise NotFoundError(
                f"{outgoing.code} is not rostered on {swap_service.code}",
                code="crew_not_rostered",
            )
        if incoming.code in rostered:
            raise ConflictError(
                f"{incoming.code} is already rostered on {swap_service.code}",
                code="crew_already_rostered",
            )
        pending = store.fetchone(
            "SELECT reference FROM duty_swap_requests WHERE service_code = ? "
            "AND service_date = ? AND from_crew_id = ? AND status = 'requested'",
            (swap_service.code, swap_service.service_date, outgoing.id),
        )
        if pending is not None:
            raise ConflictError(
                f"{pending['reference']} already asks to move this duty",
                code="swap_already_requested",
            )
        reference = records.new_reference(store, "duty_swap_requests", "SW")
        swap_row = (
            reference,
            swap_service.code,
            swap_service.service_date,
            outgoing.id,
            incoming.id,
            stated,
            who,
            utc_now_iso(),
        )
        store.execute(
            "INSERT INTO duty_swap_requests(reference, service_code, service_date, "
            "from_crew_id, to_crew_id, reason, requested_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            swap_row,
        )
        store.audit(
            who,
            "roster.swap_request",
            "service",
            swap_service.ref,
            f"{outgoing.code}->{incoming.code}",
        )
    return _swap_view(store, get_swap(store, reference))


_list_swaps = records.list_factory(
    _SWAP_SELECT,
    _swap_from_row,
    "s.id",
    (
        records.choice_filter("status", "s.status", SWAP_STATUSES, field="status"),
        store_filter(
            "crew_code",
            "s.from_crew_id OR s.to_crew_id",
            lambda store, code: crew.get_member(store, code).id if code else None,
        ),
    ),
)


def list_swaps(
    store: Store, *, status: str | None = None, crew_code: str | None = None
) -> list[values.Report]:
    swaps = _list_swaps(store, status=status, crew_code=crew_code)
    return [_swap_view(store, swap) for swap in swaps]


def _decide_swap(
    store: Store, actor: str | None, reference: str, *, decision: str, note: str | None
) -> values.Report:
    with store.mutation(actor) as who:
        swap = get_swap(store, reference)
        if swap.status != "requested":
            raise StateError(
                f"duty swap {swap.reference} is {swap.status}", code="swap_closed"
            )
        if decision != "cancelled":
            second_person(
                who,
                swap.requested_by,
                "a duty swap is decided by someone other than its requester",
            )
        if decision == "approved":
            current = _incoming_violations(store, swap)
            if current:
                first = current[0]
                raise ConflictError(
                    f"swap no longer legal: {first.message}", code=first.code
                )
            crew_roster.replace_crew(
                store,
                who,
                swap.service_code,
                swap.service_date,
                swap.from_crew,
                swap.to_crew,
            )
        store.execute(
            "UPDATE duty_swap_requests SET status = ?, decided_by = ?, "
            "decision_note = ?, decided_at = ? WHERE id = ?",
            (decision, who, note, utc_now_iso(), swap.id),
        )
        store.audit(
            who, f"roster.swap_{decision}", "duty_swap", swap.reference, note or ""
        )
    return _swap_view(store, get_swap(store, reference))


def approve_swap(
    store: Store, actor: str | None, reference: str, *, note: str | None = None
) -> values.Report:
    """Approve after revalidating the incoming member against every rule."""
    return _decide_swap(store, actor, reference, decision="approved", note=note)


def reject_swap(
    store: Store, actor: str | None, reference: str, *, note: str | None = None
) -> values.Report:
    return _decide_swap(store, actor, reference, decision="rejected", note=note)


def cancel_swap(store: Store, actor: str | None, reference: str) -> values.Report:
    return _decide_swap(store, actor, reference, decision="cancelled", note=None)


@values.range_report
def fatigue_report(store: Store, start: date, end: date) -> values.Report:
    """Fatigue score per member from the roster payroll also prices.

    Score points are transparent arithmetic, not a black box: one per
    duty hour, four per night duty, five per consecutive day beyond
    four, and one per weekly hour beyond forty. Payslip minutes priced
    in the range ride along so fatigue and pay can be read together.
    """
    scored_members: list[values.Report] = []
    for member in crew.list_members(store):
        duties = [
            (duty_service, duty_window)
            for duty_service, duty_window in crew.duties_for(store, member)
            if start.isoformat() <= duty_service.service_date <= end.isoformat()
        ]
        duties.sort(key=lambda item: item[1][0])
        if not duties:
            continue
        total = sum(window[1] - window[0] for _service, window in duties)
        nights = sum(
            1 for _service, window in duties if duty_rules.is_night_window(window)
        )
        worked = {date.fromisoformat(service.service_date) for service, _w in duties}
        longest_run = max(duty_rules.consecutive_run(worked, day) for day in worked)
        weekly: dict[tuple[int, int], int] = {}
        for service, window in duties:
            key = duty_rules.week_key(date.fromisoformat(service.service_date))
            weekly[key] = weekly.get(key, 0) + window[1] - window[0]
        busiest_week = max(weekly.values())
        rests = [
            duties[index + 1][1][0] - duties[index][1][1]
            for index in range(len(duties) - 1)
        ]
        score = (
            total // 60
            + 4 * nights
            + 5 * max(0, longest_run - 4)
            + max(0, busiest_week // 60 - 40)
        )
        band = (
            "severe"
            if score >= 50
            else "high"
            if score >= 35
            else "moderate"
            if score >= 20
            else "low"
        )
        priced = store.scalar_int(
            "SELECT COALESCE(SUM(duty_minutes), 0) AS total FROM crew_payslips "
            "WHERE crew_code = ? AND status <> 'void' "
            "AND period_start >= ? AND period_start <= ?",
            (member.code, start.isoformat(), end.isoformat()),
            "total",
        )
        scored_members.append(
            {
                **member.identity_fields(),
                "duties": len(duties),
                "duty_minutes": total,
                "night_duties": nights,
                "longest_consecutive_days": longest_run,
                "busiest_week_minutes": busiest_week,
                "min_rest_min": min(rests) if rests else None,
                "payslip_minutes": priced,
                "fatigue_score": score,
                "band": band,
            }
        )
    scored_members.sort(
        key=lambda item: (-records.as_int(item["fatigue_score"]), str(item["crew"]))
    )
    return {
        "members": scored_members,
        "flagged": sum(
            1 for item in scored_members if item["band"] in ("high", "severe")
        ),
        "partial": any(item["band"] in ("high", "severe") for item in scored_members),
    }


def escalation_report(
    store: Store, from_date: str, to_date: str, *, on_date: str
) -> values.Report:
    """Uncovered duties ranked by how soon they bite, worst first."""
    judged_on = values.parse_date(on_date, field="on date")
    gaps = crew_coverage.coverage_gaps(store, from_date, to_date)
    ranked_gaps: list[values.Report] = []
    for gap in gaps["entries"]:  # type: ignore[attr-defined]
        if not isinstance(gap, dict):
            continue
        days_until = (date.fromisoformat(str(gap["date"])) - judged_on).days
        level = (
            "critical"
            if days_until <= 0
            else "high"
            if days_until <= 2
            else "medium"
            if days_until <= 7
            else "low"
        )
        roles = gap["missing_roles"] if isinstance(gap["missing_roles"], list) else []
        ranked_gaps.append(
            {
                **gap,
                "days_until": days_until,
                "escalation": level,
                "fillable": any(
                    isinstance(role, dict)
                    and records.as_int(role["eligible_candidates"]) > 0
                    for role in roles
                ),
            }
        )
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    ranked_gaps.sort(
        key=lambda item: (order[str(item["escalation"])], str(item["date"]))
    )
    by_level = {
        level: sum(1 for item in ranked_gaps if item["escalation"] == level)
        for level in order
    }
    return values.range_entry(
        from_date,
        to_date,
        on_date=judged_on.isoformat(),
        uncovered_services=len(ranked_gaps),
        by_escalation=by_level,
        entries=ranked_gaps,
        partial=bool(ranked_gaps),
    )

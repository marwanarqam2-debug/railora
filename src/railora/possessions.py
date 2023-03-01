"""Engineering possessions: planned closures of a track section.

A possession is proposed, approved by a second person (never its creator),
then active, then completed; it can be cancelled before it starts.
Approval is refused while any published service traverses the section
during the possession window, or another approved possession overlaps it --
the conflict is reported, not silently overridden. It is likewise
refused while a high-residual safety hazard on the section or either
end station has no approved risk assessment covering it for this
possession (see :mod:`railora.safety_assessments`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta

from railora import network, records, safety, scheduling, timetable, values
from railora.errors import ConflictError, Transitions, ValidationError, require_transition
from railora.records import get_one
from railora.store import Store, utc_now_iso

POSSESSION_STATUSES = ("proposed", "approved", "active", "completed", "cancelled")
_POSSESSION_TRANSITIONS: Transitions = {
    "proposed": ("approved", "cancelled"),
    "approved": ("active", "cancelled"),
    "active": ("completed",),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class Possession(records.Record):
    id: int
    section_id: int
    from_code: str
    to_code: str
    possession_date: str
    start_min: int
    end_min: int
    reason: str
    status: str
    created_by: str
    approved_by: str | None

    presentation_drop = ("from_code", "to_code", "start_min", "end_min")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "section": f"{self.from_code}-{self.to_code}",
            "start": values.format_clock(self.start_min),
            "end": values.format_clock(self.end_min),
        }


_POSSESSION_SELECT = (
    "SELECT p.*, s.from_code AS from_code, s.to_code AS to_code "
    "FROM possessions p JOIN sections s ON s.id = p.section_id "
)


_from_row = records.row_factory(Possession)


def get_possession(store: Store, possession_id: int) -> Possession:
    return get_one(
        store, _POSSESSION_SELECT + "WHERE p.id = ?", possession_id, _from_row, "possession"
    )


def _validated_window(start_min: int, end_min: int) -> tuple[int, int]:
    start = values.require_int_range(start_min, field="start", minimum=0, maximum=2879)
    end = values.require_int_range(end_min, field="end", minimum=0, maximum=2879)
    if end <= start:
        raise ValidationError("possession end must be after its start")
    return start, end


def _section_for(store: Store, from_code: str, to_code: str) -> network.Section:
    first = network.get_station(store, from_code)
    second = network.get_station(store, to_code)
    section = network.section_between(store, first.code, second.code)
    if section is None:
        raise ConflictError(
            f"no track section connects {first.code} and {second.code}",
            code="no_section",
        )
    return section


def _insert_possession(
    store: Store,
    *,
    section_id: int,
    possession_date: str,
    start_min: int,
    end_min: int,
    reason: str,
    created_by: str,
) -> int:
    return store.insert_id(
        "INSERT INTO possessions(section_id, possession_date, start_min, end_min, "
        "reason, status, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'proposed', ?, ?)",
        (section_id, possession_date, start_min, end_min, reason, created_by, utc_now_iso()),
    )


def propose_possession(
    store: Store,
    actor: str | None,
    from_code: str,
    to_code: str,
    possession_date: str,
    *,
    start_min: int,
    end_min: int,
    reason: str,
) -> Possession:
    start, end = _validated_window(start_min, end_min)
    day = values.parse_date(possession_date, field="possession date").isoformat()
    why = values.require_text(reason, field="reason")
    with store.mutation(actor) as who:
        section = _section_for(store, from_code, to_code)
        possession_id = _insert_possession(
            store,
            section_id=section.id,
            possession_date=day,
            start_min=start,
            end_min=end,
            reason=why,
            created_by=who,
        )
        store.audit(who, "possession.propose", "possession", str(possession_id), why)
    return get_possession(store, possession_id)


def possession_conflicts(store: Store, possession: Possession) -> list[dict[str, object]]:
    """Published services and approved possessions clashing with this window."""
    conflicts = scheduling.services_traversing(
        store,
        possession.section_id,
        possession.possession_date,
        possession.start_min,
        possession.end_min,
    )
    clash_rows = store.fetchall(
        "SELECT * FROM possessions WHERE section_id = ? AND possession_date = ? "
        "AND id <> ? AND status IN ('approved', 'active') "
        "AND start_min < ? AND ? < end_min",
        (
            possession.section_id,
            possession.possession_date,
            possession.id,
            possession.end_min,
            possession.start_min,
        ),
    )
    for row in clash_rows:
        conflicts.append(
            {
                "kind": "possession",
                "possession_id": row["id"],
                "detail": f"possession {row['id']} already closes this section then",
            }
        )
    return conflicts


def _require_no_conflicts(store: Store, possession: Possession, verb: str) -> None:
    conflicts = possession_conflicts(store, possession)
    if conflicts:
        raise ConflictError(
            f"{verb} possession {possession.id} would conflict: {conflicts[0]['detail']}",
            code="possession_conflict",
        )


def _require_safety_clearance(store: Store, possession: Possession) -> None:
    blocking = safety.blocking_hazards(
        store,
        possession_id=possession.id,
        section_id=possession.section_id,
        from_code=possession.from_code,
        to_code=possession.to_code,
    )
    if blocking:
        first = blocking[0]
        raise ConflictError(
            f"approving possession {possession.id} is blocked by hazard "
            f"{first['reference']} ({first['title']}) at {first['residual_band']} "
            f"residual risk {first['residual_score']}; an approved risk assessment "
            "covering it for this possession is required first",
            code="safety_hazard_blocking",
        )


def transition_possession(
    store: Store, actor: str | None, possession_id: int, target: str
) -> Possession:
    wanted = values.require_choice(target, POSSESSION_STATUSES, field="status")
    with store.mutation(actor) as who:
        possession = get_possession(store, possession_id)
        require_transition(
            f"possession {possession.id}", possession.status, wanted, _POSSESSION_TRANSITIONS
        )
        if wanted == "approved":
            if who == possession.created_by:
                raise ConflictError(
                    "a possession must be approved by someone other than its creator",
                    code="segregation_of_duties",
                )
            _require_no_conflicts(store, possession, "approving")
            _require_safety_clearance(store, possession)
            store.execute(
                "UPDATE possessions SET status = 'approved', approved_by = ? WHERE id = ?",
                (who, possession.id),
            )
        elif wanted == "active":
            _require_no_conflicts(store, possession, "activating")
            store.execute("UPDATE possessions SET status = 'active' WHERE id = ?", (possession.id,))
        else:
            store.execute("UPDATE possessions SET status = ? WHERE id = ?", (wanted, possession.id))
        store.audit(
            who,
            f"possession.{wanted}",
            "possession",
            str(possession.id),
            f"{possession.status}->{wanted}",
        )
    return get_possession(store, possession_id)


def propose_series(
    store: Store,
    actor: str | None,
    from_code: str,
    to_code: str,
    *,
    start_date: str,
    end_date: str,
    weekdays: tuple[int, ...],
    start_min: int,
    end_min: int,
    reason: str,
) -> dict[str, object]:
    """Propose the same closure on chosen weekdays across a range.

    The series is atomic: if any occurrence would overlap an approved
    or active possession on the section, or duplicate an existing
    proposed closure in the same window, nothing is created and the
    offending date is named. Each occurrence is then approved (or not)
    on its own merits, with the usual second-person rule.
    """
    start, end = _validated_window(start_min, end_min)
    first_day, last_day = values.parse_date_range(start_date, end_date, max_days=366)
    why = values.require_text(reason, field="reason")
    chosen = sorted(set(weekdays))
    if not chosen or any(day < 0 or day > 6 for day in chosen):
        raise ValidationError(
            "weekdays must be a non-empty set of 0 (Monday) to 6 (Sunday)",
            code="bad_weekdays",
        )
    occurrences = [
        first_day + timedelta(days=offset)
        for offset in range((last_day - first_day).days + 1)
        if (first_day + timedelta(days=offset)).weekday() in chosen
    ]
    if not occurrences:
        raise ValidationError("no chosen weekday falls inside that range", code="empty_series")
    if len(occurrences) > 104:
        raise ValidationError(
            f"series would create {len(occurrences)} possessions; 104 at most",
            code="series_too_large",
        )
    with store.mutation(actor) as who:
        section = _section_for(store, from_code, to_code)
        for day in occurrences:
            clash = store.fetchone(
                "SELECT id, status FROM possessions WHERE section_id = ? "
                "AND possession_date = ? AND status IN ('proposed', 'approved', 'active') "
                "AND start_min < ? AND ? < end_min ORDER BY id LIMIT 1",
                (section.id, day.isoformat(), end, start),
            )
            if clash is not None:
                raise ConflictError(
                    f"possession {clash['id']} ({clash['status']}) already closes "
                    f"this section on {day.isoformat()} in that window; "
                    "no part of the series was created",
                    code="possession_series_conflict",
                )
        created = [
            _insert_possession(
                store,
                section_id=section.id,
                possession_date=day.isoformat(),
                start_min=start,
                end_min=end,
                reason=why,
                created_by=who,
            )
            for day in occurrences
        ]
        store.audit(
            who,
            "possession.propose_series",
            "possession",
            str(created[0]),
            f"{len(created)} occurrences {occurrences[0]}..{occurrences[-1]}",
        )
    return {
        "section": f"{section.from_code}-{section.to_code}",
        "weekdays": chosen,
        "count": len(created),
        "possessions": [get_possession(store, item).to_dict() for item in created],
    }


def possession_impact(store: Store, possession_id: int) -> dict[str, object]:
    """What a closure would disturb: services, sales, freight and crew.

    Draft and published services traversing the section inside the
    window are listed with the tickets sold, freight booked, crew
    rostered and units formed on them, so approval is an informed
    decision rather than a leap. Counts are one batched aggregate
    query over the affected services.
    """
    possession = get_possession(store, possession_id)
    impact_sections = network.sections_by_pair(store)
    affected: list[dict[str, object]] = []
    service_ids: list[int] = []
    for service in timetable.list_services(store, service_date=possession.possession_date):
        if service.status not in ("draft", "published"):
            continue
        for traversal in scheduling.traversals(store, service, impact_sections):
            if traversal.section_id != possession.section_id:
                continue
            if scheduling.overlaps(
                traversal.start_min,
                traversal.end_min,
                possession.start_min,
                possession.end_min,
                0,
            ):
                service_ids.append(service.id)
                affected.append(
                    {
                        "service": service.code,
                        "status": service.status,
                        "kind": service.kind,
                        "traverses": f"{traversal.from_code}-{traversal.to_code}",
                        "from": values.format_clock(traversal.start_min),
                        "to": values.format_clock(traversal.end_min),
                    }
                )
                break
    totals = {"tickets_sold": 0, "freight_kg": 0, "crew_rostered": 0, "units_formed": 0}
    if service_ids:
        row = records.require_row(
            store.fetchone(
                "SELECT "
                "(SELECT COUNT(*) FROM tickets WHERE status IN ('sold', 'used') "
                " AND service_id IN (SELECT value FROM json_each(?))) AS tickets_sold, "
                "(SELECT COALESCE(SUM(weight_kg), 0) FROM consignments "
                " WHERE status IN ('booked', 'loaded', 'in_transit') "
                " AND service_id IN (SELECT value FROM json_each(?))) AS freight_kg, "
                "(SELECT COUNT(*) FROM roster "
                " WHERE service_id IN (SELECT value FROM json_each(?))) AS crew_rostered, "
                "(SELECT COUNT(*) FROM formations "
                " WHERE service_id IN (SELECT value FROM json_each(?))) AS units_formed",
                (json.dumps(service_ids),) * 4,
            ),
            "possession impact aggregate",
        )
        totals = {name: int(row[name]) for name in totals}
    cost_row = records.require_row(
        store.fetchone(
            "SELECT "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM possession_estimates "
            " WHERE possession_id = ? AND status = 'approved') AS estimate_cents, "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM possession_cost_entries "
            " WHERE possession_id = ?) AS actual_cents",
            (possession.id, possession.id),
        ),
        "possession cost aggregate",
    )
    return {
        "possession": possession.to_dict(),
        "services_affected": len(affected),
        "services": affected,
        **totals,
        "cost_estimate_cents": int(cost_row["estimate_cents"]),
        "cost_actual_cents": int(cost_row["actual_cents"]),
        "safety_blocking_hazards": safety.blocking_hazards(
            store,
            possession_id=possession.id,
            section_id=possession.section_id,
            from_code=possession.from_code,
            to_code=possession.to_code,
        ),
        "partial": bool(affected),
    }


def list_possessions(
    store: Store, *, possession_date: str | None = None, status: str | None = None
) -> list[Possession]:
    day = (
        values.parse_date(possession_date, field="possession date").isoformat()
        if possession_date
        else None
    )
    wanted = values.require_choice(status, POSSESSION_STATUSES, field="status") if status else None
    return store.query(
        _POSSESSION_SELECT + "WHERE (? IS NULL OR p.possession_date = ?) "
        "AND (? IS NULL OR p.status = ?) ORDER BY p.possession_date, p.start_min",
        (day, day, wanted, wanted),
        _from_row,
    )

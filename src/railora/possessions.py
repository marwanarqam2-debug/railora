"""Engineering possessions: planned closures of a track section.

A possession is proposed, approved by a second person (never its creator),
then active, then completed; it can be cancelled before it starts.
Approval is refused while any published service traverses the section
during the possession window, or another approved possession overlaps it --
the conflict is reported, not silently overridden.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from railora import network, timetable
from railora.errors import ConflictError, NotFoundError, StateError, ValidationError
from railora.store import Store, utc_now_iso
from railora.values import format_clock, parse_date, require_choice, require_int_range, require_text

POSSESSION_STATUSES = ("proposed", "approved", "active", "completed", "cancelled")
_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "proposed": ("approved", "cancelled"),
    "approved": ("active", "cancelled"),
    "active": ("completed",),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class Possession:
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

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "section_id": self.section_id,
            "section": f"{self.from_code}-{self.to_code}",
            "date": self.possession_date,
            "start": format_clock(self.start_min),
            "end": format_clock(self.end_min),
            "reason": self.reason,
            "status": self.status,
            "created_by": self.created_by,
            "approved_by": self.approved_by,
        }


def _from_row(store: Store, row: sqlite3.Row) -> Possession:
    section = network.get_section(store, row["section_id"])
    return Possession(
        id=row["id"], section_id=row["section_id"], from_code=section.from_code,
        to_code=section.to_code, possession_date=row["possession_date"],
        start_min=row["start_min"], end_min=row["end_min"], reason=row["reason"],
        status=row["status"], created_by=row["created_by"], approved_by=row["approved_by"],
    )


def get_possession(store: Store, possession_id: int) -> Possession:
    row = store.fetchone("SELECT * FROM possessions WHERE id = ?", (possession_id,))
    if row is None:
        raise NotFoundError(
            f"possession {possession_id} does not exist", code="possession_not_found"
        )
    return _from_row(store, row)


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
    start = require_int_range(start_min, field="start", minimum=0, maximum=2879)
    end = require_int_range(end_min, field="end", minimum=0, maximum=2879)
    if end <= start:
        raise ValidationError("possession end must be after its start")
    day = parse_date(possession_date, field="possession date").isoformat()
    why = require_text(reason, field="reason")
    with store.mutation(actor) as who:
        first = network.get_station(store, from_code)
        second = network.get_station(store, to_code)
        section = network.section_between(store, first.code, second.code)
        if section is None:
            raise ConflictError(
                f"no track section connects {first.code} and {second.code}",
                code="no_section",
            )
        cursor = store.execute(
            "INSERT INTO possessions(section_id, possession_date, start_min, end_min, "
            "reason, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'proposed', ?, ?)",
            (section.id, day, start, end, why, who, utc_now_iso()),
        )
        possession_id = int(cursor.lastrowid or 0)
        store.audit(who, "possession.propose", "possession", str(possession_id), why)
    return get_possession(store, possession_id)


def possession_conflicts(store: Store, possession: Possession) -> list[dict[str, object]]:
    """Published services and approved possessions clashing with this window."""
    conflicts: list[dict[str, object]] = []
    services = timetable.list_services(
        store, service_date=possession.possession_date, status="published"
    )
    for service in services:
        for traversal in timetable.traversals(store, service):
            if traversal.section_id != possession.section_id:
                continue
            if traversal.start_min < possession.end_min and possession.start_min < traversal.end_min:
                conflicts.append(
                    {
                        "kind": "service",
                        "service": service.code,
                        "detail": (
                            f"{service.code} traverses {traversal.from_code}-"
                            f"{traversal.to_code} "
                            f"{format_clock(traversal.start_min)}-"
                            f"{format_clock(traversal.end_min)} during the possession"
                        ),
                    }
                )
    rows = store.fetchall(
        "SELECT * FROM possessions WHERE section_id = ? AND possession_date = ? "
        "AND id <> ? AND status IN ('approved', 'active')",
        (possession.section_id, possession.possession_date, possession.id),
    )
    for row in rows:
        if row["start_min"] < possession.end_min and possession.start_min < row["end_min"]:
            conflicts.append(
                {
                    "kind": "possession",
                    "possession_id": row["id"],
                    "detail": f"possession {row['id']} already closes this section then",
                }
            )
    return conflicts


def transition_possession(
    store: Store, actor: str | None, possession_id: int, target: str
) -> Possession:
    wanted = require_choice(target, POSSESSION_STATUSES, field="status")
    with store.mutation(actor) as who:
        possession = get_possession(store, possession_id)
        if wanted not in _TRANSITIONS[possession.status]:
            raise StateError(
                f"possession {possession.id} cannot go from {possession.status} to {wanted}",
                code="illegal_transition",
            )
        if wanted == "approved":
            if who == possession.created_by:
                raise ConflictError(
                    "a possession must be approved by someone other than its creator",
                    code="segregation_of_duties",
                )
            conflicts = possession_conflicts(store, possession)
            if conflicts:
                raise ConflictError(
                    f"approving possession {possession.id} would conflict: "
                    f"{conflicts[0]['detail']}",
                    code="possession_conflict",
                )
            store.execute(
                "UPDATE possessions SET status = 'approved', approved_by = ? WHERE id = ?",
                (who, possession.id),
            )
        else:
            store.execute(
                "UPDATE possessions SET status = ? WHERE id = ?", (wanted, possession.id)
            )
        store.audit(
            who, f"possession.{wanted}", "possession", str(possession.id),
            f"{possession.status}->{wanted}",
        )
    return get_possession(store, possession_id)


def list_possessions(
    store: Store, *, possession_date: str | None = None, status: str | None = None
) -> list[Possession]:
    day = (
        parse_date(possession_date, field="possession date").isoformat()
        if possession_date else None
    )
    wanted = require_choice(status, POSSESSION_STATUSES, field="status") if status else None
    rows = store.fetchall(
        "SELECT * FROM possessions WHERE (? IS NULL OR possession_date = ?) "
        "AND (? IS NULL OR status = ?) ORDER BY possession_date, start_min",
        (day, day, wanted, wanted),
    )
    return [_from_row(store, row) for row in rows]

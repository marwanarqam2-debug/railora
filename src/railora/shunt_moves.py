"""Shunt moves: moving one stabled unit between depot roads.

A move is planned for a dated clock window with a named driver and
shunter -- both qualified at the depot station, neither holding an
overlapping move -- then authorised by a second person and completed,
which is the moment the unit's stabling allocation changes road.
Planning refuses a move that conflicts with a live move on either
road it touches or for the same unit, and capacity and
electrification of the destination road are checked at planning and
again at completion, because the road may have filled meanwhile.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import crew, depots, records, stabling, stock, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso

MOVE_STATUSES = ("planned", "authorised", "completed", "cancelled")
_MOVE_TRANSITIONS: Transitions = {
    "planned": ("authorised", "cancelled"),
    "authorised": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


@dataclass(frozen=True)
class ShuntMove(records.Record):
    id: int
    reference: str
    depot_code: str
    unit_code: str
    from_road: str
    to_road: str
    move_date: str
    starts_min: int
    ends_min: int
    status: str
    driver_code: str
    shunter_code: str
    reason: str
    planned_by: str
    authorised_by: str | None

    presentation_drop = ("starts_min", "ends_min")

    def presentation_extra(self) -> dict[str, object]:
        return {
            "starts": values.format_clock(self.starts_min),
            "ends": values.format_clock(self.ends_min),
            "minutes": self.ends_min - self.starts_min,
        }


_move_from_row = records.row_factory(ShuntMove)
_MOVE_SELECT = (
    "SELECT m.*, u.code AS unit_code, fr.code AS from_road, tr.code AS to_road "
    "FROM shunt_moves m JOIN stock_units u ON u.id = m.unit_id "
    "JOIN depot_roads fr ON fr.id = m.from_road_id "
    "JOIN depot_roads tr ON tr.id = m.to_road_id "
)

get_move = records.reference_getter(
    _MOVE_SELECT + "WHERE m.reference = ?", _move_from_row, "shunt move"
)


def _audit(store: Store, who: str, action: str, move: ShuntMove | str, detail: str) -> None:
    ref = move.reference if isinstance(move, ShuntMove) else move
    store.audit(who, f"depot.shunt_{action}", "shunt_move", ref, detail)


def _require_crew(store: Store, code: str, role: str, station: str) -> crew.CrewMember:
    member = crew.get_member(store, code)
    if member.role != role:
        raise ConflictError(
            f"{member.code} is a {member.role}; a shunt move needs a {role}",
            code="shunt_crew_role",
        )
    if station not in member.qualifications:
        raise ConflictError(
            f"{member.code} is not qualified at {station}", code="shunt_crew_unqualified"
        )
    return member


def _live_allocation(
    store: Store, depot_code: str, road_code: str, unit: stock.StockUnit
) -> stabling.Stabling:
    live = [
        row
        for row in stabling.list_stabling(store, depot_code=depot_code, unit_code=unit.code)
        if row.status == "stabled"
    ]
    if not live or live[0].road_code != road_code:
        raise ConflictError(
            f"unit {unit.code} is not stabled on road {road_code} at {depot_code}",
            code="unit_not_on_road",
        )
    return live[0]


def plan_move(
    store: Store,
    actor: str | None,
    depot_code: str,
    unit_code: str,
    *,
    from_road: str,
    to_road: str,
    move_date: str,
    starts_min: int,
    ends_min: int,
    driver_code: str,
    shunter_code: str,
    reason: str = "",
) -> ShuntMove:
    day = values.parse_date(move_date, field="move date")
    start = values.require_int_range(starts_min, field="starts_min", minimum=0, maximum=1439)
    end = values.require_int_range(ends_min, field="ends_min", minimum=1, maximum=1440)
    if not 5 <= end - start <= 240:
        raise ConflictError("a shunt move runs between 5 and 240 minutes", code="shunt_window")
    remark = values.optional_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        depot = depots.get_depot(store, depot_code)
        if depot.status != "active":
            raise StateError(f"depot {depot.code} is closed", code="depot_closed")
        origin = depots.get_road(store, depot.code, from_road)
        destination = depots.get_road(store, depot.code, to_road)
        if origin.id == destination.id:
            raise ConflictError("a shunt move changes road", code="shunt_same_road")
        if destination.status != "open":
            raise StateError(f"road {destination.code} is closed", code="road_closed")
        unit = stock.get_unit(store, unit_code)
        _live_allocation(store, depot.code, origin.code, unit)
        depots.check_road_fits(store, destination, [unit])
        driver = _require_crew(store, driver_code, "driver", depot.station_code)
        shunter = _require_crew(store, shunter_code, "shunter", depot.station_code)
        if driver.code == shunter.code:
            raise ConflictError(
                "the driver and shunter are different people", code="shunt_crew_same"
            )
        clash = store.fetchone(
            "SELECT reference FROM shunt_moves WHERE move_date = ? "
            "AND status IN ('planned', 'authorised') "
            "AND starts_min < ? AND ? < ends_min AND ("
            "from_road_id IN (?, ?) OR to_road_id IN (?, ?) OR unit_id = ? "
            "OR driver_code IN (?, ?) OR shunter_code IN (?, ?)) LIMIT 1",
            (
                day.isoformat(),
                end,
                start,
                origin.id,
                destination.id,
                origin.id,
                destination.id,
                unit.id,
                driver.code,
                shunter.code,
                driver.code,
                shunter.code,
            ),
        )
        if clash is not None:
            raise ConflictError(
                f"move {clash['reference']} already uses a road, the unit or "
                "the crew in that window",
                code="shunt_conflict",
            )
        reference = records.new_reference(store, "shunt_moves", "SHU")
        store.execute(
            "INSERT INTO shunt_moves(reference, depot_code, unit_id, from_road_id, "
            "to_road_id, move_date, starts_min, ends_min, driver_code, shunter_code, "
            "reason, planned_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                depot.code,
                unit.id,
                origin.id,
                destination.id,
                day.isoformat(),
                start,
                end,
                driver.code,
                shunter.code,
                remark,
                who,
                utc_now_iso(),
            ),
        )
        _audit(store, who, "plan", reference, unit.code)
    return get_move(store, reference)


def transition_move(store: Store, actor: str | None, reference: str, target: str) -> ShuntMove:
    wanted = values.require_choice(target, MOVE_STATUSES, field="status")
    with store.mutation(actor) as who:
        move = get_move(store, reference)
        require_transition(f"shunt move {move.reference}", move.status, wanted, _MOVE_TRANSITIONS)
        if wanted == "authorised" and who == move.planned_by:
            raise ConflictError(
                "a shunt move is authorised by a second person", code="shunt_self_authorise"
            )
        if wanted == "completed":
            unit = stock.get_unit(store, move.unit_code)
            allocation = _live_allocation(store, move.depot_code, move.from_road, unit)
            destination = depots.get_road(store, move.depot_code, move.to_road)
            if destination.status != "open":
                raise StateError(f"road {destination.code} is closed", code="road_closed")
            depots.check_road_fits(store, destination, [unit])
            store.execute(
                "UPDATE stabling_allocations SET road_id = ? WHERE id = ?",
                (destination.id, allocation.id),
            )
        store.execute(
            "UPDATE shunt_moves SET status = ?, "
            "authorised_by = CASE WHEN ? = 'authorised' THEN ? ELSE authorised_by END, "
            "completed_by = CASE WHEN ? = 'completed' THEN ? ELSE completed_by END "
            "WHERE id = ?",
            (wanted, wanted, who, wanted, who, move.id),
        )
        _audit(store, who, wanted, move, move.unit_code)
    return get_move(store, reference)


def list_moves(
    store: Store,
    *,
    depot_code: str | None = None,
    status: str | None = None,
    on_date: str | None = None,
    unit_code: str | None = None,
) -> list[ShuntMove]:
    depot = values.code_or_none(depot_code, field="depot code")
    if depot:
        depots.get_depot(store, depot)
    wanted = values.choice_or_none(status, MOVE_STATUSES, field="status")
    day = values.date_or_none(on_date, field="date")
    unit = values.code_or_none(unit_code, field="unit code")
    return store.query(
        _MOVE_SELECT + "WHERE (? IS NULL OR m.depot_code = ?) AND (? IS NULL OR m.status = ?) "
        "AND (? IS NULL OR m.move_date = ?) AND (? IS NULL OR u.code = ?) "
        "ORDER BY m.move_date, m.starts_min, m.reference",
        records.nullable_params(depot, wanted, day, unit),
        _move_from_row,
    )

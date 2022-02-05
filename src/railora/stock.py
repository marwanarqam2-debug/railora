"""Rolling stock units and the formations assigned to services.

A unit can only work a service it can physically operate: it must be
available (not in maintenance, failed or withdrawn), electric units need
every section on the route electrified, and a unit cannot be in two places
at once -- overlapping assignments on the same day are refused. Formation
seat capacity is derived from the assigned units, never stored, so it can
never disagree with the formation.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from railora import network, timetable
from railora.errors import ConflictError, NotFoundError, StateError, require_actor
from railora.store import Store, utc_now_iso
from railora.values import require_choice, require_code, require_int_range

UNIT_KINDS = ("locomotive", "dmu", "emu", "coach", "wagon")
POWER_TYPES = ("diesel", "electric", "none")
UNIT_STATUSES = ("available", "maintenance", "failed", "withdrawn")
_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("maintenance", "failed", "withdrawn"),
    "maintenance": ("available", "withdrawn"),
    "failed": ("maintenance", "withdrawn"),
    "withdrawn": (),
}
_POWERED = ("locomotive", "dmu", "emu")


@dataclass(frozen=True)
class StockUnit:
    id: int
    code: str
    kind: str
    power: str
    seats: int
    capacity_kg: int
    max_speed_kmh: int
    home_station: str
    status: str

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "code": self.code,
            "kind": self.kind,
            "power": self.power,
            "seats": self.seats,
            "capacity_kg": self.capacity_kg,
            "max_speed_kmh": self.max_speed_kmh,
            "home_station": self.home_station,
            "status": self.status,
        }


def _unit_from_row(row: sqlite3.Row) -> StockUnit:
    return StockUnit(
        id=row["id"], code=row["code"], kind=row["kind"], power=row["power"],
        seats=row["seats"], capacity_kg=row["capacity_kg"],
        max_speed_kmh=row["max_speed_kmh"],
        home_station=row["home_station"], status=row["status"],
    )


def add_unit(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    power: str,
    home_station: str,
    seats: int = 0,
    capacity_kg: int = 0,
    max_speed_kmh: int = 100,
) -> StockUnit:
    who = require_actor(actor)
    unit_code = require_code(code, field="unit code")
    unit_kind = require_choice(kind, UNIT_KINDS, field="kind")
    unit_power = require_choice(power, POWER_TYPES, field="power")
    if unit_kind in _POWERED and unit_power == "none":
        raise ConflictError(f"a {unit_kind} needs a power type", code="unit_needs_power")
    if unit_kind in ("coach", "wagon") and unit_power != "none":
        raise ConflictError(f"a {unit_kind} is unpowered; power must be none", code="unit_powered")
    if unit_kind == "emu" and unit_power != "electric":
        raise ConflictError("an emu is electric by definition", code="unit_power_mismatch")
    seat_count = require_int_range(seats, field="seats", minimum=0, maximum=1000)
    capacity = require_int_range(capacity_kg, field="capacity_kg", minimum=0, maximum=200000)
    if unit_kind != "wagon" and capacity:
        raise ConflictError("only wagons carry freight capacity", code="capacity_not_wagon")
    speed = require_int_range(max_speed_kmh, field="max_speed_kmh", minimum=10, maximum=350)
    with store.transaction():
        home = network.get_station(store, home_station)
        if store.fetchone("SELECT id FROM stock_units WHERE code = ?", (unit_code,)):
            raise ConflictError(f"unit {unit_code} already exists", code="unit_exists")
        store.execute(
            "INSERT INTO stock_units(code, kind, power, seats, capacity_kg, max_speed_kmh, "
            "home_station, "
            "status, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'available', ?, ?)",
            (unit_code, unit_kind, unit_power, seat_count, capacity, speed, home.code, who,
             utc_now_iso()),
        )
        store.audit(who, "stock.add", "stock_unit", unit_code, unit_kind)
    return get_unit(store, unit_code)


def get_unit(store: Store, code: str) -> StockUnit:
    wanted = require_code(code, field="unit code")
    row = store.fetchone("SELECT * FROM stock_units WHERE code = ?", (wanted,))
    if row is None:
        raise NotFoundError(f"unit {wanted} does not exist", code="unit_not_found")
    return _unit_from_row(row)


def list_units(store: Store, *, status: str | None = None) -> list[StockUnit]:
    wanted = require_choice(status, UNIT_STATUSES, field="status") if status else None
    rows = store.fetchall(
        "SELECT * FROM stock_units WHERE (? IS NULL OR status = ?) ORDER BY code",
        (wanted, wanted),
    )
    return [_unit_from_row(row) for row in rows]


def set_unit_status(store: Store, actor: str | None, code: str, status: str) -> StockUnit:
    who = require_actor(actor)
    wanted = require_choice(status, UNIT_STATUSES, field="status")
    with store.transaction():
        unit = get_unit(store, code)
        if wanted not in _TRANSITIONS[unit.status]:
            raise StateError(
                f"unit {unit.code} cannot go from {unit.status} to {wanted}",
                code="illegal_transition",
            )
        store.execute("UPDATE stock_units SET status = ? WHERE id = ?", (wanted, unit.id))
        store.audit(who, f"stock.{wanted}", "stock_unit", unit.code, f"{unit.status}->{wanted}")
    return get_unit(store, code)


def service_window(service: timetable.Service) -> tuple[int, int] | None:
    """Absolute (start, end) minutes for a service, or None without stops."""
    if not service.stops:
        return None
    day = date.fromisoformat(service.service_date).toordinal() * 24 * 60
    return day + service.stops[0].start_min, day + service.stops[-1].end_min


def formation(store: Store, service: timetable.Service) -> list[StockUnit]:
    rows = store.fetchall(
        "SELECT u.* FROM formations f JOIN stock_units u ON u.id = f.unit_id "
        "WHERE f.service_id = ? ORDER BY u.code",
        (service.id,),
    )
    return [_unit_from_row(row) for row in rows]


def formation_seats(store: Store, service: timetable.Service) -> int:
    row = store.fetchone(
        "SELECT COALESCE(SUM(u.seats), 0) AS seats FROM formations f "
        "JOIN stock_units u ON u.id = f.unit_id WHERE f.service_id = ?",
        (service.id,),
    )
    return int(row["seats"]) if row else 0


def assign_unit(
    store: Store, actor: str | None, service_code: str, service_date: str, unit_code: str
) -> list[StockUnit]:
    who = require_actor(actor)
    with store.transaction():
        service = timetable.get_service(store, service_code, service_date)
        if service.status in ("completed", "cancelled"):
            raise StateError(
                f"cannot assign stock to a {service.status} service", code="service_closed"
            )
        unit = get_unit(store, unit_code)
        if unit.status != "available":
            raise StateError(
                f"unit {unit.code} is {unit.status}, not available", code="unit_unavailable"
            )
        if unit.power == "electric":
            for traversal in timetable.traversals(store, service):
                section = network.get_section(store, traversal.section_id)
                if not section.electrified:
                    raise ConflictError(
                        f"electric unit {unit.code} cannot run {traversal.from_code}-"
                        f"{traversal.to_code}: section is not electrified",
                        code="section_not_electrified",
                    )
        window = service_window(service)
        if window is not None:
            rows = store.fetchall(
                "SELECT s.code AS code, s.service_date AS service_date FROM formations f "
                "JOIN services s ON s.id = f.service_id "
                "WHERE f.unit_id = ? AND f.service_id <> ? AND s.status <> 'cancelled'",
                (unit.id, service.id),
            )
            for row in rows:
                other = timetable.get_service(store, row["code"], row["service_date"])
                other_window = service_window(other)
                if other_window and window[0] < other_window[1] and other_window[0] < window[1]:
                    raise ConflictError(
                        f"unit {unit.code} already works {other.code} on "
                        f"{other.service_date} at an overlapping time",
                        code="unit_double_booked",
                    )
        try:
            store.execute(
                "INSERT INTO formations(service_id, unit_id) VALUES (?, ?)",
                (service.id, unit.id),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"unit {unit.code} is already in the formation of {service.code}",
                code="unit_already_assigned",
            ) from exc
        store.audit(
            who, "formation.assign", "service",
            f"{service.code}@{service.service_date}", unit.code,
        )
    return formation(store, timetable.get_service(store, service_code, service_date))


def unassign_unit(
    store: Store, actor: str | None, service_code: str, service_date: str, unit_code: str
) -> list[StockUnit]:
    who = require_actor(actor)
    with store.transaction():
        service = timetable.get_service(store, service_code, service_date)
        unit = get_unit(store, unit_code)
        cursor = store.execute(
            "DELETE FROM formations WHERE service_id = ? AND unit_id = ?",
            (service.id, unit.id),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(
                f"unit {unit.code} is not in the formation of {service.code}",
                code="unit_not_assigned",
            )
        store.audit(
            who, "formation.unassign", "service",
            f"{service.code}@{service.service_date}", unit.code,
        )
    return formation(store, timetable.get_service(store, service_code, service_date))


def formation_capacity_kg(store: Store, service: timetable.Service) -> int:
    row = store.fetchone(
        "SELECT COALESCE(SUM(u.capacity_kg), 0) AS capacity FROM formations f "
        "JOIN stock_units u ON u.id = f.unit_id WHERE f.service_id = ?",
        (service.id,),
    )
    return int(row["capacity"]) if row else 0

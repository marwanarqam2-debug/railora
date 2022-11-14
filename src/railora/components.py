"""Unit components: serialised parts with mileage and calendar life.

A component (engine, bogie, brake set, wheelset, door, HVAC, battery)
is installed on one unit under a unique serial, with a life limit in
kilometres, calendar days, or both. Accumulated mileage is derived,
never typed in: it sums the section lengths of every published or
completed service the unit was formed into between installation and
removal. Remaining life is therefore always consistent with the
timetable the unit actually worked. Inspection records a pass that
extends the calendar limit by a stated number of days; replacement
removes the old serial and installs the new one atomically.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, stock, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

COMPONENT_KINDS = ("engine", "bogie", "brake", "wheelset", "door", "hvac", "battery")
COMPONENT_STATUSES = ("installed", "removed")
DUE_SOON_FRACTION = 0.1


@dataclass(frozen=True)
class UnitComponent(records.Record):
    id: int
    unit_code: str
    kind: str
    serial: str
    status: str
    installed_on: str
    removed_on: str | None
    life_km: int | None
    life_days: int | None
    inspected_on: str | None
    installed_by: str


_component_from_row = records.row_factory(UnitComponent)
_COMPONENT_SELECT = (
    "SELECT c.*, u.code AS unit_code FROM unit_components c JOIN stock_units u ON u.id = c.unit_id "
)


def get_component(store: Store, component_id: int) -> UnitComponent:
    return get_one(
        store,
        _COMPONENT_SELECT + "WHERE c.id = ?",
        component_id,
        _component_from_row,
        "unit component",
    )


def _unit_distance_m(store: Store, unit_code: str, start: str, end: str | None) -> int:
    """Metres worked by a unit in formations over a date window."""
    rows = store.fetchall(
        "SELECT s.id AS service_id, s.service_date AS service_date FROM formations f "
        "JOIN stock_units u ON u.id = f.unit_id JOIN services s ON s.id = f.service_id "
        "WHERE u.code = ? AND s.status IN ('published', 'completed') "
        "AND s.service_date >= ? AND (? IS NULL OR s.service_date <= ?)",
        (unit_code, start, end, end),
    )
    # Batched: services with stops in two queries, sections in one,
    # however many formations the window holds -- no query per service
    # or per leg.
    worked_services = timetable.services_by_ids(store, [row["service_id"] for row in rows])
    mileage_sections = network.sections_by_pair(store)
    total = 0
    for worked in worked_services:
        for first, second in zip(worked.stops, worked.stops[1:], strict=False):
            leg_section = mileage_sections.get((first.station_code, second.station_code))
            if leg_section is not None:
                total += leg_section.length_m
    return total


def component_view(
    store: Store, component: UnitComponent, *, on_date: str | None = None
) -> dict[str, object]:
    """One component with derived mileage and remaining life."""
    day = values.parse_date(on_date, field="date") if on_date else date.today()
    worked_m = _unit_distance_m(
        store, component.unit_code, component.installed_on, component.removed_on
    )
    worked_km = worked_m // 1000
    age_days = (day - date.fromisoformat(component.installed_on)).days
    remaining_km = component.life_km - worked_km if component.life_km is not None else None
    remaining_days = component.life_days - age_days if component.life_days is not None else None
    overdue = (remaining_km is not None and remaining_km < 0) or (
        remaining_days is not None and remaining_days < 0
    )
    due_soon = not overdue and (
        (
            remaining_km is not None
            and component.life_km is not None
            and remaining_km <= component.life_km * DUE_SOON_FRACTION
        )
        or (
            remaining_days is not None
            and component.life_days is not None
            and remaining_days <= component.life_days * DUE_SOON_FRACTION
        )
    )
    health = (
        "removed"
        if component.status == "removed"
        else ("overdue" if overdue else "due_soon" if due_soon else "ok")
    )
    return {
        **component.to_dict(),
        "worked_km": worked_km,
        "age_days": age_days,
        "remaining_km": remaining_km,
        "remaining_days": remaining_days,
        "health": health,
    }


def _installed_component(store: Store, component_id: int) -> UnitComponent:
    component = get_component(store, component_id)
    if component.status != "installed":
        raise StateError(
            f"component {component.serial} is already removed",
            code="component_removed",
        )
    return component


def _health_counts(views: list[dict[str, object]]) -> dict[str, object]:
    return {
        "overdue": sum(1 for view in views if view["health"] == "overdue"),
        "partial": any(view["health"] == "overdue" for view in views),
    }


def install_component(
    store: Store,
    actor: str | None,
    unit_code: str,
    kind: str,
    serial: str,
    *,
    installed_on: str,
    life_km: int | None = None,
    life_days: int | None = None,
) -> dict[str, object]:
    """Install a serialised component on a unit with a life limit."""
    chosen_kind = values.require_choice(kind, COMPONENT_KINDS, field="kind")
    serial_text = values.require_text(serial, field="serial", max_length=64)
    installed = values.parse_date(installed_on, field="installed date")
    if life_km is None and life_days is None:
        raise ValidationError("a component needs a life limit in kilometres, days, or both")
    km_limit = (
        values.require_int_range(life_km, field="life_km", minimum=1, maximum=10**9)
        if life_km is not None
        else None
    )
    day_limit = (
        values.require_int_range(life_days, field="life_days", minimum=1, maximum=36500)
        if life_days is not None
        else None
    )
    with store.mutation(actor) as who:
        unit = stock.get_unit(store, unit_code)
        if unit.status == "withdrawn":
            raise StateError(
                f"unit {unit.code} is withdrawn; no component installs",
                code="unit_withdrawn",
            )
        clash = store.fetchone(
            "SELECT id FROM unit_components WHERE serial = ? AND status = 'installed'",
            (serial_text,),
        )
        if clash is not None:
            raise ConflictError(
                f"component serial {serial_text} is already installed",
                code="component_serial_installed",
            )
        component_id = store.insert_id(
            "INSERT INTO unit_components(unit_id, kind, serial, status, installed_on, "
            "life_km, life_days, installed_by, installed_at) "
            "VALUES (?, ?, ?, 'installed', ?, ?, ?, ?, ?)",
            (
                unit.id,
                chosen_kind,
                serial_text,
                installed.isoformat(),
                km_limit,
                day_limit,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "stock.component_install",
            "stock_unit",
            unit.code,
            f"{chosen_kind} {serial_text}",
        )
    return component_view(store, get_component(store, component_id))


def remove_component(
    store: Store, actor: str | None, component_id: int, *, removed_on: str
) -> dict[str, object]:
    """Remove an installed component, freezing its worked mileage."""
    removed = values.parse_date(removed_on, field="removed date")
    with store.mutation(actor) as who:
        component = _installed_component(store, component_id)
        if removed.isoformat() < component.installed_on:
            raise ValidationError("removal date must not be before installation")
        store.execute(
            "UPDATE unit_components SET status = 'removed', removed_on = ?, "
            "removed_by = ? WHERE id = ?",
            (removed.isoformat(), who, component.id),
        )
        store.audit(
            who,
            "stock.component_remove",
            "stock_unit",
            component.unit_code,
            f"{component.kind} {component.serial}",
        )
    return component_view(store, get_component(store, component_id), on_date=removed_on)


def inspect_component(
    store: Store,
    actor: str | None,
    component_id: int,
    *,
    inspected_on: str,
    extend_days: int = 0,
) -> dict[str, object]:
    """Record a passed inspection, optionally extending calendar life."""
    inspected = values.parse_date(inspected_on, field="inspected date")
    extension = values.require_int_range(extend_days, field="extend_days", minimum=0, maximum=3650)
    with store.mutation(actor) as who:
        component = _installed_component(store, component_id)
        if inspected.isoformat() < component.installed_on:
            raise ValidationError("inspection date must not be before installation")
        if extension and component.life_days is None:
            raise ValidationError("calendar extension needs a component with a day life limit")
        store.execute(
            "UPDATE unit_components SET inspected_on = ?, "
            "life_days = CASE WHEN life_days IS NULL THEN NULL ELSE life_days + ? END "
            "WHERE id = ?",
            (inspected.isoformat(), extension, component.id),
        )
        store.audit(
            who,
            "stock.component_inspect",
            "stock_unit",
            component.unit_code,
            f"{component.kind} {component.serial} +{extension}d",
        )
    return component_view(store, get_component(store, component_id), on_date=inspected_on)


def replace_component(
    store: Store,
    actor: str | None,
    component_id: int,
    new_serial: str,
    *,
    on_date: str,
    life_km: int | None = None,
    life_days: int | None = None,
) -> dict[str, object]:
    """Atomically remove a component and install its successor."""
    old = get_component(store, component_id)
    remove_component(store, actor, component_id, removed_on=on_date)
    return install_component(
        store,
        actor,
        old.unit_code,
        old.kind,
        new_serial,
        installed_on=on_date,
        life_km=life_km if life_km is not None else old.life_km,
        life_days=life_days if life_days is not None else old.life_days,
    )


def list_components(
    store: Store,
    *,
    unit_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
    on_date: str | None = None,
) -> list[dict[str, object]]:
    wanted_status = (
        values.require_choice(status, COMPONENT_STATUSES, field="status") if status else None
    )
    wanted_kind = values.require_choice(kind, COMPONENT_KINDS, field="kind") if kind else None
    rows = store.query(
        _COMPONENT_SELECT + "WHERE (? IS NULL OR u.code = ?) AND (? IS NULL OR c.status = ?) "
        "AND (? IS NULL OR c.kind = ?) ORDER BY u.code, c.kind, c.serial",
        (unit_code, unit_code, wanted_status, wanted_status, wanted_kind, wanted_kind),
        _component_from_row,
    )
    return [component_view(store, component, on_date=on_date) for component in rows]


def _report_day(on_date: str) -> date:
    return values.parse_date(on_date, field="date")


def components_due(store: Store, on_date: str) -> dict[str, object]:
    """Installed components overdue or due soon on a date, worst first."""
    day = _report_day(on_date)
    views = [
        view
        for view in list_components(store, status="installed", on_date=day.isoformat())
        if view["health"] in ("overdue", "due_soon")
    ]
    views.sort(
        key=lambda view: (
            0 if view["health"] == "overdue" else 1,
            records.as_int(view["remaining_km"]) if view["remaining_km"] is not None else 10**9,
            records.as_int(view["remaining_days"]) if view["remaining_days"] is not None else 10**9,
        )
    )
    return {
        "on": day.isoformat(),
        "entries": views,
        "due_soon": sum(1 for view in views if view["health"] == "due_soon"),
        **_health_counts(views),
    }


def component_report(store: Store, on_date: str) -> dict[str, object]:
    """Installed components by kind and health on a date."""
    day = _report_day(on_date)
    views = list_components(store, status="installed", on_date=day.isoformat())
    groups: dict[tuple[str, str], dict[str, object]] = {}
    for view in views:
        key = (str(view["kind"]), str(view["health"]))
        group = groups.setdefault(
            key, {"kind": key[0], "health": key[1], "components": 0, "worked_km": 0}
        )
        group["components"] = records.as_int(group["components"]) + 1
        group["worked_km"] = records.as_int(group["worked_km"]) + records.as_int(view["worked_km"])
    return {
        "on": day.isoformat(),
        "groups": [groups[key] for key in sorted(groups)],
        "installed": len(views),
        **_health_counts(views),
    }


def expiry_horizon(store: Store, on_date: str, *, within_days: int = 90) -> dict[str, object]:
    """Calendar-life components expiring inside a horizon window."""
    day = _report_day(on_date)
    horizon = values.require_int_range(within_days, field="within_days", minimum=1, maximum=3650)
    entries = []
    for view in list_components(store, status="installed", on_date=day.isoformat()):
        remaining = view["remaining_days"]
        if remaining is not None and records.as_int(remaining) <= horizon:
            expiry = day + timedelta(days=records.as_int(remaining))
            entries.append({**view, "expires_on": expiry.isoformat()})
    entries.sort(key=lambda entry: str(entry["expires_on"]))
    return {
        "on": day.isoformat(),
        "within_days": horizon,
        "entries": entries,
        "expiring": len(entries),
        "partial": bool(entries),
    }


def unit_component_summary(
    store: Store, unit_code: str, *, on_date: str | None = None
) -> dict[str, object]:
    """One unit's installed components with worst health and next expiry."""
    unit = stock.get_unit(store, unit_code)
    views = list_components(store, unit_code=unit.code, status="installed", on_date=on_date)
    severity = {"overdue": 0, "due_soon": 1, "ok": 2}
    worst = min((str(view["health"]) for view in views), key=lambda h: severity[h], default="ok")
    expiries = [
        records.as_int(view["remaining_days"])
        for view in views
        if view["remaining_days"] is not None
    ]
    return {
        "unit": unit.code,
        "unit_status": unit.status,
        "installed": len(views),
        "worst_health": worst,
        "next_expiry_days": min(expiries) if expiries else None,
        "total_worked_km": sum(records.as_int(view["worked_km"]) for view in views),
        "components": views,
        "partial": worst == "overdue",
    }

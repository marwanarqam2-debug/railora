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
from datetime import date

from railora import network, records, stock, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import insert_register
from railora.store import Store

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
_COMPONENT_SELECT = "SELECT c.*, u.code AS unit_code FROM unit_components c JOIN stock_units u ON u.id = c.unit_id "


get_component = records.key_getter(
    _COMPONENT_SELECT + "WHERE c.id = ?", _component_from_row, "unit component"
)


def _unit_distance_m(store: Store, unit_code: str, start: str, end: str | None) -> int:
    """Metres worked by a unit in formations over a date window."""
    service_rows = store.fetchall(
        "SELECT s.id AS service_id, s.service_date AS service_date FROM formations f "
        "JOIN stock_units u ON u.id = f.unit_id JOIN services s ON s.id = f.service_id "
        "WHERE u.code = ? AND s.status IN ('published', 'completed') "
        "AND s.service_date >= ? AND (? IS NULL OR s.service_date <= ?)",
        (unit_code, start, end, end),
    )
    # Batched: services with stops in two queries, sections in one,
    # however many formations the window holds -- no query per service
    # or per leg.
    worked_services = timetable.services_by_ids(
        store, [row["service_id"] for row in service_rows]
    )
    mileage_sections = network.sections_by_pair(store)
    total = 0
    for worked in worked_services:
        for first, second in zip(worked.stops, worked.stops[1:], strict=False):
            leg_section = mileage_sections.get(
                (first.station_code, second.station_code)
            )
            if leg_section is not None:
                total += leg_section.length_m
    return total


def component_view(
    store: Store, component: UnitComponent, *, on_date: str | None = None
) -> values.Report:
    """One component with derived mileage and remaining life."""
    day = values.date_or_today(on_date, field="date")
    worked_m = _unit_distance_m(
        store, component.unit_code, component.installed_on, component.removed_on
    )
    worked_km = worked_m // 1000
    age_days = (day - date.fromisoformat(component.installed_on)).days
    remaining_km = (
        component.life_km - worked_km if component.life_km is not None else None
    )
    remaining_days = (
        component.life_days - age_days if component.life_days is not None else None
    )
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


def health_counts(views: list[values.Report]) -> values.Report:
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
) -> values.Report:
    """Install a serialised component on a unit with a life limit."""
    chosen_kind = values.require_choice(kind, COMPONENT_KINDS, field="kind")
    serial_text = values.require_text(serial, field="serial", max_length=64)
    installed = values.parse_date(installed_on, field="installed date")
    if life_km is None and life_days is None:
        raise ValidationError(
            "a component needs a life limit in kilometres, days, or both"
        )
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
        install_unit = stock.get_unit(store, unit_code)
        if install_unit.status == "withdrawn":
            raise StateError(
                f"unit {install_unit.code} is withdrawn; no component installs",
                code="unit_withdrawn",
            )
        existing_serial = store.fetchone(
            "SELECT id FROM unit_components WHERE serial = ? AND status = 'installed'",
            (serial_text,),
        )
        if existing_serial is not None:
            raise ConflictError(
                f"component serial {serial_text} is already installed",
                code="component_serial_installed",
            )
        component_id = insert_register(
            store,
            who,
            "unit_components",
            (
                "stock.component_install",
                "stock_unit",
                install_unit.code,
                f"{chosen_kind} {serial_text}",
            ),
            unit_id=install_unit.id,
            kind=chosen_kind,
            serial=serial_text,
            status="installed",
            installed_on=installed.isoformat(),
            life_km=km_limit,
            life_days=day_limit,
            stamp=("installed_by", "installed_at"),
        )
    return component_view(store, get_component(store, component_id))


def remove_component(
    store: Store, actor: str | None, component_id: int, *, removed_on: str
) -> values.Report:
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
) -> values.Report:
    """Record a passed inspection, optionally extending calendar life."""
    inspected = values.parse_date(inspected_on, field="inspected date")
    extension = values.require_int_range(
        extend_days, field="extend_days", minimum=0, maximum=3650
    )
    with store.mutation(actor) as who:
        component = _installed_component(store, component_id)
        if inspected.isoformat() < component.installed_on:
            raise ValidationError("inspection date must not be before installation")
        if extension and component.life_days is None:
            raise ValidationError(
                "calendar extension needs a component with a day life limit"
            )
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
    return component_view(
        store, get_component(store, component_id), on_date=inspected_on
    )


def replace_component(
    store: Store,
    actor: str | None,
    component_id: int,
    new_serial: str,
    *,
    on_date: str,
    life_km: int | None = None,
    life_days: int | None = None,
) -> values.Report:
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


_list_components = records.list_factory(
    _COMPONENT_SELECT,
    _component_from_row,
    "u.code, c.kind, c.serial",
    (
        records.value_filter("unit_code", "u.code"),
        records.choice_filter("status", "c.status", COMPONENT_STATUSES, field="status"),
        records.choice_filter("kind", "c.kind", COMPONENT_KINDS, field="kind"),
    ),
)


def list_components(
    store: Store,
    *,
    unit_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
    on_date: str | None = None,
) -> list[values.Report]:
    rows = _list_components(store, unit_code=unit_code, status=status, kind=kind)
    return [component_view(store, component, on_date=on_date) for component in rows]

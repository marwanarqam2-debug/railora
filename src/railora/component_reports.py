"""Component life reporting, split from :mod:`railora.components`.

Installing, inspecting and replacing serialised parts lives with the
component record; due lists, the health report, the calendar expiry
horizon and the per-unit summary are read-only views over the same
derived remaining-life figures, so a report can never disagree with
the component it describes.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import components, records, stock, values
from railora.store import Store


def _report_day(on_date: str) -> date:
    return values.parse_date(on_date, field="date")


def components_due(store: Store, on_date: str) -> dict[str, object]:
    """Installed components overdue or due soon on a date, worst first."""
    day = _report_day(on_date)
    views = [
        view
        for view in components.list_components(store, status="installed", on_date=day.isoformat())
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
        **components.health_counts(views),
    }


def component_report(store: Store, on_date: str) -> dict[str, object]:
    """Installed components by kind and health on a date."""
    day = _report_day(on_date)
    views = components.list_components(store, status="installed", on_date=day.isoformat())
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
        **components.health_counts(views),
    }


def expiry_horizon(store: Store, on_date: str, *, within_days: int = 90) -> dict[str, object]:
    """Calendar-life components expiring inside a horizon window."""
    day = _report_day(on_date)
    horizon = values.require_int_range(within_days, field="within_days", minimum=1, maximum=3650)
    entries = []
    for view in components.list_components(store, status="installed", on_date=day.isoformat()):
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
    summary_unit = stock.get_unit(store, unit_code)
    views = components.list_components(
        store, unit_code=summary_unit.code, status="installed", on_date=on_date
    )
    severity = {"overdue": 0, "due_soon": 1, "ok": 2}
    worst = min((str(view["health"]) for view in views), key=lambda h: severity[h], default="ok")
    expiries = [
        records.as_int(view["remaining_days"])
        for view in views
        if view["remaining_days"] is not None
    ]
    return {
        "unit": summary_unit.code,
        "unit_status": summary_unit.status,
        "installed": len(views),
        "worst_health": worst,
        "next_expiry_days": min(expiries) if expiries else None,
        "total_worked_km": sum(records.as_int(view["worked_km"]) for view in views),
        "components": views,
        "partial": worst == "overdue",
    }

"""Weather planning: the week staffed, stocked and calendared.

Outlook says what is coming; planning says who and what answers it.
A treatment rota proposes runs for the coming days on sections a
running season covers, naming the first available powered unit and
qualified driver for each slot and the sections it cannot staff. A
restriction calendar lays imposed restrictions over the coming
fortnight so possessions and timetable changes see the weather
already committed. A readiness gate judges whether a seasonal plan
may be activated cleanly -- checklist settled, sand stocked where
treatment will draw it, no conflicting live activation -- and names
every blocker instead of a bare no.
"""

from __future__ import annotations

from datetime import timedelta

from railora import crew, network, stock, values
from railora import weather_activations as activations
from railora import weather_restrictions as restrictions
from railora import weather_sand as sand
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store

_POWERED = ("locomotive", "dmu", "emu")


def _qualified_driver(store: Store, section: network.Section) -> str | None:
    for member in crew.list_members(store, role="driver"):
        qualified = set(member.qualifications)
        if section.from_code in qualified and section.to_code in qualified:
            return member.code
    return None


def _available_unit(store: Store) -> str | None:
    for unit in stock.list_units(store):
        if unit.kind in _POWERED and unit.status == "available":
            return unit.code
    return None


def treatment_rota(store: Store, on_date: str, *, days: int = 3) -> dict[str, object]:
    """Proposed treatment slots for season-covered sections."""
    rota_start = values.parse_date(on_date, field="on")
    horizon = values.int_range(days, "days", 1, 14)
    covering = activations.covering_activations(store, rota_start.isoformat())
    interval = None
    for activation in covering:
        plan = seasons.get_plan(store, activation.plan_code)
        if plan.treatment_interval_days is not None:
            interval = (
                plan.treatment_interval_days
                if interval is None
                else min(interval, plan.treatment_interval_days)
            )
    slots: list[dict[str, object]] = []
    unstaffed: list[dict[str, object]] = []
    unit_code = _available_unit(store)
    for section in network.list_sections(store):
        label = f"{section.from_code}-{section.to_code}"
        driver_code = _qualified_driver(store, section)
        for offset in range(horizon):
            slot_day = (rota_start + timedelta(days=offset)).isoformat()
            already = [
                run
                for run in treatment.list_runs(
                    store,
                    section_from=section.from_code,
                    section_to=section.to_code,
                )
                if run.run_on == slot_day and run.status in ("planned", "authorised")
            ]
            if already:
                slots.append(
                    {
                        "on_date": slot_day,
                        "section": label,
                        "state": "already_planned",
                        "run": already[0].reference,
                    }
                )
                continue
            if unit_code is None or driver_code is None:
                unstaffed.append(
                    {
                        "on_date": slot_day,
                        "section": label,
                        "blocked": "no available powered unit"
                        if unit_code is None
                        else "no driver qualified for both ends",
                    }
                )
                continue
            slots.append(
                {
                    "on_date": slot_day,
                    "section": label,
                    "state": "proposed",
                    "window": "04:00-06:00",
                    "unit": unit_code,
                    "driver": driver_code,
                }
            )
    return {
        "from": rota_start.isoformat(),
        "days": horizon,
        "season_interval_days": interval,
        "slots": slots,
        "proposed": sum(1 for slot in slots if slot["state"] == "proposed"),
        "already_planned": sum(1 for slot in slots if slot["state"] == "already_planned"),
        "unstaffed": unstaffed,
        "partial": bool(unstaffed),
    }


def restriction_calendar(store: Store, on_date: str, *, days: int = 14) -> dict[str, object]:
    """Imposed restrictions laid over the coming fortnight."""
    calendar_start = values.parse_date(on_date, field="on")
    horizon = values.int_range(days, "days", 1, 31)
    calendar_end = calendar_start + timedelta(days=horizon - 1)
    entries: list[dict[str, object]] = []
    for row in restrictions.list_restrictions(store, status="active"):
        if row.expires_on < calendar_start.isoformat():
            continue
        if row.imposed_on > calendar_end.isoformat():
            continue
        entries.append(
            {
                "reference": row.reference,
                "kind": row.kind,
                "phenomenon": row.phenomenon,
                "section": row.section,
                "limit_kmh": row.limit_kmh,
                "imposed_on": row.imposed_on,
                "expires_on": row.expires_on,
                "window": values.clock_window(row.imposed_min, row.expires_min),
            }
        )
    entries.sort(key=lambda entry: (str(entry["imposed_on"]), str(entry["reference"])))
    closures = [entry for entry in entries if entry["kind"] == "closure"]
    return {
        "from": calendar_start.isoformat(),
        "to": calendar_end.isoformat(),
        "entries": entries,
        "closures": len(closures),
        "sections_affected": sorted({str(entry["section"]) for entry in entries}),
        "partial": bool(closures),
    }


def readiness_gate(store: Store, plan_code: str, on_date: str) -> dict[str, object]:
    """Whether a seasonal plan may activate cleanly, blockers named."""
    gate_day = values.parse_date(on_date, field="on").isoformat()
    plan = seasons.get_plan(store, plan_code)
    blockers: list[str] = []
    if plan.status != "active":
        blockers.append(f"plan is {plan.status}, not approved")
    if not plan.valid_from <= gate_day <= plan.valid_to:
        blockers.append(f"{gate_day} is outside validity {plan.valid_from}..{plan.valid_to}")
    items = seasons.list_checklist(store, plan_code=plan.code)
    open_items = [item for item in items if item.status == "open"]
    overdue = [item for item in open_items if item.due_on < gate_day]
    if overdue:
        blockers.append(f"{len(overdue)} checklist item(s) overdue")
    live = [
        row
        for row in activations.list_activations(store, status="active")
        if row.plan_kind == plan.kind
    ]
    if live:
        blockers.append(f"{plan.kind} activation {live[0].reference} already live")
    stock = sand.stock_report(store, gate_day)
    below = stock["stores_below_reorder"]
    below_names = [str(name) for name in below] if isinstance(below, list) else []
    if plan.treatment_interval_days is not None and below_names:
        blockers.append(f"sand below reorder at {', '.join(below_names)}")
    settled = len(items) - len(open_items)
    return {
        "plan": plan.code,
        "kind": plan.kind,
        "on_date": gate_day,
        "ready": not blockers,
        "blockers": blockers,
        "checklist_total": len(items),
        "checklist_settled": settled,
        "checklist_overdue": len(overdue),
        "readiness_percent": values.ratio_percent(settled, len(items)),
        "sand_stores_below_reorder": below,
        "partial": bool(blockers),
    }


def planning_digest(store: Store, on_date: str) -> dict[str, object]:
    """Rota, calendar and gates for every covering plan, one answer."""
    digest_day = values.parse_date(on_date, field="on").isoformat()
    rota = treatment_rota(store, digest_day)
    calendar = restriction_calendar(store, digest_day)
    gates = [
        readiness_gate(store, plan.code, digest_day)
        for plan in seasons.list_plans(store, status="active")
        if plan.valid_from <= digest_day <= plan.valid_to
    ]
    return {
        "on_date": digest_day,
        "treatment_proposed": rota["proposed"],
        "treatment_unstaffed": len(rota["unstaffed"]),  # type: ignore[arg-type]
        "restrictions_calendared": len(calendar["entries"]),  # type: ignore[arg-type]
        "closures_calendared": calendar["closures"],
        "readiness_gates": gates,
        "plans_ready": sum(1 for gate in gates if gate["ready"]),
        "partial": bool(rota["partial"] or calendar["partial"] or any(g["partial"] for g in gates)),
    }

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

from datetime import date, timedelta

from railora import crew, network, stock, values
from railora import weather_activations as activations
from railora import weather_restrictions as restrictions
from railora import weather_sand as sand
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.store import Store

_POWERED = ("locomotive", "dmu", "emu")


def _qualified_driver(store: Store, section: network.Section) -> str | None:
    for planning_member in crew.list_members(store, role="driver"):
        qualified = set(planning_member.qualifications)
        if section.from_code in qualified and section.to_code in qualified:
            return planning_member.code
    return None


def _available_unit(store: Store) -> str | None:
    for planning_unit in stock.list_units(store):
        if planning_unit.kind in _POWERED and planning_unit.status == "available":
            return planning_unit.code
    return None


def treatment_rota(store: Store, on_date: str, *, days: int = 3) -> values.Report:
    """Proposed treatment slots for season-covered sections."""
    rota_start = values.parse_date(on_date, field="on")
    horizon = values.int_range(days, "days", 1, 14)
    covering = activations.covering_activations(store, rota_start.isoformat())
    interval = None
    for activation in covering:
        planning_plan = seasons.get_plan(store, activation.plan_code)
        if planning_plan.treatment_interval_days is not None:
            interval = (
                planning_plan.treatment_interval_days
                if interval is None
                else min(interval, planning_plan.treatment_interval_days)
            )
    planning_slots: list[values.Report] = []
    unstaffed: list[values.Report] = []
    unit_code = _available_unit(store)
    for planning_section in network.list_sections(store):
        label = planning_section.label
        driver_code = _qualified_driver(store, planning_section)
        for offset in range(horizon):
            slot_day = (rota_start + timedelta(days=offset)).isoformat()
            already = [
                planning_run
                for planning_run in treatment.list_runs(
                    store,
                    section_from=planning_section.from_code,
                    section_to=planning_section.to_code,
                )
                if planning_run.run_on == slot_day
                and planning_run.status in ("planned", "authorised")
            ]
            if already:
                planning_slots.append(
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
            planning_slots.append(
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
        "slots": planning_slots,
        "proposed": sum(1 for slot in planning_slots if slot["state"] == "proposed"),
        "already_planned": sum(
            1 for slot in planning_slots if slot["state"] == "already_planned"
        ),
        "unstaffed": unstaffed,
        "partial": bool(unstaffed),
    }


def restriction_calendar(
    store: Store, on_date: str, *, days: int = 14
) -> values.Report:
    """Imposed restrictions laid over the coming fortnight."""
    calendar_start = values.parse_date(on_date, field="on")
    horizon = values.int_range(days, "days", 1, 31)
    calendar_end = calendar_start + timedelta(days=horizon - 1)
    planning_entries: list[values.Report] = []
    for planning_row in restrictions.list_restrictions(store, status="active"):
        if planning_row.expires_on < calendar_start.isoformat():
            continue
        if planning_row.imposed_on > calendar_end.isoformat():
            continue
        planning_entries.append(
            {
                "reference": planning_row.reference,
                "kind": planning_row.kind,
                "phenomenon": planning_row.phenomenon,
                "section": planning_row.section,
                "limit_kmh": planning_row.limit_kmh,
                "imposed_on": planning_row.imposed_on,
                "expires_on": planning_row.expires_on,
                "window": values.clock_window(
                    planning_row.imposed_min, planning_row.expires_min
                ),
            }
        )
    planning_entries.sort(
        key=lambda entry: (str(entry["imposed_on"]), str(entry["reference"]))
    )
    closures = [
        planning_entry
        for planning_entry in planning_entries
        if planning_entry["kind"] == "closure"
    ]
    return {
        "from": calendar_start.isoformat(),
        "to": calendar_end.isoformat(),
        "entries": planning_entries,
        "closures": len(closures),
        "sections_affected": sorted(
            {str(planning_entry["section"]) for planning_entry in planning_entries}
        ),
        "partial": bool(closures),
    }


def readiness_gate(store: Store, plan_code: str, on_date: str) -> values.Report:
    """Whether a seasonal plan may activate cleanly, blockers named."""
    gate_day = values.judged_day(on_date)
    planning_plan = seasons.get_plan(store, plan_code)
    blockers: list[str] = []
    if planning_plan.status != "active":
        blockers.append(f"plan is {planning_plan.status}, not approved")
    if not planning_plan.valid_from <= gate_day <= planning_plan.valid_to:
        blockers.append(
            f"{gate_day} is outside validity {planning_plan.valid_from}..{planning_plan.valid_to}"
        )
    planning_counts = seasons.checklist_counts(
        store, planning_plan.code, on_date=gate_day
    )
    if planning_counts["checklist_overdue"]:
        blockers.append(
            f"{planning_counts['checklist_overdue']} checklist item(s) overdue"
        )
    planning_live = [
        planning_row
        for planning_row in activations.list_activations(store, status="active")
        if planning_row.plan_kind == planning_plan.kind
    ]
    if planning_live:
        blockers.append(
            f"{planning_plan.kind} activation {planning_live[0].reference} already live"
        )
    stock = sand.stock_report(store, gate_day)
    below = stock["stores_below_reorder"]
    below_names = [str(name) for name in below] if isinstance(below, list) else []
    if planning_plan.treatment_interval_days is not None and below_names:
        blockers.append(f"sand below reorder at {', '.join(below_names)}")
    return {
        "plan": planning_plan.code,
        "kind": planning_plan.kind,
        "on_date": gate_day,
        "ready": not blockers,
        "blockers": blockers,
        "checklist_total": planning_counts["checklist_total"],
        "checklist_settled": planning_counts["checklist_settled"],
        "checklist_overdue": planning_counts["checklist_overdue"],
        "readiness_percent": planning_counts["readiness_percent"],
        "sand_stores_below_reorder": below,
        "partial": bool(blockers),
    }


def planning_digest(store: Store, on_date: str) -> values.Report:
    """Rota, calendar and gates for every covering plan, one answer."""
    digest_day = values.judged_day(on_date)
    planning_rota = treatment_rota(store, digest_day)
    planning_calendar = restriction_calendar(store, digest_day)
    planning_gates = [
        readiness_gate(store, planning_plan.code, digest_day)
        for planning_plan in seasons.list_plans(store, status="active")
        if planning_plan.valid_from <= digest_day <= planning_plan.valid_to
    ]
    return {
        "on_date": digest_day,
        "treatment_proposed": planning_rota["proposed"],
        "treatment_unstaffed": len(planning_rota["unstaffed"]),  # type: ignore[arg-type]
        "restrictions_calendared": len(planning_calendar["entries"]),  # type: ignore[arg-type]
        "closures_calendared": planning_calendar["closures"],
        "readiness_gates": planning_gates,
        "plans_ready": sum(
            1 for planning_gate in planning_gates if planning_gate["ready"]
        ),
        "partial": bool(
            planning_rota["partial"]
            or planning_calendar["partial"]
            or any(g["partial"] for g in planning_gates)
        ),
    }


_CHECKLIST_TEMPLATES: dict[str, tuple[tuple[str, int], ...]] = {
    "leaf_fall": (
        ("Stock sand at every depot", 45),
        ("Order railhead treatment gel", 40),
        ("Brief drivers on low-adhesion technique", 30),
        ("Walk the worst leaf-fall sections", 21),
        ("Prove sanding units and treatment trains", 14),
        ("Publish the leaf-fall variant timetable", 7),
    ),
    "winter": (
        ("Prove snow-clearing equipment", 45),
        ("Stock de-icing salt at points ends", 40),
        ("Test point heaters on every route", 30),
        ("Brief control on snow restriction bands", 21),
        ("Check driver route knowledge for diversions", 14),
        ("Publish the winter variant timetable", 7),
    ),
    "heat": (
        ("Inspect rail assets scored inspect-first", 45),
        ("Check expansion gaps on long welded rail", 40),
        ("Prove lineside temperature sensors", 30),
        ("Brief control on heat restriction bands", 21),
        ("Stock water and shade at exposed stations", 14),
        ("Publish the heat variant timetable", 7),
    ),
    "flood": (
        ("Clear culverts under flood-prone sections", 45),
        ("Prove flood gauges and alarms", 40),
        ("Walk washout-prone embankments", 30),
        ("Brief control on closure authority", 21),
        ("Stage inspection possessions for closures", 14),
        ("Publish flood diversion routes", 7),
    ),
}


def checklist_template(plan_kind: str) -> list[values.Report]:
    """The standard readiness tasks for a season kind, due offsets stated."""
    kind = values.require_choice(plan_kind, seasons.PLAN_KINDS, field="plan kind")
    return [
        {"title": title, "due_days_before_season": offset}
        for title, offset in _CHECKLIST_TEMPLATES[kind]
    ]


def apply_checklist_template(
    store: Store, actor: str | None, plan_code: str, *, owner: str
) -> values.Report:
    """Seed a plan's checklist from its kind's standard template.

    Tasks already open on the plan are skipped by title, so applying
    the template twice -- or after hand-written items -- never
    duplicates work. Due dates count back from the season start.
    """
    seasons_plan = seasons.get_plan(store, plan_code)
    season_start = date.fromisoformat(seasons_plan.valid_from)
    existing = {
        seasons_item.title
        for seasons_item in seasons.list_checklist(
            store, plan_code=seasons_plan.code, status="open"
        )
    }
    created: list[values.Report] = []
    skipped: list[str] = []
    for title, offset in _CHECKLIST_TEMPLATES[seasons_plan.kind]:
        if title in existing:
            skipped.append(title)
            continue
        seasons_item = seasons.add_checklist_item(
            store,
            actor,
            seasons_plan.code,
            title=title,
            owner=owner,
            due_on=(season_start - timedelta(days=offset)).isoformat(),
        )
        created.append(seasons_item.to_dict())
    return {
        "plan": seasons_plan.code,
        "kind": seasons_plan.kind,
        "created": created,
        "created_total": len(created),
        "skipped": skipped,
        "partial": bool(skipped),
    }

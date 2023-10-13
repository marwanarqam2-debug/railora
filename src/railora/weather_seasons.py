"""Seasonal plans: leaf-fall, winter, heat and flood, prepared in advance.

A seasonal plan is the railway's standing answer to a season: the
measured thresholds that trigger it (adhesion risk for leaf-fall,
temperature for heat and winter, precipitation for flood), the
timetable response while it runs (a speed cap, extra minutes per
leg, a treatment interval), and the readiness checklist that must
be worked before the season arrives. A plan is drafted, approved
by a second person, then activated -- by a qualifying reading that
meets every stated threshold, or by hand with a second person's
authorisation and a stated reason -- and ended when the weather
passes. One live activation per kind keeps two leaf-fall timetables
from running at once.

Activations themselves -- switching a plan on and pricing its
allowance into a day's services -- live in
:mod:`railora.weather_activations`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import records, values, weather
from railora.errors import ConflictError, StateError, ValidationError, require_second_person
from railora.store import Store, utc_now_iso

PLAN_KINDS = ("leaf_fall", "winter", "heat", "flood")
PLAN_STATUSES = ("draft", "active", "retired")
CHECKLIST_STATUSES = ("open", "done", "waived")
# kind -> (trigger phenomena allowed, threshold field the kind must state)
_KIND_RULES: dict[str, tuple[tuple[str, ...], str]] = {
    "leaf_fall": (("leaf_fall",), "adhesion_risk_at_least"),
    "winter": (("snow", "ice"), "temp_at_most_tenths"),
    "heat": (("heat",), "temp_at_least_tenths"),
    "flood": (("flood", "rain"), "precip_at_least_tenths_mm"),
}


@dataclass(frozen=True)
class SeasonalPlan(records.Record):
    code: str
    kind: str
    name: str
    valid_from: str
    valid_to: str
    status: str
    trigger_phenomenon: str
    trigger_severity: str
    adhesion_risk_at_least: int | None
    temp_at_least_tenths: int | None
    temp_at_most_tenths: int | None
    gust_at_least_kmh: int | None
    precip_at_least_tenths_mm: int | None
    speed_cap_kmh: int | None
    extra_minutes_per_leg: int
    treatment_interval_days: int | None
    created_by: str
    approved_by: str | None
    checklist_open: int = 0
    checklist_done: int = 0
    live_activations: int = 0

    def covers(self, day: date) -> bool:
        return self.valid_from <= day.isoformat() <= self.valid_to

    def presentation_extra(self) -> values.Report:
        total = self.checklist_open + self.checklist_done
        return {
            "checklist_total": total,
            "readiness_percent": values.ratio_percent(self.checklist_done, total),
        }


_PLAN_SELECT = (
    "SELECT p.*, "
    "(SELECT COUNT(*) FROM seasonal_checklist_items i "
    "WHERE i.plan_code = p.code AND i.status = 'open') AS checklist_open, "
    "(SELECT COUNT(*) FROM seasonal_checklist_items i "
    "WHERE i.plan_code = p.code AND i.status IN ('done', 'waived')) AS checklist_done, "
    "(SELECT COUNT(*) FROM seasonal_activations a "
    "WHERE a.plan_code = p.code AND a.status = 'active') AS live_activations "
    "FROM seasonal_plans p "
)
_plan_from_row = records.row_factory(SeasonalPlan)
get_plan = records.key_getter(
    _PLAN_SELECT + "WHERE p.code = ?",
    _plan_from_row,
    "seasonal plan",
    prepare=lambda code: values.require_code(str(code), field="plan code"),
)


def create_plan(
    store: Store,
    actor: str | None,
    plan_code: str,
    *,
    kind: str,
    name: str,
    valid_from: str,
    valid_to: str,
    trigger_phenomenon: str,
    trigger_severity: str = "major",
    adhesion_risk_at_least: int | None = None,
    temp_at_least_tenths: int | None = None,
    temp_at_most_tenths: int | None = None,
    gust_at_least_kmh: int | None = None,
    precip_at_least_tenths_mm: int | None = None,
    speed_cap_kmh: int | None = None,
    extra_minutes_per_leg: int = 0,
    treatment_interval_days: int | None = None,
) -> SeasonalPlan:
    """Draft one seasonal plan, thresholds and response judged coherent."""
    plan_code = values.require_code(plan_code, field="plan code")
    plan_kind = values.require_choice(kind, PLAN_KINDS, field="plan kind")
    title = values.require_text(name, field="plan name", max_length=200)
    starts = values.parse_date(valid_from, field="valid_from")
    ends = values.parse_date(valid_to, field="valid_to")
    if ends < starts or (ends - starts).days > 200:
        raise ValidationError("a season runs forward at most 200 days", code="season_validity")
    phenomenon = values.require_choice(
        trigger_phenomenon, weather.PHENOMENA, field="trigger phenomenon"
    )
    severity = values.require_choice(
        trigger_severity, weather.WEATHER_SEVERITIES, field="trigger severity"
    )
    allowed, required_field = _KIND_RULES[plan_kind]
    if phenomenon not in allowed:
        raise ValidationError(
            f"a {plan_kind} plan triggers on {'/'.join(allowed)}, not {phenomenon}",
            code="season_trigger",
        )
    thresholds: dict[str, int | None] = {
        "adhesion_risk_at_least": adhesion_risk_at_least,
        "temp_at_least_tenths": temp_at_least_tenths,
        "temp_at_most_tenths": temp_at_most_tenths,
        "gust_at_least_kmh": gust_at_least_kmh,
        "precip_at_least_tenths_mm": precip_at_least_tenths_mm,
    }
    bounds = {
        "adhesion_risk_at_least": (0, 100),
        "temp_at_least_tenths": (-600, 600),
        "temp_at_most_tenths": (-600, 600),
        "gust_at_least_kmh": (0, 350),
        "precip_at_least_tenths_mm": (0, 20000),
    }
    for field_name, stated in thresholds.items():
        if stated is not None:
            thresholds[field_name] = values.int_range(stated, field_name, *bounds[field_name])
    if thresholds[required_field] is None:
        raise ValidationError(
            f"a {plan_kind} plan states its {required_field} threshold", code="season_threshold"
        )
    if plan_kind == "heat" and (temp_at_least_tenths or 0) < 300:
        raise ValidationError("a heat plan triggers at 30.0C or above", code="season_threshold")
    cap = (
        values.int_range(speed_cap_kmh, "speed_cap_kmh", 5, 350)
        if speed_cap_kmh is not None
        else None
    )
    extra = values.int_range(extra_minutes_per_leg, "extra_minutes_per_leg", 0, 120)
    interval = (
        values.int_range(treatment_interval_days, "treatment_interval_days", 1, 90)
        if treatment_interval_days is not None
        else None
    )
    if cap is None and extra == 0 and interval is None:
        raise ValidationError(
            "a plan states a response: a speed cap, extra minutes, or a treatment interval",
            code="season_response",
        )
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM seasonal_plans WHERE code = ?", (plan_code,)):
            raise ConflictError(f"seasonal plan {plan_code} already exists", code="season_exists")
        store.execute(
            "INSERT INTO seasonal_plans(code, kind, name, valid_from, valid_to, status, "
            "trigger_phenomenon, trigger_severity, adhesion_risk_at_least, "
            "temp_at_least_tenths, temp_at_most_tenths, gust_at_least_kmh, "
            "precip_at_least_tenths_mm, speed_cap_kmh, extra_minutes_per_leg, "
            "treatment_interval_days, created_by, created_at) VALUES "
            "(?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plan_code,
                plan_kind,
                title,
                starts.isoformat(),
                ends.isoformat(),
                phenomenon,
                severity,
                thresholds["adhesion_risk_at_least"],
                thresholds["temp_at_least_tenths"],
                thresholds["temp_at_most_tenths"],
                thresholds["gust_at_least_kmh"],
                thresholds["precip_at_least_tenths_mm"],
                cap,
                extra,
                interval,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "weather.season_draft", "seasonal_plan", plan_code, plan_kind)
    return get_plan(store, plan_code)


def transition_plan(store: Store, actor: str | None, code: str, target: str) -> SeasonalPlan:
    """Approve a draft (a second person) or retire a plan with nothing live."""
    wanted = values.require_choice(target, ("active", "retired"), field="status")
    with store.mutation(actor) as who:
        seasons_plan = get_plan(store, code)
        if wanted == "active":
            if seasons_plan.status != "draft":
                raise StateError(
                    f"plan {seasons_plan.code} is {seasons_plan.status}, not draft to approve",
                    code="season_state",
                )
            require_second_person(who, seasons_plan.created_by, "approval needs a second person")
            store.execute(
                "UPDATE seasonal_plans SET status = 'active', approved_by = ? WHERE code = ?",
                (who, seasons_plan.code),
            )
        else:
            if seasons_plan.status == "retired":
                raise StateError(
                    f"plan {seasons_plan.code} is already retired", code="season_state"
                )
            if seasons_plan.live_activations:
                raise ConflictError(
                    f"plan {seasons_plan.code} has a live activation; end it first",
                    code="season_live",
                )
            store.execute(
                "UPDATE seasonal_plans SET status = 'retired' WHERE code = ?", (seasons_plan.code,)
            )
        store.audit(
            who, f"weather.season_{wanted}", "seasonal_plan", seasons_plan.code, seasons_plan.kind
        )
    return get_plan(store, code)


def list_plans(
    store: Store,
    *,
    kind: values.MaybeStr = None,
    status: values.MaybeStr = None,
    on_date: values.MaybeStr = None,
) -> list[SeasonalPlan]:
    """Seasonal plans by validity, optionally only those covering a day."""
    plan_filters = (
        values.choice_or_none(kind, PLAN_KINDS, field="plan kind"),
        values.choice_or_none(status, PLAN_STATUSES, field="status"),
    )
    seasons_rows = records.filtered_list(
        store,
        _PLAN_SELECT,
        ("p.kind", "p.status"),
        plan_filters,
        "p.valid_from, p.code",
        _plan_from_row,
    )
    if on_date is not None:
        day = values.parse_date(on_date, field="on")
        seasons_rows = [seasons_row for seasons_row in seasons_rows if seasons_row.covers(day)]
    return seasons_rows


@dataclass(frozen=True)
class ChecklistItem(records.Record):
    id: int
    reference: str
    plan_code: str
    title: str
    owner: str
    due_on: str
    status: str
    completed_by: str | None
    completed_on: str | None
    note: str
    created_by: str

    presentation_drop = ("id",)

    def dated_dict(self, on_day: date) -> values.Report:
        seasons_entry = self.to_dict()
        seasons_entry["overdue"] = self.status == "open" and self.due_on < on_day.isoformat()
        seasons_entry["days_overdue"] = (
            max(0, (on_day - date.fromisoformat(self.due_on)).days)
            if seasons_entry["overdue"]
            else 0
        )
        return seasons_entry


_item_from_row = records.row_factory(ChecklistItem)
get_item = records.reference_getter(
    "SELECT * FROM seasonal_checklist_items WHERE reference = ?", _item_from_row, "checklist item"
)


def add_checklist_item(
    store: Store, actor: str | None, plan_code: str, *, title: str, owner: str, due_on: str
) -> ChecklistItem:
    """One readiness task for a plan, due in the run-up or the season."""
    heading = values.require_text(title, field="title", max_length=200)
    responsible = values.require_text(owner, field="owner", max_length=80)
    due = values.parse_date(due_on, field="due_on")
    with store.mutation(actor) as who:
        seasons_plan = get_plan(store, plan_code)
        if seasons_plan.status == "retired":
            raise StateError(f"plan {seasons_plan.code} is retired", code="season_state")
        season_start = date.fromisoformat(seasons_plan.valid_from)
        if due.isoformat() > seasons_plan.valid_to or (season_start - due).days > 90:
            raise ValidationError(
                "checklist work falls due within 90 days before the season or during it",
                code="season_checklist_due",
            )
        duplicate = store.fetchone(
            "SELECT reference FROM seasonal_checklist_items "
            "WHERE plan_code = ? AND title = ? AND status = 'open'",
            (seasons_plan.code, heading),
        )
        if duplicate is not None:
            raise ConflictError(
                f"open checklist item {duplicate['reference']} already covers that task",
                code="season_checklist_duplicate",
            )
        reference = records.new_reference(store, "seasonal_checklist_items", "SC")
        store.execute(
            "INSERT INTO seasonal_checklist_items(reference, plan_code, title, owner, "
            "due_on, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                reference,
                seasons_plan.code,
                heading,
                responsible,
                due.isoformat(),
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "weather.checklist_add", "seasonal_plan", seasons_plan.code, heading)
    return get_item(store, reference)


def settle_checklist_item(
    store: Store, actor: str | None, reference: str, target: str, *, on_date: str, note: str = ""
) -> ChecklistItem:
    """Mark readiness work done, or waive it over its owner's head.

    Waiving is the honest alternative to pretending: someone other
    than the owner accepts the gap, with a stated reason, and the
    item counts toward readiness as waived, never as done.
    """
    wanted = values.require_choice(target, ("done", "waived"), field="status")
    settled = values.parse_date(on_date, field="on_date").isoformat()
    settle_remark = values.note_text(note)
    if wanted == "waived" and not settle_remark:
        raise ValidationError("waiving readiness work states why", code="season_checklist_waive")
    with store.mutation(actor) as who:
        seasons_item = get_item(store, reference)
        if seasons_item.status != "open":
            raise StateError(
                f"checklist item {seasons_item.reference} is {seasons_item.status}",
                code="season_checklist_state",
            )
        if wanted == "waived":
            require_second_person(
                who, seasons_item.owner, "waiving needs someone other than the owner"
            )
        store.execute(
            "UPDATE seasonal_checklist_items SET status = ?, completed_by = ?, "
            "completed_on = ?, note = ? WHERE id = ?",
            (wanted, who, settled, settle_remark, seasons_item.id),
        )
        store.audit(
            who,
            f"weather.checklist_{wanted}",
            "seasonal_plan",
            seasons_item.plan_code,
            seasons_item.title,
        )
    return get_item(store, reference)


def list_checklist(
    store: Store, *, plan_code: values.MaybeStr = None, status: values.MaybeStr = None
) -> list[ChecklistItem]:
    """Checklist items by due date, optionally for one plan or state."""
    seasons_plan = get_plan(store, plan_code).code if plan_code else None
    item_filters = (seasons_plan, values.choice_or_none(status, CHECKLIST_STATUSES, field="status"))
    return records.filtered_list(
        store,
        "SELECT * FROM seasonal_checklist_items ",
        ("plan_code", "status"),
        item_filters,
        "due_on, reference",
        _item_from_row,
    )


def checklist_counts(
    store: Store, plan_code: str, *, on_date: values.MaybeStr = None
) -> values.Report:
    """One plan's checklist judged in counts, readiness included."""
    seasons_items = list_checklist(store, plan_code=plan_code)
    open_items = [seasons_item for seasons_item in seasons_items if seasons_item.status == "open"]
    done = [seasons_item for seasons_item in seasons_items if seasons_item.status == "done"]
    waived = [seasons_item for seasons_item in seasons_items if seasons_item.status == "waived"]
    seasons_overdue = [
        seasons_item
        for seasons_item in open_items
        if on_date is not None and seasons_item.due_on < on_date
    ]
    settled = len(done) + len(waived)
    return {
        "checklist_total": len(seasons_items),
        "checklist_done": len(done),
        "checklist_waived": len(waived),
        "checklist_open": len(open_items),
        "checklist_settled": settled,
        "checklist_overdue": len(seasons_overdue),
        "overdue_items": [seasons_item.reference for seasons_item in seasons_overdue],
        "readiness_percent": values.ratio_percent(settled, len(seasons_items)),
        "ready": bool(seasons_items) and not open_items,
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
    kind = values.require_choice(plan_kind, PLAN_KINDS, field="plan kind")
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
    seasons_plan = get_plan(store, plan_code)
    season_start = date.fromisoformat(seasons_plan.valid_from)
    existing = {
        seasons_item.title
        for seasons_item in list_checklist(store, plan_code=seasons_plan.code, status="open")
    }
    created: list[values.Report] = []
    skipped: list[str] = []
    for title, offset in _CHECKLIST_TEMPLATES[seasons_plan.kind]:
        if title in existing:
            skipped.append(title)
            continue
        seasons_item = add_checklist_item(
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


def clone_plan(
    store: Store,
    actor: str | None,
    plan_code: str,
    new_code: str,
    *,
    valid_from: str,
    valid_to: str,
    copy_checklist: bool = True,
) -> values.Report:
    """Clone a seasonal plan into a new season, checklist included.

    Last year's leaf-fall plan is this year's starting point: kind,
    trigger, thresholds and response carry over, validity is stated
    fresh, and open checklist titles are copied with due dates
    shifted by the same offset from the season start. The clone
    lands as a draft for a second person to approve.
    """
    source = get_plan(store, plan_code)
    clone = create_plan(
        store,
        actor,
        new_code,
        kind=source.kind,
        name=source.name,
        valid_from=valid_from,
        valid_to=valid_to,
        trigger_phenomenon=source.trigger_phenomenon,
        trigger_severity=source.trigger_severity,
        adhesion_risk_at_least=source.adhesion_risk_at_least,
        temp_at_least_tenths=source.temp_at_least_tenths,
        temp_at_most_tenths=source.temp_at_most_tenths,
        gust_at_least_kmh=source.gust_at_least_kmh,
        precip_at_least_tenths_mm=source.precip_at_least_tenths_mm,
        speed_cap_kmh=source.speed_cap_kmh,
        extra_minutes_per_leg=source.extra_minutes_per_leg,
        treatment_interval_days=source.treatment_interval_days,
    )
    copied: list[values.Report] = []
    if copy_checklist:
        source_start = date.fromisoformat(source.valid_from)
        clone_start = date.fromisoformat(clone.valid_from)
        for seasons_item in list_checklist(store, plan_code=source.code):
            offset = (date.fromisoformat(seasons_item.due_on) - source_start).days
            shifted = clone_start + timedelta(days=offset)
            if (clone_start - shifted).days > 90 or shifted.isoformat() > clone.valid_to:
                continue
            copied.append(
                add_checklist_item(
                    store,
                    actor,
                    clone.code,
                    title=seasons_item.title,
                    owner=seasons_item.owner,
                    due_on=shifted.isoformat(),
                ).to_dict()
            )
    return {
        "source": source.code,
        "clone": clone.to_dict(),
        "checklist_copied": copied,
        "checklist_copied_total": len(copied),
        "partial": False,
    }

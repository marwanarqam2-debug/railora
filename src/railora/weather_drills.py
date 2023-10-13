"""Weather drills: rehearsing the playbooks before the weather does.

A seasonal plan nobody has rehearsed is a hypothesis. Drills
schedule tabletop and live exercises against each playbook
scenario, record who led and how many took part, and close with
findings stated in words. Readiness reporting can then distinguish
a plan that is merely approved from one the railway has actually
practised, and a scenario never drilled in the last year is named
before the season names it for real.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from railora import records, values
from railora.errors import StateError, ValidationError
from railora.store import Store, utc_now_iso

SCENARIOS = ("leaf_fall", "winter", "heat", "flood", "fog", "wind")
DRILL_KINDS = ("tabletop", "live")
DRILL_STATUSES = ("scheduled", "completed", "cancelled")


@dataclass(frozen=True)
class WeatherDrill(records.Record):
    id: int
    reference: str
    title: str
    scenario: str
    kind: str
    scheduled_on: str
    status: str
    lead: str
    participants: int
    findings: str
    completed_on: str | None
    completed_by: str | None
    created_by: str

    presentation_drop = ("id",)


_drill_from_row = records.row_factory(WeatherDrill)
get_drill = records.reference_getter(
    "SELECT * FROM weather_drills WHERE reference = ?",
    _drill_from_row,
    "weather drill",
    "drill_missing",
)


def schedule_drill(
    store: Store,
    actor: str,
    *,
    title: str,
    scenario: str,
    kind: str,
    scheduled_on: str,
    lead: str,
) -> WeatherDrill:
    """Schedule a drill against one playbook scenario."""
    with store.mutation(actor) as who:
        drill_scenario = values.require_choice(scenario, SCENARIOS, field="scenario")
        drill_kind = values.require_choice(kind, DRILL_KINDS, field="kind")
        if not title.strip() or not lead.strip():
            raise ValidationError("a drill needs a title and a named lead", code="drill_text")
        day = values.parse_date(scheduled_on, field="scheduled_on").isoformat()
        reference = records.new_reference(store, "weather_drills", "WD")
        store.execute(
            "INSERT INTO weather_drills(reference, title, scenario, kind, "
            "scheduled_on, status, lead, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, ?, ?)",
            (
                reference,
                title.strip(),
                drill_scenario,
                drill_kind,
                day,
                lead.strip(),
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "weather.drill_schedule", "weather_drill", reference, drill_scenario)
        return get_drill(store, reference)


def complete_drill(
    store: Store,
    actor: str,
    reference: str,
    *,
    on_date: str,
    participants: int,
    findings: str,
) -> WeatherDrill:
    """Complete a scheduled drill, findings stated."""
    with store.mutation(actor) as who:
        drill = get_drill(store, reference)
        if drill.status != "scheduled":
            raise StateError(
                f"drill {drill.reference} is {drill.status} and cannot be completed",
                code="drill_state",
            )
        if participants < 1:
            raise ValidationError(
                "a drill nobody attended rehearsed nothing", code="drill_participants"
            )
        if not findings.strip():
            raise ValidationError("a completed drill states its findings", code="drill_findings")
        day = values.parse_date(on_date, field="on")
        if day.isoformat() < drill.scheduled_on:
            raise ValidationError(
                "a drill cannot complete before it is scheduled", code="drill_date"
            )
        store.execute(
            "UPDATE weather_drills SET status = 'completed', participants = ?, "
            "findings = ?, completed_on = ?, completed_by = ? WHERE reference = ?",
            (participants, findings.strip(), day.isoformat(), who, drill.reference),
        )
        store.audit(who, "weather.drill_complete", "weather_drill", drill.reference, "")
        return get_drill(store, drill.reference)


def cancel_drill(store: Store, actor: str, reference: str) -> WeatherDrill:
    """Cancel a scheduled drill."""
    with store.mutation(actor) as who:
        drill = get_drill(store, reference)
        if drill.status != "scheduled":
            raise StateError(
                f"drill {drill.reference} is {drill.status} and cannot be cancelled",
                code="drill_state",
            )
        store.execute(
            "UPDATE weather_drills SET status = 'cancelled' WHERE reference = ?",
            (drill.reference,),
        )
        store.audit(who, "weather.drill_cancel", "weather_drill", drill.reference, "")
        return get_drill(store, drill.reference)


def list_drills(
    store: Store,
    *,
    status: values.MaybeStr = None,
    scenario: values.MaybeStr = None,
) -> list[WeatherDrill]:
    """Drills by state or scenario, soonest first."""
    drills_rows = store.fetchall(
        "SELECT * FROM weather_drills "
        "WHERE (? IS NULL OR status = ?) AND (? IS NULL OR scenario = ?) "
        "ORDER BY scheduled_on, reference",
        (
            status,
            values.choice_or_none(status, DRILL_STATUSES, field="status"),
            scenario,
            values.choice_or_none(scenario, SCENARIOS, field="scenario"),
        ),
    )
    return [_drill_from_row(row) for row in drills_rows]


def drill_coverage(store: Store, on_date: str) -> values.Report:
    """Which scenarios were rehearsed in the last year, which were not."""
    coverage_day = values.parse_date(on_date, field="on")
    window_start = (coverage_day - timedelta(days=364)).isoformat()
    completed = [
        drill
        for drill in list_drills(store, status="completed")
        if drill.completed_on is not None
        and window_start <= drill.completed_on <= coverage_day.isoformat()
    ]
    scheduled = [
        drill
        for drill in list_drills(store, status="scheduled")
        if drill.scheduled_on >= coverage_day.isoformat()
    ]
    by_scenario: list[values.Report] = []
    for scenario in SCENARIOS:
        rehearsed = [drill for drill in completed if drill.scenario == scenario]
        upcoming = [drill for drill in scheduled if drill.scenario == scenario]
        by_scenario.append(
            {
                "scenario": scenario,
                "completed_last_year": len(rehearsed),
                "live_drills": sum(1 for drill in rehearsed if drill.kind == "live"),
                "participants_total": sum(drill.participants for drill in rehearsed),
                "next_scheduled": upcoming[0].scheduled_on if upcoming else None,
                "rehearsed": bool(rehearsed),
            }
        )
    unrehearsed = [entry["scenario"] for entry in by_scenario if not entry["rehearsed"]]
    return {
        "on_date": coverage_day.isoformat(),
        "window_from": window_start,
        "scenarios": by_scenario,
        "unrehearsed_scenarios": unrehearsed,
        "completed_total": len(completed),
        "partial": bool(unrehearsed),
    }

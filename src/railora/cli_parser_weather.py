"""Weather command declaration: readings to seasonal readiness.

Declared apart from the operations parser, like the signal group,
so each declaration file stays readable whole. Leaves are declared
through the shared helpers as a table; dispatch lives in
:mod:`railora.cli_commands_weather`.
"""

from __future__ import annotations

import argparse

from railora import cli_parser_helpers as helpers
from railora.cli_parser_helpers import SubParsers

_MEASURE_FLAGS = (
    "--temp-tenths-c",
    "--wind-kmh",
    "--gust-kmh",
    "--precip-tenths-mm",
    "--snow-cm",
    "--visibility-m",
    "--adhesion-risk",
)
_THRESHOLD_FLAGS = (
    "--adhesion-risk-at-least",
    "--temp-at-least-tenths",
    "--temp-at-most-tenths",
    "--gust-at-least-kmh",
    "--precip-at-least-tenths-mm",
    "--speed-cap-kmh",
    "--extra-minutes-per-leg",
    "--treatment-interval-days",
)


def _reading_leaf(weather: SubParsers, name: str, help_text: str) -> None:
    """A forecast/observe leaf: phenomenon, window, place, measures."""
    parser = helpers.leaf(weather, name, help_text)
    helpers.required_options(parser, "--phenomenon", "--severity", "--start", "--end")
    helpers.on(parser, required=True)
    helpers.optional_options(parser, "--station", "--source")
    helpers.section_pair(parser)
    helpers.int_options(parser, optional=_MEASURE_FLAGS)
    if name == "forecast":
        helpers.optional_options(parser, "--supersedes")


def _dated_leaf(
    weather: SubParsers, name: str, help_text: str, *positionals: str
) -> argparse.ArgumentParser:
    """A leaf judged on a required --on date, optionally at a clock."""
    parser = helpers.leaf(weather, name, help_text, *positionals)
    helpers.on(parser, required=True)
    return parser


def add_weather_commands(commands: SubParsers) -> None:
    """Declare the weather group: readings to reports in one table."""
    weather = helpers.group(
        commands, "weather", "weather, adhesion and seasonal operations"
    )
    _reading_leaf(weather, "forecast", "record a weather forecast")
    _reading_leaf(weather, "observe", "record a weather observation")
    readings = helpers.leaf(
        weather, "readings", "weather readings, optionally filtered"
    )
    helpers.status(readings)
    helpers.on(readings)
    helpers.optional_options(
        readings, "--kind", "--phenomenon", "--severity", "--station"
    )
    helpers.section_pair(readings)
    helpers.named_leaves(
        weather, ("reading-show", "assess"), "a weather reading", "reference"
    )
    withdraw = helpers.leaf(
        weather, "reading-withdraw", "withdraw a reading as wrong", "reference"
    )
    helpers.required_options(withdraw, "--note")
    restrict = helpers.leaf(
        weather, "restrict", "impose a restriction or closure", "reference"
    )
    helpers.on(restrict, required=True)
    helpers.required_options(
        restrict, "--at", "--expires-on", "--expires-at", "--reason"
    )
    restrict.add_argument("--declare-disruption", action="store_true")
    restrict.add_argument("--propose-possession", action="store_true")
    helpers.section_pair(restrict)
    helpers.int_options(restrict, optional=("--limit-kmh",))
    restrict.add_argument("--closure", action="store_true")
    lift = helpers.leaf(weather, "lift", "lift a weather restriction", "reference")
    helpers.on(lift, required=True)
    helpers.required_options(lift, "--at")
    helpers.note(lift)
    lift.add_argument("--resolve-disruption", action="store_true")
    restrictions = helpers.leaf(
        weather, "restrictions", "weather restrictions, closures first"
    )
    helpers.status(restrictions)
    helpers.on(restrictions)
    helpers.optional_options(restrictions, "--kind", "--phenomenon", "--at")
    helpers.section_pair(restrictions)
    effective = _dated_leaf(
        weather, "effective", "effective speed on a section", "from_code", "to_code"
    )
    helpers.optional_options(effective, "--at")
    impact = helpers.leaf(
        weather,
        "impact",
        "services a limit or closure would catch",
        "from_code",
        "to_code",
    )
    helpers.on(impact, required=True)
    helpers.required_options(impact, "--start", "--end")
    helpers.int_options(impact, optional=("--limit-kmh",))
    impact.add_argument("--closure", action="store_true")
    plan = helpers.leaf(
        weather,
        "treatment-plan",
        "plan an adhesion treatment run",
        "from_code",
        "to_code",
    )
    helpers.on(plan, required=True)
    helpers.required_options(plan, "--kind", "--start", "--end", "--unit", "--driver")
    helpers.optional_options(plan, "--reading")
    helpers.note(plan)
    helpers.named_leaves(
        weather,
        ("treatment-authorise", "treatment-cancel"),
        "a treatment run",
        "reference",
    )
    complete = helpers.leaf(
        weather, "treatment-complete", "complete a treatment run", "reference"
    )
    helpers.required_options(complete, "--end")
    helpers.int_options(complete, optional=("--sand-kg",))
    helpers.note(complete)
    treatments = helpers.leaf(weather, "treatments", "adhesion treatment runs")
    helpers.status(treatments)
    helpers.on(treatments)
    helpers.optional_options(treatments, "--kind", "--unit", "--driver")
    helpers.section_pair(treatments)
    adhesion_state = _dated_leaf(
        weather,
        "adhesion-state",
        "adhesion risk on one section",
        "from_code",
        "to_code",
    )
    helpers.optional_options(adhesion_state, "--at")
    season = helpers.leaf(weather, "season-add", "draft a seasonal plan", "code")
    helpers.required_options(
        season, "--kind", "--name", "--valid-from", "--valid-to", "--trigger"
    )
    helpers.optional_options(season, "--trigger-severity")
    helpers.int_options(season, optional=_THRESHOLD_FLAGS)
    helpers.named_leaves(
        weather, ("season-approve", "season-retire"), "a seasonal plan", "code"
    )
    seasons = helpers.leaf(weather, "seasons", "seasonal plans")
    helpers.status(seasons)
    helpers.on(seasons)
    helpers.optional_options(seasons, "--kind")
    checklist_add = helpers.leaf(
        weather, "checklist-add", "add readiness work to a plan", "code"
    )
    helpers.required_options(checklist_add, "--title", "--owner", "--due")
    for name in ("checklist-done", "checklist-waive"):
        settle = helpers.leaf(weather, name, f"{name} a checklist item", "reference")
        helpers.on(settle, required=True)
        helpers.note(settle)
    checklist = helpers.leaf(weather, "checklist", "seasonal readiness checklist")
    helpers.status(checklist)
    helpers.on(checklist)
    helpers.optional_options(checklist, "--plan")
    activate = helpers.leaf(
        weather, "season-activate", "activate a seasonal plan", "code"
    )
    helpers.on(activate, required=True)
    helpers.required_options(activate, "--at")
    helpers.optional_options(activate, "--reading", "--authorised-by", "--reason")
    end = helpers.leaf(weather, "season-end", "end a seasonal activation", "reference")
    helpers.on(end, required=True)
    helpers.required_options(end, "--at")
    helpers.note(end)
    activations = helpers.leaf(weather, "activations", "seasonal activations")
    helpers.status(activations)
    helpers.optional_options(activations, "--plan")
    _dated_leaf(weather, "season-impact", "a day priced against running seasons")
    for name, help_text in (
        ("report", "weather over a range, delay attributed"),
        ("accuracy", "forecasts scored against observations"),
        ("delay-attribution", "weather delay against all delay"),
        ("pareto", "phenomena ranked by weighted severity"),
        ("monthly-trend", "weather burden by month"),
        ("place-summary", "weather burden by place"),
        ("restriction-summary", "restrictions and closures over a range"),
        ("treatment-summary", "adhesion treatment over a range"),
        ("activation-summary", "seasonal activations over a range"),
        ("exceedances", "readings past the closure thresholds"),
        ("forecast-coverage", "forecasts against observations by phenomenon"),
    ):
        helpers.range_args(helpers.leaf(weather, name, help_text))
    adhesion = _dated_leaf(weather, "adhesion", "adhesion risk by section")
    helpers.optional_options(adhesion, "--at")
    _dated_leaf(weather, "heat-watch", "rail assets a hot day threatens")
    _dated_leaf(weather, "readiness", "seasonal readiness against the checklist")
    _dated_leaf(weather, "coverage", "sections a day's readings cover")
    _dated_leaf(weather, "seasonal-coverage", "seasonal plans covering a day")
    _dated_leaf(
        weather, "treatment-coverage", "treatment around a day, high risk untreated"
    )
    _dated_leaf(weather, "coverage-report", "reading, seasonal and treatment coverage")
    stress = _dated_leaf(
        weather, "stress-test", "a hypothetical phenomenon priced by day"
    )
    helpers.required_options(stress, "--phenomenon", "--severity")
    helpers.int_options(stress, optional=_MEASURE_FLAGS)
    _dated_leaf(weather, "briefing", "the morning weather briefing")
    recovery = _dated_leaf(weather, "recovery", "restrictions judged ready to lift")
    helpers.optional_options(recovery, "--at")
    _dated_leaf(weather, "treatment-gap", "treatment against the season interval")
    _dated_leaf(weather, "seasonal-variant", "the day re-timed by running seasons")
    _dated_leaf(weather, "treatment-proposal", "proposed runs for gap sections")
    _dated_leaf(weather, "alerts", "passenger weather alerts for the day")
    template = helpers.leaf(
        weather, "checklist-template", "seed standard readiness work", "code"
    )
    helpers.required_options(template, "--owner")
    _dated_leaf(weather, "station-digest", "weather by station for the day")
    helpers.leaf(weather, "export-csv", "a weather register as CSV", "kind")
    clone = helpers.leaf(
        weather, "season-clone", "clone a seasonal plan", "code", "new_code"
    )
    helpers.required_options(clone, "--valid-from", "--valid-to")
    helpers.named_leaves(weather, ("reading-chain",), "a weather reading", "reference")
    expiry = _dated_leaf(weather, "expiry", "restrictions and seasons expiring soon")
    helpers.horizon_days(expiry)
    _dated_leaf(weather, "diary", "the weather diary for one day")
    _dated_leaf(weather, "weekly", "seven weather diaries rolled into totals")
    helpers.named_leaves(weather, ("season-review",), "a seasonal plan", "code")
    section_history = helpers.leaf(
        weather, "section-history", "one section's weather past", "from_code", "to_code"
    )
    helpers.range_args(section_history)
    station_history = helpers.leaf(
        weather, "station-history", "one station's weather past", "station"
    )
    helpers.range_args(station_history)
    sand_store = helpers.leaf(weather, "sand-store", "register a sand store", "station")
    helpers.int_options(sand_store, required=("--capacity-kg", "--reorder-kg"))
    sand_deliver = helpers.leaf(
        weather, "sand-deliver", "record a sand delivery", "station"
    )
    helpers.int_options(sand_deliver, required=("--quantity-kg",))
    helpers.on(sand_deliver, required=True)
    helpers.note(sand_deliver)
    sand_issue = helpers.leaf(
        weather, "sand-issue", "draw sand from a store", "station"
    )
    helpers.int_options(sand_issue, required=("--quantity-kg",))
    helpers.on(sand_issue, required=True)
    helpers.optional_options(sand_issue, "--run")
    helpers.note(sand_issue)
    sand_adjust = helpers.leaf(
        weather, "sand-adjust", "correct a counted sand balance", "station"
    )
    helpers.int_options(sand_adjust, required=("--quantity-kg",))
    helpers.on(sand_adjust, required=True)
    helpers.required_options(sand_adjust, "--note")
    helpers.leaf(weather, "sand-stores", "every sand store with its balance")
    sand_moves = helpers.leaf(weather, "sand-movements", "the sand ledger")
    helpers.optional_options(sand_moves, "--station", "--kind")
    _dated_leaf(weather, "sand-report", "sand balances and days of cover")
    _dated_leaf(weather, "outlook", "the coming week of weather")
    _dated_leaf(weather, "risk-register", "sections ranked by forecast risk")
    _dated_leaf(weather, "sand-cover", "sand cover against forecast demand")
    for review_name, review_help in (
        ("restriction-effectiveness", "delay before and after restrictions"),
        ("treatment-effectiveness", "delay before and after treatment"),
    ):
        review_leaf = helpers.leaf(weather, review_name, review_help)
        helpers.range_args(review_leaf)
    profile = helpers.leaf(
        weather, "phenomenon-profile", "one phenomenon in profile", "phenomenon"
    )
    helpers.range_args(profile)
    annual = helpers.leaf(weather, "annual-review", "the weather year closed")
    helpers.int_options(annual, required=("--year",))
    rota = _dated_leaf(weather, "treatment-rota", "proposed treatment slots")
    helpers.int_options(rota, optional=("--days",))
    calendar = _dated_leaf(weather, "restriction-calendar", "restrictions calendared")
    helpers.int_options(calendar, optional=("--days",))
    _dated_leaf(weather, "readiness-gate", "may this plan activate cleanly", "code")
    _dated_leaf(weather, "planning", "rota, calendar and readiness gates")
    for audit_name, audit_help in (
        ("audit-unanswered", "critical readings nobody answered"),
        ("audit-untreated", "adhesion restrictions without treatment"),
        ("audit-closures", "closures without completed inspection"),
        ("audit-unjustified", "treatment with no reading behind it"),
        ("audit-sand", "sand laid against sand issued"),
        ("audit", "every weather audit join counted"),
    ):
        audit_leaf = helpers.leaf(weather, audit_name, audit_help)
        helpers.range_args(audit_leaf)
    helpers.leaf(weather, "audit-withdrawn", "activations on withdrawn readings")
    notice = helpers.leaf(weather, "notice-draft", "draft a passenger weather notice")
    helpers.required_options(
        notice, "--headline", "--body", "--channel", "--valid-from", "--valid-to"
    )
    helpers.optional_options(notice, "--station", "--reading", "--restriction")
    publish = helpers.leaf(weather, "notice-publish", "publish a notice", "reference")
    helpers.on(publish, required=True)
    withdraw = helpers.leaf(
        weather, "notice-withdraw", "withdraw a notice", "reference"
    )
    helpers.required_options(withdraw, "--reason")
    notices = helpers.leaf(weather, "notices", "passenger weather notices")
    helpers.optional_options(notices, "--status", "--channel", "--station")
    helpers.on(notices)
    expire = helpers.leaf(weather, "notice-expire", "expire stale notices")
    helpers.on(expire, required=True)
    _dated_leaf(weather, "notice-digest", "what passengers are told today")
    drill = helpers.leaf(weather, "drill-schedule", "schedule a weather drill")
    helpers.required_options(drill, "--title", "--scenario", "--kind", "--lead")
    helpers.on(drill, required=True)
    complete = helpers.leaf(weather, "drill-complete", "complete a drill", "reference")
    helpers.on(complete, required=True)
    helpers.int_options(complete, required=("--participants",))
    helpers.required_options(complete, "--findings")
    helpers.named_leaves(weather, ("drill-cancel",), "a weather drill", "reference")
    drills = helpers.leaf(weather, "drills", "weather drills")
    helpers.optional_options(drills, "--status", "--scenario")
    _dated_leaf(weather, "drill-coverage", "scenarios rehearsed in the last year")
    equipment = helpers.leaf(
        weather, "equipment-check", "check a unit's weather kit", "unit"
    )
    helpers.required_options(equipment, "--kind", "--result")
    helpers.on(equipment, required=True)
    helpers.int_options(equipment, optional=("--valid-days",))
    helpers.optional_options(equipment, "--defect")
    equipment_list = helpers.leaf(weather, "equipment-list", "weather kit checks")
    helpers.optional_options(equipment_list, "--unit", "--kind", "--result")
    _dated_leaf(weather, "fleet-readiness", "powered units whose weather kit is ready")
    _dated_leaf(weather, "unit-readiness", "one unit's weather kit judged", "unit")
    equipment_expiry = _dated_leaf(
        weather, "equipment-expiry", "weather kit checks expiring soon"
    )
    helpers.horizon_days(equipment_expiry)
    for verify_name, verify_help in (
        ("calibration", "forecast severity against observed severity"),
        ("measure-bias", "signed forecast error by measure"),
        ("phenomenon-skill", "which phenomena verify worst"),
        ("place-skill", "which places verify worst"),
        ("source-skill", "which forecast source verifies worst"),
        ("verification", "calibration, bias and skill together"),
    ):
        verify_leaf = helpers.leaf(weather, verify_name, verify_help)
        helpers.range_args(verify_leaf)
    for climate_name, climate_help in (
        ("degree-days", "heating and cooling degree-days, frost and heat days"),
        ("precipitation", "rainfall, snowfall and wet days"),
        ("climate-extremes", "the worst observed readings of the range"),
        ("place-climate", "weather exposure by section and station"),
    ):
        climate_leaf = helpers.leaf(weather, climate_name, climate_help)
        helpers.range_args(climate_leaf)
    monthly = helpers.leaf(weather, "monthly-climate", "climate by month for a year")
    helpers.int_options(monthly, required=("--year",))
    _dated_leaf(weather, "passenger-impact", "passengers on services weather catches")
    _dated_leaf(
        weather, "station-exposure", "passengers booked by station, notices checked"
    )
    compensation = helpers.leaf(
        weather, "compensation-exposure", "weather delay compensation exposure"
    )
    helpers.range_args(compensation)
    _dated_leaf(weather, "asset-watch", "assets every live phenomenon threatens")
    _dated_leaf(weather, "frost-watch", "assets a frost day threatens")
    _dated_leaf(weather, "flood-watch", "assets a flood day threatens")
    _dated_leaf(weather, "wind-watch", "assets a wind day threatens")
    _dated_leaf(
        weather, "phenomenon-watch", "assets one phenomenon threatens", "phenomenon"
    )
    for energy_name, energy_help in (
        ("consumption-variance", "traction variance on weather days against quiet"),
        ("degree-day-energy", "degree-days priced at the electric rate"),
        ("slip-energy", "excess consumption on adhesion days"),
    ):
        energy_leaf = helpers.leaf(weather, energy_name, energy_help)
        helpers.range_args(energy_leaf)
    _dated_leaf(weather, "preheat-plan", "depot preheating for a cold morning")
    _dated_leaf(weather, "crew-exposure", "rostered crew exposed to today's weather")
    _dated_leaf(weather, "relief-watch", "duties needing heat or cold relief")
    for crew_name, crew_help in (
        ("season-exposure", "who carried the season's weather"),
        ("phenomenon-crew", "crew exposure by phenomenon"),
    ):
        crew_leaf = helpers.leaf(weather, crew_name, crew_help)
        helpers.range_args(crew_leaf)
    _dated_leaf(weather, "patrol-plan", "inspect-first assets as a patrol order")

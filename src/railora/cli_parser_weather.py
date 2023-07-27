"""Weather command declaration: readings to seasonal readiness.

Declared apart from the operations parser, like the signal group,
so each declaration file stays readable whole. Leaves are declared
through the shared helpers as a table; dispatch lives in
:mod:`railora.cli_commands_weather`.
"""

from __future__ import annotations

import argparse

from railora.cli_parser_helpers import (
    SubParsers,
    group,
    int_options,
    leaf,
    named_leaves,
    note,
    on,
    optional_options,
    range_args,
    required_options,
    section_pair,
    status,
)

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
    parser = leaf(weather, name, help_text)
    required_options(parser, "--phenomenon", "--severity", "--start", "--end")
    on(parser, required=True)
    optional_options(parser, "--station", "--source")
    section_pair(parser)
    int_options(parser, optional=_MEASURE_FLAGS)
    if name == "forecast":
        optional_options(parser, "--supersedes")


def _dated_leaf(
    weather: SubParsers, name: str, help_text: str, *positionals: str
) -> argparse.ArgumentParser:
    """A leaf judged on a required --on date, optionally at a clock."""
    parser = leaf(weather, name, help_text, *positionals)
    on(parser, required=True)
    return parser


def add_weather_commands(commands: SubParsers) -> None:
    """Declare the weather group: readings to reports in one table."""
    weather = group(commands, "weather", "weather, adhesion and seasonal operations")
    _reading_leaf(weather, "forecast", "record a weather forecast")
    _reading_leaf(weather, "observe", "record a weather observation")
    readings = leaf(weather, "readings", "weather readings, optionally filtered")
    status(readings)
    on(readings)
    optional_options(readings, "--kind", "--phenomenon", "--severity", "--station")
    section_pair(readings)
    named_leaves(weather, ("reading-show", "assess"), "a weather reading", "reference")
    withdraw = leaf(weather, "reading-withdraw", "withdraw a reading as wrong", "reference")
    required_options(withdraw, "--note")
    restrict = leaf(weather, "restrict", "impose a restriction or closure", "reference")
    on(restrict, required=True)
    required_options(restrict, "--at", "--expires-on", "--expires-at", "--reason")
    restrict.add_argument("--declare-disruption", action="store_true")
    restrict.add_argument("--propose-possession", action="store_true")
    section_pair(restrict)
    int_options(restrict, optional=("--limit-kmh",))
    restrict.add_argument("--closure", action="store_true")
    lift = leaf(weather, "lift", "lift a weather restriction", "reference")
    on(lift, required=True)
    required_options(lift, "--at")
    note(lift)
    lift.add_argument("--resolve-disruption", action="store_true")
    restrictions = leaf(weather, "restrictions", "weather restrictions, closures first")
    status(restrictions)
    on(restrictions)
    optional_options(restrictions, "--kind", "--phenomenon", "--at")
    section_pair(restrictions)
    effective = _dated_leaf(
        weather, "effective", "effective speed on a section", "from_code", "to_code"
    )
    optional_options(effective, "--at")
    impact = leaf(
        weather, "impact", "services a limit or closure would catch", "from_code", "to_code"
    )
    on(impact, required=True)
    required_options(impact, "--start", "--end")
    int_options(impact, optional=("--limit-kmh",))
    impact.add_argument("--closure", action="store_true")
    plan = leaf(weather, "treatment-plan", "plan an adhesion treatment run", "from_code", "to_code")
    on(plan, required=True)
    required_options(plan, "--kind", "--start", "--end", "--unit", "--driver")
    optional_options(plan, "--reading")
    note(plan)
    named_leaves(
        weather, ("treatment-authorise", "treatment-cancel"), "a treatment run", "reference"
    )
    complete = leaf(weather, "treatment-complete", "complete a treatment run", "reference")
    required_options(complete, "--end")
    int_options(complete, optional=("--sand-kg",))
    note(complete)
    treatments = leaf(weather, "treatments", "adhesion treatment runs")
    status(treatments)
    on(treatments)
    optional_options(treatments, "--kind", "--unit", "--driver")
    section_pair(treatments)
    adhesion_state = _dated_leaf(
        weather, "adhesion-state", "adhesion risk on one section", "from_code", "to_code"
    )
    optional_options(adhesion_state, "--at")
    season = leaf(weather, "season-add", "draft a seasonal plan", "code")
    required_options(season, "--kind", "--name", "--valid-from", "--valid-to", "--trigger")
    optional_options(season, "--trigger-severity")
    int_options(season, optional=_THRESHOLD_FLAGS)
    named_leaves(weather, ("season-approve", "season-retire"), "a seasonal plan", "code")
    seasons = leaf(weather, "seasons", "seasonal plans")
    status(seasons)
    on(seasons)
    optional_options(seasons, "--kind")
    checklist_add = leaf(weather, "checklist-add", "add readiness work to a plan", "code")
    required_options(checklist_add, "--title", "--owner", "--due")
    for name in ("checklist-done", "checklist-waive"):
        settle = leaf(weather, name, f"{name} a checklist item", "reference")
        on(settle, required=True)
        note(settle)
    checklist = leaf(weather, "checklist", "seasonal readiness checklist")
    status(checklist)
    on(checklist)
    optional_options(checklist, "--plan")
    activate = leaf(weather, "season-activate", "activate a seasonal plan", "code")
    on(activate, required=True)
    required_options(activate, "--at")
    optional_options(activate, "--reading", "--authorised-by", "--reason")
    end = leaf(weather, "season-end", "end a seasonal activation", "reference")
    on(end, required=True)
    required_options(end, "--at")
    note(end)
    activations = leaf(weather, "activations", "seasonal activations")
    status(activations)
    optional_options(activations, "--plan")
    _dated_leaf(weather, "season-impact", "a day priced against running seasons")
    for name, help_text in (
        ("report", "weather over a range, delay attributed"),
        ("accuracy", "forecasts scored against observations"),
        ("delay-attribution", "weather delay against all delay"),
    ):
        range_args(leaf(weather, name, help_text))
    adhesion = _dated_leaf(weather, "adhesion", "adhesion risk by section")
    optional_options(adhesion, "--at")
    _dated_leaf(weather, "heat-watch", "rail assets a hot day threatens")
    _dated_leaf(weather, "readiness", "seasonal readiness against the checklist")

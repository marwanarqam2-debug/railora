"""Station-operations command declaration: staffing to scorecards."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import (
    args,
    int_flags,
    leaf_table,
    on,
    range_args,
    station_option,
    status,
)
from railora.cli_parser_helpers import option_flags as _options

_ints = int_flags

if TYPE_CHECKING:
    import argparse

    from railora.cli_parser_helpers import SubParsers


def _window(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--from-time", dest="starts", required=True, help="HH:MM")
    parser.add_argument("--to-time", dest="ends", required=True, help="HH:MM")


def _reference(parser: argparse.ArgumentParser) -> None:
    args(parser, "reference")


def _reference_leaves(station: SubParsers, *leaves: tuple[str, str]) -> None:
    """Reference-only leaves declared as (name, help) pairs."""
    leaf_table(station, leaves, None, "reference")


def add_station_ops_commands(station: SubParsers) -> None:
    """Declare the station ops-* leaves under the station group."""
    shift_plan = station.add_parser("ops-shift-plan", help="roster a station duty")
    args(shift_plan, "station", "crew")
    _options(shift_plan, "--duty", "--date", required=True)
    _window(shift_plan)
    _options(shift_plan, "--required-cert", "--note")
    shift_list = station.add_parser("ops-shift-list", help="list station shifts")
    station_option(shift_list)
    _options(shift_list, "--crew", "--date", "--duty")
    status(shift_list)
    _reference_leaves(
        station,
        ("ops-shift-show", "show one station shift"),
        ("ops-shift-activate", "start a station shift"),
        ("ops-shift-complete", "complete a station shift"),
        ("ops-shift-cancel", "cancel a station shift"),
        ("ops-shift-absent", "mark a station shift absent"),
    )
    coverage = station.add_parser("ops-coverage", help="station-day staffing coverage")
    args(coverage, "station", "date")
    staffing = station.add_parser("ops-staffing-report", help="staffing by duty")
    range_args(staffing)

    dispatch_plan = station.add_parser(
        "ops-dispatch-plan", help="plan a platform dispatch"
    )
    args(dispatch_plan, "station", "service", "date")
    _ints(dispatch_plan, "--platform", required=True)
    _options(dispatch_plan, "--dispatcher", required=True)
    checklist = station.add_parser(
        "ops-dispatch-checklist", help="tick dispatch checklist"
    )
    _reference(checklist)
    for flag in ("--doors-checked", "--platform-clear", "--signal-observed"):
        checklist.add_argument(flag, action="store_true")
    _reference_leaves(
        station,
        ("ops-dispatch-show", "show one platform dispatch"),
        ("ops-dispatch-cancel", "cancel a platform dispatch"),
    )
    leaf_table(
        station,
        (
            ("ops-dispatch-ready", "call a train ready"),
            ("ops-dispatch-held", "hold a train at the platform"),
            ("ops-dispatch-departed", "record the train dispatched"),
        ),
        lambda leaf: _options(leaf, "--at", "--reason"),
        "reference",
    )
    dispatch_list = station.add_parser(
        "ops-dispatch-list", help="list platform dispatches"
    )
    station_option(dispatch_list)
    status(dispatch_list)
    _options(dispatch_list, "--date")
    dispatch_report = station.add_parser(
        "ops-dispatch-report", help="dispatch punctuality"
    )
    range_args(dispatch_report)

    count = station.add_parser("ops-crowd-count", help="record a crowd count")
    args(count, "station")
    _options(count, "--area", "--date", "--at", required=True)
    _ints(count, "--headcount", "--capacity", required=True)
    _ints(count, "--platform")
    _options(count, "--source", "--disruption")
    count_list = station.add_parser("ops-crowd-counts", help="list crowd counts")
    station_option(count_list)
    _options(count_list, "--date", "--area")
    control = station.add_parser("ops-crowd-control-plan", help="plan a crowd control")
    args(control, "station")
    _options(control, "--kind", "--area", "--date", "--reason", required=True)
    _window(control)
    _options(control, "--disruption", "--assistance-note")
    _reference_leaves(
        station,
        ("ops-crowd-control-show", "show one crowd control"),
        ("ops-crowd-control-activate", "activate a crowd control"),
        ("ops-crowd-control-cancel", "cancel a crowd control"),
    )
    lift = station.add_parser("ops-crowd-control-lift", help="lift a crowd control")
    _reference(lift)
    _options(lift, "--at", required=True)
    control_list = station.add_parser("ops-crowd-controls", help="list crowd controls")
    station_option(control_list)
    status(control_list)
    _options(control_list, "--date")
    crowd_report = station.add_parser("ops-crowd-report", help="crowd pressure by area")
    range_args(crowd_report)

    drill = station.add_parser(
        "ops-drill-schedule", help="schedule an evacuation drill"
    )
    args(drill, "station")
    _options(drill, "--date", "--muster-point", required=True)
    _options(drill, "--kind")
    _ints(drill, "--participants")
    drill_done = station.add_parser(
        "ops-drill-complete", help="complete an evacuation drill"
    )
    _reference(drill_done)
    _ints(drill_done, "--participants", "--evacuated", "--duration-min", required=True)
    _options(drill_done, "--outcome", required=True)
    _options(drill_done, "--findings")
    _reference_leaves(
        station,
        ("ops-drill-show", "show one evacuation drill"),
        ("ops-drill-cancel", "cancel an evacuation drill"),
    )
    drill_list = station.add_parser("ops-drills", help="list evacuation drills")
    station_option(drill_list)
    status(drill_list)
    _options(drill_list, "--kind")
    drills_due = station.add_parser(
        "ops-drills-due", help="stations past drill due date"
    )
    on(drills_due, required=True)

    case = station.add_parser(
        "ops-case-report", help="report a vulnerable-passenger case"
    )
    args(case, "station")
    _options(case, "--kind", "--date", "--at", "--description", required=True)
    _options(case, "--last-seen", "--age-band", "--assistance", "--lost-property")
    leaf_table(
        station,
        (
            ("ops-case-show", "show one vulnerable-passenger case"),
            ("ops-case-searching", "mark a case searching"),
            ("ops-case-close", "close a vulnerable-passenger case"),
        ),
        lambda leaf: leaf.add_argument("--safeguarding-referral", action="store_true"),
        "reference",
    )
    reunite = station.add_parser(
        "ops-case-reunited", help="reunite a vulnerable passenger"
    )
    _reference(reunite)
    _options(reunite, "--found-at", "--reunited-with", required=True)
    reunite.add_argument("--safeguarding-referral", action="store_true")
    escalate = station.add_parser(
        "ops-case-escalate", help="escalate a vulnerable case"
    )
    _reference(escalate)
    _options(escalate, "--reason", required=True)
    escalate.add_argument("--safeguarding-referral", action="store_true")
    case_list = station.add_parser("ops-cases", help="list vulnerable-passenger cases")
    station_option(case_list)
    status(case_list)
    _options(case_list, "--kind")
    case_open = station.add_parser("ops-cases-open", help="open cases, oldest first")
    station_option(case_open)
    care_report = station.add_parser(
        "ops-care-report", help="reunion speed and escalations"
    )
    range_args(care_report)

    cleaning = station.add_parser(
        "ops-cleaning-record", help="record a cleaning inspection"
    )
    args(cleaning, "station")
    _options(cleaning, "--area", "--inspector", "--date", required=True)
    _ints(cleaning, "--score", required=True)
    _options(cleaning, "--facility", "--retail-unit", "--defects")
    _ints(cleaning, "--remedial-days")
    remedial = station.add_parser(
        "ops-cleaning-remedial-done", help="complete a remedial"
    )
    _reference(remedial)
    on(remedial, required=True)
    _reference(
        station.add_parser("ops-cleaning-show", help="show one cleaning inspection")
    )
    cleaning_list = station.add_parser(
        "ops-cleaning-list", help="list cleaning inspections"
    )
    station_option(cleaning_list)
    _options(cleaning_list, "--area", "--remedial-status")
    cleaning_report = station.add_parser(
        "ops-cleaning-report", help="presentation by station"
    )
    range_args(cleaning_report)

    gate_count = station.add_parser(
        "ops-gateline-count", help="count gateline throughput"
    )
    args(gate_count, "station", "gate")
    _options(gate_count, "--date", required=True)
    _window(gate_count)
    _ints(gate_count, "--entries", "--exits", required=True)
    gate_count.add_argument("--rejected", type=int, default=0)
    gate_counts = station.add_parser("ops-gateline-counts", help="list gateline counts")
    station_option(gate_counts)
    _options(gate_counts, "--date", "--gate")
    failure = station.add_parser("ops-gate-failure", help="report a gate failure")
    args(failure, "station", "gate")
    _options(failure, "--kind", "--date", "--at", required=True)
    failure.add_argument("--passengers-affected", type=int, default=0)
    failure.add_argument("--manual-gate-opened", action="store_true")
    _options(failure, "--validator-fault", "--inspection-shift")
    repair = station.add_parser("ops-gate-repair", help="repair a gate failure")
    _reference(repair)
    _options(repair, "--at", required=True)
    _options(repair, "--note")
    _reference(
        station.add_parser("ops-gate-failure-show", help="show one gate failure")
    )
    failures = station.add_parser("ops-gate-failures", help="list gate failures")
    station_option(failures)
    status(failures)
    _options(failures, "--kind")
    gateline_report = station.add_parser(
        "ops-gateline-report", help="gateline by station"
    )
    range_args(gateline_report)

    info = station.add_parser(
        "ops-info-check", help="check passenger-information accuracy"
    )
    args(info, "station")
    _options(info, "--channel", "--date", "--at", "--subject", required=True)
    info.add_argument("--inaccurate", action="store_true")
    _ints(info, "--platform")
    _options(info, "--discrepancy", "--corrected-at")
    correct = station.add_parser(
        "ops-info-correct", help="correct an inaccurate message"
    )
    _reference(correct)
    _options(correct, "--at", required=True)
    _reference(station.add_parser("ops-info-show", help="show one information check"))
    info_list = station.add_parser("ops-info-checks", help="list information checks")
    station_option(info_list)
    _options(info_list, "--channel", "--date")
    info_report = station.add_parser("ops-info-report", help="information accuracy")
    range_args(info_report)

    scorecard = station.add_parser(
        "ops-scorecard", help="one station performance scorecard"
    )
    args(scorecard, "station")
    range_args(scorecard)
    scorecards = station.add_parser("ops-scorecards", help="all stations ranked")
    range_args(scorecards)
    station.add_parser("ops-handbook", help="station operations handbook index")
    handbook_show = station.add_parser("ops-handbook-show", help="one handbook topic")
    args(handbook_show, "code")
    handbook_search = station.add_parser(
        "ops-handbook-search", help="search the handbook"
    )
    args(handbook_search, "word")
    digest = station.add_parser(
        "ops-digest", help="one station-day across every ops register"
    )
    args(digest, "station")
    on(digest, required=True)
    snapshot = station.add_parser(
        "ops-snapshot", help="station operations registers snapshot"
    )
    station_option(snapshot)
    readiness = station.add_parser(
        "ops-readiness", help="stations ranked by attention needed"
    )
    on(readiness, required=True)
    handbook_register = station.add_parser(
        "ops-handbook-register", help="handbook topics governing one register"
    )
    args(handbook_register, "register")

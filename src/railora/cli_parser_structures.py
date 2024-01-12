"""Structure command declaration: register to health index."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import (
    group,
    int_flags,
    leaf,
    leaf_table,
    on,
    range_args,
    section_pair,
    status,
)
from railora.cli_parser_helpers import option_flags as _options

if TYPE_CHECKING:
    import argparse

    from railora.cli_parser_helpers import SubParsers


def _structure_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--structure", default=None)


def _reference_leaves(structure: SubParsers, *leaves: tuple[str, str]) -> None:
    leaf_table(structure, leaves, None, "reference")


def add_structure_commands(commands: SubParsers) -> None:
    """Declare the structure group: tunnels, bridges and structures."""
    structure = group(commands, "structure", "tunnels, bridges and structures")

    add = leaf(structure, "add", "register a structure", "code")
    _options(add, "--kind", "--name", required=True)
    section_pair(add)
    int_flags(add, "--chainage-m", "--length-m", "--max-axle-tenths-t", required=True)
    int_flags(add, "--span-m", "--height-m", "--clearance-mm", "--width-mm", "--gauge-mm")
    _options(add, "--built", "--condition", "--asset", "--watercourse")
    listing = leaf(structure, "list", "list structures")
    _options(listing, "--kind", "--condition")
    status(listing)
    section_pair(listing)
    on(listing)
    show = leaf(structure, "show", "show one structure", "code")
    on(show)
    set_status = leaf(structure, "status", "restrict, close or retire", "code", "status")
    _options(set_status, "--reason")
    leaf(structure, "check-unit", "judge a unit against a structure", "code", "unit")

    inspect = leaf(structure, "inspect", "record an examination", "code")
    _options(inspect, "--regime", "--date", "--inspector", "--condition", required=True)
    _options(
        inspect,
        "--severity",
        "--findings",
        "--asset-inspection",
        "--defect-category",
    )
    int_flags(inspect, "--defect-grade")
    inspections = leaf(structure, "inspections", "list examinations")
    _structure_option(inspections)
    _options(inspections, "--regime", "--severity")
    _reference_leaves(structure, ("inspection-show", "show one examination"))
    due = leaf(structure, "inspections-due", "examinations past due")
    on(due, required=True)

    defect = leaf(structure, "defect-report", "grade and record a defect", "code")
    _options(defect, "--category", "--description", "--date", required=True)
    int_flags(defect, "--grade", required=True)
    int_flags(defect, "--possession")
    _options(defect, "--inspection")
    defects = leaf(structure, "defects", "list defects")
    _structure_option(defects)
    status(defects)
    _options(defects, "--category")
    on(defects)
    _reference_leaves(structure, ("defect-show", "show one defect"))
    leaf_table(
        structure,
        (
            ("defect-monitor", "monitor a defect"),
            ("defect-planned", "plan remedy for a defect"),
            ("defect-reopen", "reopen a defect"),
            ("defect-close", "close a defect"),
        ),
        lambda leaf_parser: (
            on(leaf_parser),
            _options(leaf_parser, "--note"),
            int_flags(leaf_parser, "--possession"),
        ),
        "reference",
    )

    work = leaf(structure, "work-plan", "plan remedial or preventive work", "code")
    _options(work, "--kind", "--title", "--date", required=True)
    _options(work, "--defect", "--estimate", "--contractor")
    int_flags(work, "--possession")
    works = leaf(structure, "works", "list structure works")
    _structure_option(works)
    status(works)
    _options(works, "--kind")
    _reference_leaves(
        structure,
        ("work-show", "show one work"),
        ("work-approve", "approve a work (second person)"),
        ("work-start", "start a work"),
        ("work-cancel", "cancel a work"),
    )
    complete = leaf(structure, "work-complete", "complete a work", "reference")
    on(complete, required=True)
    _options(complete, "--actual", required=True)
    complete.add_argument("--close-defect", action="store_true")

    system_add = leaf(structure, "system-add", "register a tunnel system", "code")
    _options(system_add, "--system", "--name", "--installed", required=True)
    int_flags(system_add, "--interval-days", "--spacing-m")
    _options(system_add, "--capacity-note")
    systems = leaf(structure, "systems", "list tunnel systems")
    _structure_option(systems)
    _options(systems, "--system")
    status(systems)
    on(systems)
    leaf(
        structure,
        "system-show",
        "show one tunnel system",
        "code",
        "system",
        "name",
    )
    system_status = leaf(
        structure,
        "system-status",
        "take a system offline or degrade it",
        "code",
        "system",
        "name",
        "status",
    )
    _options(system_status, "--reason")
    test = leaf(structure, "system-test", "record a system test", "code")
    _options(test, "--system", "--name", "--date", "--tester", "--result", required=True)
    int_flags(test, "--measured-value")
    _options(test, "--measured-unit", "--findings")
    tests = leaf(structure, "system-tests", "list system tests")
    _structure_option(tests)
    _options(tests, "--result")
    evacuation = leaf(structure, "evacuation", "tunnel evacuation readiness", "code")
    on(evacuation, required=True)

    strike = leaf(structure, "strike", "record a bridge strike", "code")
    _options(strike, "--date", "--at", "--vehicle", "--damage", required=True)
    int_flags(strike, "--vehicle-height-mm", required=True)
    int_flags(strike, "--incident", "--delay-min")
    _options(strike, "--crossing", "--description")
    strike.add_argument("--road-closed", action="store_true")
    strikes = leaf(structure, "strikes", "list bridge strikes")
    _structure_option(strikes)
    status(strikes)
    _options(strikes, "--damage")
    _reference_leaves(
        structure,
        ("strike-show", "show one strike"),
        ("strike-investigate", "investigate a strike"),
        ("strike-close", "close a strike"),
    )

    watch = leaf(structure, "watch", "raise a scour/flood watch", "code")
    _options(watch, "--kind", "--level", "--starts", "--ends", "--action", required=True)
    _options(watch, "--weather")
    int_flags(watch, "--river-level-mm", "--threshold-mm")
    watches = leaf(structure, "watches", "list structure watches")
    _structure_option(watches)
    status(watches)
    _options(watches, "--kind")
    on(watches)
    _reference_leaves(structure, ("watch-show", "show one watch"))
    stand_down = leaf(structure, "watch-stand-down", "stand a watch down", "reference")
    on(stand_down, required=True)
    board = leaf(structure, "watch-board", "watches in force on a day")
    on(board, required=True)

    restrict = leaf(structure, "restrict", "impose a structural restriction", "code")
    _options(restrict, "--kind", "--imposed", "--expires", "--reason", required=True)
    int_flags(restrict, "--limit-kmh", "--max-axle-tenths-t", "--max-height-mm")
    _options(restrict, "--defect")
    restrictions = leaf(structure, "restrictions", "list structural restrictions")
    _structure_option(restrictions)
    status(restrictions)
    _options(restrictions, "--kind")
    section_pair(restrictions)
    on(restrictions)
    _reference_leaves(structure, ("restriction-show", "show one restriction"))
    lift = leaf(structure, "restriction-lift", "lift a restriction", "reference")
    on(lift, required=True)
    _options(lift, "--note")
    limits = leaf(structure, "limits", "effective limits on a section", "from_code", "to_code")
    on(limits, required=True)

    health = leaf(structure, "health-index", "one structure's health index", "code")
    on(health, required=True)
    register = leaf(structure, "health-register", "structures ranked by health")
    on(register, required=True)
    plan = leaf(structure, "plan", "forward examination and works plan")
    on(plan, required=True)
    int_flags(plan, "--horizon-days")
    report = leaf(structure, "report", "structure activity over a range")
    range_args(report)
    snapshot = leaf(structure, "snapshot", "register counts and open risk")
    on(snapshot, required=True)
    ageing = leaf(structure, "defect-ageing", "open defects by age and band")
    on(ageing, required=True)
    compliance = leaf(structure, "examination-compliance", "regime compliance")
    on(compliance, required=True)
    strikes = leaf(structure, "strike-profile", "bridge strikes over a range")
    range_args(strikes)
    burden = leaf(structure, "restriction-burden", "restriction-days over a range")
    range_args(burden)
    board = leaf(structure, "readiness-board", "tunnels by evacuation readiness")
    on(board, required=True)
    history = leaf(structure, "watch-history", "watches over a range")
    range_args(history)
    recurrence = leaf(structure, "defect-recurrence", "repeat defects over a range")
    range_args(recurrence)
    variance = leaf(structure, "works-variance", "estimated against actual works spend")
    range_args(variance)
    findings = leaf(structure, "findings-trend", "examination findings over a range")
    range_args(findings)
    reliability = leaf(structure, "system-reliability", "tunnel system test outcomes")
    range_args(reliability)
    ages = leaf(structure, "age-profile", "the estate by age band and kind")
    on(ages, required=True)
    audit = leaf(structure, "restriction-audit", "live restrictions by remaining life")
    on(audit, required=True)
    handbook = leaf(structure, "handbook", "operator handbook by topic")
    _options(handbook, "--topic", "--search")
    glossary = leaf(structure, "glossary", "structure terms as enforced")
    _options(glossary, "--term", "--search")
    standards = leaf(structure, "standards", "enforced cycles, clocks and weights")
    _options(standards, "--standard", "--search")

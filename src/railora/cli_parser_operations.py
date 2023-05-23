"""Operations command declaration: infrastructure and oversight.

Possessions, incidents, safety, complaints, energy, reports, export,
audit -- the
groups that close sections, record what went wrong and answer for the
whole railway. Stock and crew declaration lives in
:mod:`railora.cli_parser_stock_crew`; dispatch lives in
:mod:`railora.cli_commands` and its siblings. Leaves are declared
through the shared helpers so each group reads as a table.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import id_leaves as _id_leaves
from railora.cli_parser_helpers import int_options as _ints
from railora.cli_parser_helpers import leaf as _leaf
from railora.cli_parser_helpers import named_leaves as _ref_leaves
from railora.cli_parser_helpers import note as _note
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import optional_options as _optional
from railora.cli_parser_helpers import range_args as _range_args
from railora.cli_parser_helpers import required_options as _required
from railora.cli_parser_helpers import risk_options as _risk
from railora.cli_parser_helpers import status as _status
from railora.cli_parser_helpers import weekdays as _weekdays

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def _window(parser: argparse.ArgumentParser) -> None:
    """Start/end/reason options possession proposal and series share."""
    _required(parser, "--start", "--end", "--reason")


def add_operations_commands(commands: SubParsers) -> None:
    """Declare possession, incident, safety, report and audit groups."""
    poss = _group(commands, "possession", "engineering possessions")
    propose = _leaf(poss, "propose", "propose a section closure", "from_code", "to_code", "date")
    _window(propose)
    _id_leaves(
        poss,
        ("approve", "activate", "complete", "cancel", "conflicts", "show", "impact"),
        "a possession",
    )
    series = _leaf(
        poss, "propose-series", "propose a recurring section closure", "from_code", "to_code"
    )
    _range_args(series, "start_date", "end_date")
    _weekdays(series)
    _window(series)
    plist = _leaf(poss, "list", "list possessions")
    _optional(plist, "--date")
    _status(plist)
    estimate = _leaf(poss, "cost-estimate", "draft a possession cost estimate", "id")
    _required(estimate, "--category", "--amount")
    _id_leaves(poss, ("cost-approve",), "a cost estimate")
    record = _leaf(poss, "cost-record", "record actual possession spend", "id")
    _required(record, "--category", "--amount", "--description")
    _on(record)
    _id_leaves(poss, ("cost-list", "cost-summary"), "for a possession")
    _range_args(_leaf(poss, "cost-report", "possession costs by category"))

    inc = _group(commands, "incident", "incident recording")
    report = _leaf(inc, "report", "report an incident on a service", "service", "date")
    _required(report, "--category", "--severity", "--description")
    _ints(report, required=("--delay-min",))
    _optional(report, "--at-station")
    _id_leaves(inc, ("investigate", "resolve", "show", "propagation"), "an incident")
    ilist = _leaf(inc, "list", "list incidents")
    _status(ilist)
    _optional(ilist, "--service")
    action = _leaf(inc, "action-add", "add a follow-up action", "id")
    _required(action, "--title", "--owner", "--due")
    actions = _leaf(inc, "actions", "list follow-up actions", "id")
    _status(actions)
    _id_leaves(inc, ("action-done", "action-cancel"), "a follow-up action")
    _on(_leaf(inc, "overdue", "open actions past their due date"), required=True)
    _range_args(_leaf(inc, "summary", "incidents by category and severity"))
    _leaf(inc, "claim-file", "file a delay-compensation claim", "id", "reference")
    claims = _leaf(inc, "claim-list", "list compensation claims")
    _ints(claims, optional=("--incident",))
    _status(claims)
    _id_leaves(
        inc, ("claim-approve", "claim-reject", "claim-pay"), "a compensation claim", with_note=True
    )
    _id_leaves(inc, ("review-open",), "a root-cause review")
    findings = _leaf(inc, "review-findings", "record review findings", "id")
    _required(findings, "--root-cause-category", "--root-cause", "--lessons")
    findings.add_argument("--contributing-factors", default="")
    _id_leaves(inc, ("review-submit", "review-show"), "a root-cause review")
    decide = _leaf(inc, "review-decide", "approve or return a review", "id")
    _required(decide, "--decision")
    _note(decide)
    reviews = _leaf(inc, "review-list", "list root-cause reviews")
    _status(reviews)
    _optional(reviews, "--root-cause-category")
    _leaf(inc, "review-queue", "major/critical incidents awaiting review")
    _range_args(_leaf(inc, "recurrence", "approved root causes in a range"))
    _range_args(_leaf(inc, "claim-report", "compensation claims by status over a range"))

    safe = _group(commands, "safety", "hazard register, actions and risk assessments")
    hadd = _leaf(safe, "hazard-add", "register a hazard")
    _required(hadd, "--title", "--category", "--scope", "--owner", "--review-due")
    _optional(hadd, "--station", "--section-from", "--section-to")
    _ints(hadd, required=("--likelihood", "--severity"))
    hadd.add_argument("--controls", default="")
    _risk(hadd, required_residual=False)
    hlist = _leaf(safe, "hazard-list", "hazard register, worst residual first")
    _on(hlist, required=True)
    _status(hlist)
    _optional(hlist, "--scope", "--category", "--station")
    _ref_leaves(safe, ("hazard-show",), "a hazard")
    mitigate = _leaf(safe, "hazard-mitigate", "strengthen hazard controls", "reference")
    _required(mitigate, "--controls")
    _risk(mitigate, required_residual=True)
    review = _leaf(safe, "hazard-review", "record a hazard review", "reference")
    _on(review, required=True)
    _required(review, "--next-review")
    _ref_leaves(safe, ("hazard-close",), "a hazard with no open actions")
    reopen = _leaf(safe, "hazard-reopen", "reopen a closed hazard", "reference")
    _required(reopen, "--review-due")
    aadd = _leaf(safe, "action-add", "raise a safety action")
    _required(aadd, "--title", "--owner", "--due")
    _optional(aadd, "--hazard")
    _ints(aadd, optional=("--incident", "--review"))
    alist = _leaf(safe, "action-list", "list safety actions")
    _status(alist)
    _optional(alist, "--hazard", "--owner")
    _ref_leaves(safe, ("action-done", "action-cancel"), "a safety action")
    _on(_leaf(safe, "overdue", "overdue safety actions, escalated by age"), required=True)
    create = _leaf(safe, "assessment-create", "draft a risk assessment")
    _required(create, "--kind", "--title")
    create.add_argument("--hazard", action="append", required=True, help="hazard reference")
    _ints(create, optional=("--possession",))
    create.add_argument("--description", default="")
    create.add_argument("--controls", default="")
    _risk(create, required_residual=True)
    _ref_leaves(safe, ("assessment-submit", "assessment-show"), "a risk assessment")
    decide_safe = _leaf(safe, "assessment-decide", "approve or refuse an assessment", "reference")
    _required(decide_safe, "--decision")
    _note(decide_safe)
    assessments = _leaf(safe, "assessment-list", "list risk assessments")
    _status(assessments)
    _optional(assessments, "--kind")
    _ints(assessments, optional=("--possession",))
    sreport = _leaf(safe, "report", "safety performance over a range")
    _range_args(sreport)
    _on(sreport, required=True)

    comp = _group(commands, "complaint", "customer complaints and service recovery")
    cfile = _leaf(comp, "file", "take a customer complaint in")
    _required(cfile, "--channel", "--category", "--severity", "--name", "--contact", "--summary")
    _on(cfile, required=True)
    _optional(cfile, "--detail", "--ticket", "--service", "--date", "--station", "--member")
    _ints(cfile, optional=("--incident",))
    _ref_leaves(comp, ("show", "notes"), "a complaint")
    clist = _leaf(comp, "list", "list complaints, soonest resolution due first")
    _status(clist)
    _optional(clist, "--category", "--station", "--assignee", "--severity")
    ctriage = _leaf(comp, "triage", "assign a complaint owner", "reference")
    _required(ctriage, "--assign")
    _on(ctriage, required=True)
    _optional(ctriage, "--severity")
    cinvestigate = _leaf(comp, "investigate", "start investigating a complaint", "reference")
    _on(cinvestigate, required=True)
    cnote = _leaf(comp, "note", "add an investigation or response note", "reference")
    _required(cnote, "--note")
    _on(cnote, required=True)
    cnote.add_argument("--kind", default="investigation")
    cresolve = _leaf(comp, "resolve", "resolve a complaint with one outcome", "reference")
    _required(cresolve, "--outcome")
    _on(cresolve, required=True)
    cresolve.add_argument("--amount", default="0")
    _note(cresolve)
    _optional(cresolve, "--root-cause-category", "--root-cause")
    cclose = _leaf(comp, "close", "close a resolved complaint", "reference")
    _on(cclose, required=True)
    creopen = _leaf(comp, "reopen", "reopen a resolved complaint", "reference")
    _required(creopen, "--reason")
    _on(creopen, required=True)
    _on(_leaf(comp, "escalate", "escalate complaints past their SLA clocks"), required=True)
    _on(_leaf(comp, "sla", "open complaints against their SLA clocks"), required=True)
    _range_args(_leaf(comp, "report", "complaint volume, SLA and recovery money"))

    energy = _group(commands, "energy", "traction energy and depot fuel")
    _leaf(energy, "rate-list", "energy rates by power kind")
    rate_set = _leaf(energy, "rate-set", "set an energy rate", "kind")
    _required(rate_set, "--expected-per-km", "--price-cents", "--carbon-grams")
    meter_add = _leaf(energy, "meter-add", "install a traction energy meter", "code")
    _required(meter_add, "--kind", "--installed")
    _optional(meter_add, "--section-from", "--section-to", "--unit")
    meter_list = _leaf(energy, "meter-list", "traction energy meters")
    _status(meter_list)
    _ref_leaves(energy, ("meter-retire",), "a meter", "code")
    reading = _leaf(energy, "reading-add", "record a cumulative meter reading", "code")
    _on(reading, required=True)
    _required(reading, "--kwh")
    reading.add_argument("--regenerated-kwh", default="0")
    _leaf(energy, "reading-list", "readings for a meter", "code")
    usage = _leaf(energy, "meter-usage", "net kWh between bracketing readings", "code")
    _range_args(usage)
    consume = _leaf(energy, "consumption-record", "record service consumption", "service", "date")
    _required(consume, "--unit", "--quantity")
    consume.add_argument("--regenerated", default="0")
    consume_list = _leaf(energy, "consumption-list", "service consumption records")
    _optional(consume_list, "--service", "--unit")
    _range_args(_leaf(energy, "report", "energy cost and carbon allocation"))
    depot_add = _leaf(energy, "depot-add", "add a fuel depot", "code")
    _required(depot_add, "--station", "--name", "--capacity-litres")
    depot_add.add_argument("--reorder-litres", default="0")
    depot_list = _leaf(energy, "depot-list", "fuel depots")
    _status(depot_list)
    _ref_leaves(energy, ("depot-close",), "a fuel depot", "code")
    deliver = _leaf(energy, "fuel-deliver", "deliver fuel to a depot", "code")
    _required(deliver, "--litres", "--price-cents")
    _on(deliver, required=True)
    issue = _leaf(energy, "fuel-issue", "issue fuel to a diesel unit", "code")
    _required(issue, "--unit", "--litres")
    _on(issue, required=True)
    _leaf(energy, "fuel-stock", "depot stock levels and reorder alerts")
    movements = _leaf(energy, "fuel-movements", "fuel movement ledger")
    _optional(movements, "--depot", "--kind")

    depot = _group(commands, "depot", "depots, stabling and shunting")
    dadd = _leaf(depot, "add", "add a depot at a station", "code")
    _required(dadd, "--station", "--name")
    dlist = _leaf(depot, "list", "list depots")
    _status(dlist)
    _optional(dlist, "--station")
    _ref_leaves(depot, ("show", "close"), "a depot", "code")
    radd = _leaf(depot, "road-add", "add a road to a depot", "depot", "code")
    _required(radd, "--kind")
    radd.add_argument("--length-m", type=int, required=True)
    radd.add_argument("--electrified", action="store_true")
    rlist = _leaf(depot, "road-list", "list depot roads", "depot")
    _status(rlist)
    for name in ("road-close", "road-open"):
        _leaf(depot, name, f"{name} a depot road", "depot", "code")
    stable = _leaf(depot, "stable", "stable a unit on a road", "depot", "road", "unit")
    _on(stable, required=True)
    _required(stable, "--at")
    _optional(stable, "--planned-out-on", "--planned-out-at", "--service", "--date")
    sform = _leaf(
        depot,
        "stable-formation",
        "stable a service formation together",
        "depot",
        "road",
        "service",
        "date",
    )
    _required(sform, "--at")
    _optional(sform, "--planned-out-on", "--planned-out-at")
    depart = _leaf(depot, "depart", "depart a stabled unit", "reference")
    _on(depart, required=True)
    _required(depart, "--at")
    _optional(depart, "--service", "--date")
    dform = _leaf(
        depot, "depart-formation", "depart a formation together", "depot", "service", "date"
    )
    _required(dform, "--at")
    slist = _leaf(depot, "stabling-list", "list stabling allocations")
    _optional(slist, "--depot", "--road", "--unit")
    _status(slist)
    shunt = _leaf(depot, "shunt-plan", "plan a shunt move", "depot", "unit")
    _required(shunt, "--from-road", "--to-road", "--start", "--end", "--driver", "--shunter")
    _on(shunt, required=True)
    _optional(shunt, "--reason")
    mlist = _leaf(depot, "shunt-list", "list shunt moves")
    _optional(mlist, "--depot", "--unit")
    _status(mlist)
    _on(mlist)
    _ref_leaves(depot, ("shunt-authorise", "shunt-complete", "shunt-cancel"), "a shunt move")
    dreport = _leaf(depot, "report", "stabling occupancy and forecast")
    _optional(dreport, "--depot")
    _on(dreport)

    reports = _group(commands, "report", "operational reports")
    _leaf(reports, "daily", "daily operations summary", "date")
    board = _leaf(reports, "board", "departure board for a station", "station", "date")
    _optional(board, "--after")
    board.add_argument("--limit", type=int, default=50)
    _optional(_leaf(reports, "revenue", "ticket revenue by fare product"), "--date")
    _leaf(reports, "overview", "network overview")
    _leaf(reports, "metrics", "prometheus text metrics")
    _leaf(reports, "load", "seats sold against formation capacity", "service", "date")
    for name, help_text in (
        ("punctuality", "incident delay by service over a range"),
        ("possessions", "possession calendar over a range"),
        ("revenue-range", "daily net revenue over a range"),
    ):
        _range_args(_leaf(reports, name, help_text))

    export = _leaf(commands, "export", "export network as JSON or CSV", "path")
    export.add_argument("--csv", action="store_true", help="stations as CSV")
    _leaf(commands, "import", "import a network JSON export", "path")
    _leaf(commands, "backup", "back up the database to a new file", "path")
    restore = _leaf(commands, "restore", "restore a backup over the database", "path")
    restore.add_argument("--force", action="store_true")

    actor = _group(commands, "actor", "actor registry and strict mode")
    register = _leaf(actor, "register", "register an actor", "name")
    register.add_argument("--role", default="operator")
    _leaf(actor, "list", "list registered actors")
    strict = _leaf(actor, "strict", "enable or disable strict actors")
    strict.add_argument("state", choices=("on", "off"))

    audit = _leaf(_group(commands, "audit", "audit trail"), "list", "recent audit entries")
    _optional(audit, "--entity")
    audit.add_argument("--limit", type=int, default=100)

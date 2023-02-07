"""Operations command declaration: infrastructure and oversight.

Possessions, incidents, reports, export, actors and audit -- the
groups that close sections, record what went wrong and answer for the
whole railway. Stock and crew declaration lives in
:mod:`railora.cli_parser_stock_crew`; dispatch lives in
:mod:`railora.cli_commands` and its siblings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import args as _args
from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import id_arg as _id
from railora.cli_parser_helpers import note as _note
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import range_args as _range_args
from railora.cli_parser_helpers import status as _status
from railora.cli_parser_helpers import weekdays as _weekdays

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_operations_commands(commands: SubParsers) -> None:
    """Declare possession, incident, report, export, actor and audit groups."""
    poss_cmd = _group(commands, "possession", "engineering possessions")
    ppropose = poss_cmd.add_parser("propose", help="propose a section closure")
    _args(ppropose, "from_code", "to_code")
    ppropose.add_argument("date")
    ppropose.add_argument("--start", required=True, help="HH:MM")
    ppropose.add_argument("--end", required=True, help="HH:MM")
    ppropose.add_argument("--reason", required=True)
    for name in ("approve", "activate", "complete", "cancel", "conflicts", "show", "impact"):
        sub = poss_cmd.add_parser(name, help=f"{name} a possession")
        _id(sub)
    pseries = poss_cmd.add_parser("propose-series", help="propose a recurring section closure")
    _args(pseries, "from_code", "to_code")
    _range_args(pseries, "start_date", "end_date")
    _weekdays(pseries)
    pseries.add_argument("--start", required=True, help="HH:MM")
    pseries.add_argument("--end", required=True, help="HH:MM")
    pseries.add_argument("--reason", required=True)
    plist = poss_cmd.add_parser("list", help="list possessions")
    plist.add_argument("--date", default=None)
    _status(plist)
    cestimate = poss_cmd.add_parser("cost-estimate", help="draft a possession cost estimate")
    _id(cestimate)
    cestimate.add_argument("--category", required=True)
    cestimate.add_argument("--amount", required=True, help="estimated cost, e.g. 4500.00")
    capprove = poss_cmd.add_parser("cost-approve", help="approve a cost estimate")
    _id(capprove)
    crecord = poss_cmd.add_parser("cost-record", help="record actual possession spend")
    _id(crecord)
    crecord.add_argument("--category", required=True)
    crecord.add_argument("--amount", required=True, help="actual cost, e.g. 512.30")
    crecord.add_argument("--description", required=True)
    _on(crecord)
    for name in ("cost-list", "cost-summary"):
        sub = poss_cmd.add_parser(name, help=f"{name} for a possession")
        _id(sub)
    creport = poss_cmd.add_parser("cost-report", help="possession costs by category")
    _range_args(creport)

    inc_cmd = _group(commands, "incident", "incident recording")
    ireport = inc_cmd.add_parser("report", help="report an incident on a service")
    _args(ireport, "service", "date")
    ireport.add_argument("--category", required=True)
    ireport.add_argument("--severity", required=True)
    ireport.add_argument("--delay-min", type=int, required=True)
    ireport.add_argument("--description", required=True)
    ireport.add_argument("--at-station", default=None)
    for name in ("investigate", "resolve", "show", "propagation"):
        sub = inc_cmd.add_parser(name, help=f"{name} an incident")
        _id(sub)
    ilist = inc_cmd.add_parser("list", help="list incidents")
    _status(ilist)
    ilist.add_argument("--service", default=None)
    iaction = inc_cmd.add_parser("action-add", help="add a follow-up action")
    _id(iaction)
    iaction.add_argument("--title", required=True)
    iaction.add_argument("--owner", required=True)
    iaction.add_argument("--due", required=True, help="due date YYYY-MM-DD")
    iactions = inc_cmd.add_parser("actions", help="list follow-up actions")
    _id(iactions)
    _status(iactions)
    for name in ("action-done", "action-cancel"):
        sub = inc_cmd.add_parser(name, help=f"{name} a follow-up action")
        _id(sub)
    ioverdue = inc_cmd.add_parser("overdue", help="open actions past their due date")
    _on(ioverdue, required=True)
    isummary = inc_cmd.add_parser("summary", help="incidents by category and severity")
    _range_args(isummary)
    iclaim = inc_cmd.add_parser("claim-file", help="file a delay-compensation claim")
    _id(iclaim)
    iclaim.add_argument("reference", help="ticket reference")
    iclaims = inc_cmd.add_parser("claim-list", help="list compensation claims")
    iclaims.add_argument("--incident", type=int, default=None)
    _status(iclaims)
    for name in ("claim-approve", "claim-reject", "claim-pay"):
        sub = inc_cmd.add_parser(name, help=f"{name} a compensation claim")
        _id(sub)
        _note(sub)
    ireview_open = inc_cmd.add_parser("review-open", help="open a root-cause review")
    _id(ireview_open)
    ireview_findings = inc_cmd.add_parser("review-findings", help="record review findings")
    _id(ireview_findings)
    ireview_findings.add_argument("--root-cause-category", required=True)
    ireview_findings.add_argument("--root-cause", required=True)
    ireview_findings.add_argument("--contributing-factors", default="")
    ireview_findings.add_argument("--lessons", required=True)
    for name in ("review-submit", "review-show"):
        sub = inc_cmd.add_parser(name, help=f"{name} a root-cause review")
        _id(sub)
    ireview_decide = inc_cmd.add_parser("review-decide", help="approve or return a review")
    _id(ireview_decide)
    ireview_decide.add_argument("--decision", required=True, help="approved or returned")
    _note(ireview_decide)
    ireview_list = inc_cmd.add_parser("review-list", help="list root-cause reviews")
    _status(ireview_list)
    ireview_list.add_argument("--root-cause-category", default=None)
    inc_cmd.add_parser("review-queue", help="major/critical incidents awaiting review")
    irecurrence = inc_cmd.add_parser("recurrence", help="approved root causes in a range")
    _range_args(irecurrence)
    iclaim_report = inc_cmd.add_parser(
        "claim-report", help="compensation claims by status over a range"
    )
    _range_args(iclaim_report)

    report_cmd = _group(commands, "report", "operational reports")
    rdaily = report_cmd.add_parser("daily", help="daily operations summary")
    rdaily.add_argument("date")
    rboard = report_cmd.add_parser("board", help="departure board for a station")
    _args(rboard, "station", "date")
    rboard.add_argument("--after", default=None, help="only departures at/after HH:MM")
    rboard.add_argument("--limit", type=int, default=50)
    rrevenue = report_cmd.add_parser("revenue", help="ticket revenue by fare product")
    rrevenue.add_argument("--date", default=None)
    report_cmd.add_parser("overview", help="network overview")
    report_cmd.add_parser("metrics", help="prometheus text metrics")
    rload = report_cmd.add_parser("load", help="seats sold against formation capacity")
    _args(rload, "service", "date")
    for name, help_text in (
        ("punctuality", "incident delay by service over a range"),
        ("possessions", "possession calendar over a range"),
        ("revenue-range", "daily net revenue over a range"),
    ):
        ranged = report_cmd.add_parser(name, help=help_text)
        _range_args(ranged)

    export_cmd = commands.add_parser("export", help="export network as JSON or CSV")
    export_cmd.add_argument("path")
    export_cmd.add_argument("--csv", action="store_true", help="stations as CSV")
    import_cmd = commands.add_parser("import", help="import a network JSON export")
    import_cmd.add_argument("path")
    backup_cmd = commands.add_parser("backup", help="back up the database to a new file")
    backup_cmd.add_argument("path")
    restore_cmd = commands.add_parser("restore", help="restore a backup over the database")
    restore_cmd.add_argument("path")
    restore_cmd.add_argument("--force", action="store_true")

    actor_cmd = _group(commands, "actor", "actor registry and strict mode")
    aregister = actor_cmd.add_parser("register", help="register an actor")
    aregister.add_argument("name")
    aregister.add_argument("--role", default="operator")
    actor_cmd.add_parser("list", help="list registered actors")
    astrict = actor_cmd.add_parser("strict", help="enable or disable strict actors")
    astrict.add_argument("state", choices=("on", "off"))

    audit = _group(commands, "audit", "audit trail")
    alist = audit.add_parser("list", help="recent audit entries")
    alist.add_argument("--entity", default=None)
    alist.add_argument("--limit", type=int, default=100)

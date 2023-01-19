"""Operations command declaration: stock, crew and infrastructure.

Split from :mod:`railora.cli_parser` at the operations seam -- the
groups that run the railway rather than sell on it or timetable it --
mirroring the commercial, disruption and station declaration modules.
The parser remains a pure declaration; dispatch lives in
:mod:`railora.cli_commands` and its siblings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import args as _args
from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import id_arg as _id
from railora.cli_parser_helpers import life_args as _life_args
from railora.cli_parser_helpers import note as _note
from railora.cli_parser_helpers import on as _on
from railora.cli_parser_helpers import range_args as _range_args
from railora.cli_parser_helpers import status as _status
from railora.cli_parser_helpers import weekdays as _weekdays

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_stock_crew_commands(commands: SubParsers) -> None:
    """Declare the rolling-stock and crew command groups."""
    stock_cmd = _group(commands, "stock", "rolling stock")
    uadd = stock_cmd.add_parser("add", help="add a stock unit")
    uadd.add_argument("code")
    uadd.add_argument("--kind", required=True)
    uadd.add_argument("--power", required=True)
    uadd.add_argument("--home", required=True)
    uadd.add_argument("--seats", type=int, default=0)
    uadd.add_argument("--capacity-kg", type=int, default=0)
    uadd.add_argument("--max-speed-kmh", type=int, default=100)
    ulist = stock_cmd.add_parser("list", help="list stock units")
    _status(ulist)
    ustatus = stock_cmd.add_parser("status", help="change a unit status")
    _args(ustatus, "code", "status")
    for name in ("assign", "unassign"):
        sub = stock_cmd.add_parser(name, help=f"{name} a unit to a service formation")
        _args(sub, "service", "date")
        sub.add_argument("unit")
    mschedule = stock_cmd.add_parser("maintenance-schedule", help="schedule maintenance for a unit")
    mschedule.add_argument("unit")
    mschedule.add_argument("--kind", default="scheduled")
    mschedule.add_argument("--description", required=True)
    mschedule.add_argument("--due", required=True, help="due date YYYY-MM-DD")
    mschedule.add_argument("--estimate", default="0.00", help="estimated cost, e.g. 450.00")
    mlist = stock_cmd.add_parser("maintenance-list", help="list maintenance records")
    mlist.add_argument("--unit", default=None)
    _status(mlist)
    mstart = stock_cmd.add_parser(
        "maintenance-start", help="maintenance-start a maintenance record"
    )
    _id(mstart)
    _on(mstart)
    mcomplete = stock_cmd.add_parser(
        "maintenance-complete", help="maintenance-complete a maintenance record"
    )
    _id(mcomplete)
    _on(mcomplete)
    mcomplete.add_argument("--actual", default=None, help="actual cost, e.g. 512.30")
    mcomplete.add_argument("--parts", default="0.00", help="parts share of actual, e.g. 200.00")
    mcancel = stock_cmd.add_parser("maintenance-cancel", help="cancel a maintenance record")
    _id(mcancel)
    moverdue = stock_cmd.add_parser(
        "maintenance-overdue", help="open maintenance past its due date"
    )
    _on(moverdue, required=True)
    mreport = stock_cmd.add_parser(
        "maintenance-report", help="maintenance by kind and status over a range"
    )
    _range_args(mreport)
    mcosts = stock_cmd.add_parser(
        "maintenance-costs", help="completed maintenance cost by unit over a range"
    )
    _range_args(mcosts)
    ushow = stock_cmd.add_parser("show", help="show one stock unit")
    ushow.add_argument("code")
    mdue = stock_cmd.add_parser(
        "maintenance-due", help="maintenance due soon, grouped by home station"
    )
    mdue.add_argument("--from", dest="from_date", required=True)
    mdue.add_argument("--within-days", type=int, default=30)
    uhistory = stock_cmd.add_parser("history", help="audit history for one unit")
    uhistory.add_argument("code")
    uhistory.add_argument("--limit", type=int, default=100)
    dreport = stock_cmd.add_parser("defect-report", help="report a defect on a unit")
    dreport.add_argument("unit")
    dreport.add_argument("--severity", required=True, help="minor, major or critical")
    dreport.add_argument("--description", required=True)
    dlist = stock_cmd.add_parser("defect-list", help="list unit defects")
    dlist.add_argument("--unit", default=None)
    _status(dlist)
    dlist.add_argument("--severity", default=None)
    dresolve = stock_cmd.add_parser("defect-resolve", help="resolve a unit defect")
    _id(dresolve)
    dresolve.add_argument("--resolution", required=True)
    dsummary = stock_cmd.add_parser(
        "defect-summary", help="defects by severity and status over a range"
    )
    _range_args(dsummary)
    dstale = stock_cmd.add_parser("defect-stale", help="open defects older than a floor")
    _on(dstale, required=True)
    dstale.add_argument("--min-age-days", type=int, default=7)
    cinstall = stock_cmd.add_parser("component-install", help="install a unit component")
    _args(cinstall, "unit", "kind", "serial")
    cinstall.add_argument("--installed-on", required=True)
    _life_args(cinstall)
    cremove = stock_cmd.add_parser("component-remove", help="remove a unit component")
    _id(cremove)
    cremove.add_argument("--removed-on", required=True)
    cinspect = stock_cmd.add_parser("component-inspect", help="inspect a unit component")
    _id(cinspect)
    cinspect.add_argument("--inspected-on", required=True)
    cinspect.add_argument("--extend-days", type=int, default=0)
    creplace = stock_cmd.add_parser("component-replace", help="replace a unit component")
    _id(creplace)
    creplace.add_argument("serial")
    _on(creplace, required=True)
    _life_args(creplace)
    cshow = stock_cmd.add_parser("component-show", help="show a component with life left")
    _id(cshow)
    _on(cshow)
    clist = stock_cmd.add_parser("component-list", help="list unit components")
    clist.add_argument("--unit", default=None)
    _status(clist)
    clist.add_argument("--kind", default=None)
    _on(clist)
    for name, help_text in (
        ("component-due", "components overdue or due soon"),
        ("component-report", "components by kind and health"),
    ):
        sub = stock_cmd.add_parser(name, help=help_text)
        _on(sub, required=True)
    cert_horizon = stock_cmd.add_parser("component-horizon", help="calendar-life expiry horizon")
    _on(cert_horizon, required=True)
    cert_horizon.add_argument("--within-days", type=int, default=90)
    csummary = stock_cmd.add_parser("component-summary", help="one unit's component health")
    csummary.add_argument("unit")
    _on(csummary)

    crew_cmd = _group(commands, "crew", "crew and rostering")
    cadd = crew_cmd.add_parser("add", help="add a crew member")
    _args(cadd, "code", "name")
    cadd.add_argument("--role", required=True)
    cadd.add_argument("--home", required=True)
    clist = crew_cmd.add_parser("list", help="list crew members")
    clist.add_argument("--role", default=None)
    cqual = crew_cmd.add_parser("qualify", help="qualify a member for a station")
    _args(cqual, "code", "station")
    cassign = crew_cmd.add_parser("assign", help="roster a member on a service")
    _args(cassign, "service", "date")
    cassign.add_argument("crew")
    cready = crew_cmd.add_parser("readiness", help="stock and crew readiness of a service")
    _args(cready, "service", "date")
    cunassign = crew_cmd.add_parser("unassign", help="remove a member from a roster")
    _args(cunassign, "service", "date", "crew")
    creplace = crew_cmd.add_parser("replace", help="swap one rostered member for another")
    _args(creplace, "service", "date", "old_crew", "new_crew")
    cduties = crew_cmd.add_parser("duties", help="duty and rest report for a member")
    cduties.add_argument("code")
    _range_args(cduties)
    cunavail = crew_cmd.add_parser("unavailable-add", help="record crew unavailability")
    cunavail.add_argument("code")
    cunavail.add_argument("--kind", required=True, help="leave, sick, training or other")
    _range_args(cunavail)
    cunavail.add_argument("--reason", required=True)
    cunavail_list = crew_cmd.add_parser("unavailable-list", help="list crew unavailability")
    cunavail_list.add_argument("--crew", default=None)
    _status(cunavail_list)
    cgaps = crew_cmd.add_parser("coverage-gaps", help="uncovered roles in a range")
    _range_args(cgaps)
    ccand = crew_cmd.add_parser("coverage-candidates", help="ranked members for a gap")
    _args(ccand, "service", "date", "role")
    cfill = crew_cmd.add_parser("coverage-fill", help="roster a member into a gap")
    _args(cfill, "service", "date", "role")
    cfill.add_argument("--crew", default=None, help="named member; default best candidate")
    cauto = crew_cmd.add_parser("coverage-auto", help="fill every gap in a range")
    _range_args(cauto)
    crate = crew_cmd.add_parser("pay-rate-add", help="add a versioned role pay rate")
    crate.add_argument("role")
    crate.add_argument("--hourly", required=True, help="hourly rate, e.g. 25.00")
    crate.add_argument("--overtime-percent", type=int, default=150)
    crate.add_argument("--from", dest="effective_from", required=True)
    cratelist = crew_cmd.add_parser("pay-rate-list", help="list role pay rates")
    cratelist.add_argument("--role", default=None)
    cslip = crew_cmd.add_parser("payslip-generate", help="generate a draft payslip")
    cslip.add_argument("code")
    _range_args(cslip)
    cslipshow = crew_cmd.add_parser("payslip-show", help="show a payslip with duty lines")
    _id(cslipshow)
    csliplist = crew_cmd.add_parser("payslip-list", help="list payslips")
    _status(csliplist)
    csliplist.add_argument("--crew", default=None)
    for name in ("payslip-approve", "payslip-pay", "payslip-void"):
        sub = crew_cmd.add_parser(name, help=f"{name} a payslip")
        _id(sub)
    cpayroll = crew_cmd.add_parser("payroll-report", help="payslips by role and status")
    _range_args(cpayroll)
    cert_grant = crew_cmd.add_parser("cert-grant", help="grant a crew certificate")
    _args(cert_grant, "code", "kind")
    cert_grant.add_argument("--issued-on", required=True)
    cert_grant.add_argument("--valid-days", type=int, required=True)
    cert_grant.add_argument("--issuer", required=True)
    cert_renew = crew_cmd.add_parser("cert-renew", help="renew a crew certificate")
    _id(cert_renew)
    cert_renew.add_argument("--renewed-on", required=True)
    cert_renew.add_argument("--valid-days", type=int, required=True)
    cert_revoke = crew_cmd.add_parser("cert-revoke", help="revoke a crew certificate")
    _id(cert_revoke)
    cert_revoke.add_argument("--reason", required=True)
    cert_list = crew_cmd.add_parser("cert-list", help="list crew certificates")
    cert_list.add_argument("--crew", default=None)
    cert_list.add_argument("--kind", default=None)
    cert_list.add_argument("--on", dest="on_date", default=None)
    cert_comp = crew_cmd.add_parser("cert-compliance", help="role certificate standing")
    _args(cert_comp, "code")
    cert_comp.add_argument("--on", dest="on_date", default=None)
    for name, help_text in (
        ("cert-gaps", "members blocked by missing certificates"),
        ("cert-report", "certificates by kind and state"),
        ("cert-matrix", "required certificates by role"),
    ):
        sub = crew_cmd.add_parser(name, help=help_text)
        sub.add_argument("--on", dest="on_date", default=None)
    cert_horizon = crew_cmd.add_parser("cert-horizon", help="certificates expiring soon")
    cert_horizon.add_argument("--on", dest="on_date", required=True)
    cert_horizon.add_argument("--within-days", type=int, default=90)
    cunavail_cancel = crew_cmd.add_parser(
        "unavailable-cancel", help="cancel a crew unavailability record"
    )
    _id(cunavail_cancel)

    period_create = crew_cmd.add_parser("roster-period-create", help="open a roster period")
    _args(period_create, "code", "name")
    _range_args(period_create, "starts_on", "ends_on")
    for flag in (
        "max-duty-min",
        "min-rest-min",
        "weekly-cap-min",
        "max-consecutive-days",
        "max-night-duties",
    ):
        period_create.add_argument(f"--{flag}", type=int, default=None)
    period_create.add_argument("--require-certificates", action="store_true")
    period_list = crew_cmd.add_parser("roster-period-list", help="list roster periods")
    _status(period_list)
    for name, help_text in (
        ("roster-period-show", "roster period with coverage summary"),
        ("roster-period-publish", "publish a draft roster period"),
        ("roster-period-lock", "lock a published roster period"),
        ("roster-template-adherence", "template pattern against actual roster"),
    ):
        sub = crew_cmd.add_parser(name, help=help_text)
        sub.add_argument("code")
    template_create = crew_cmd.add_parser("roster-template-create", help="define a weekly pattern")
    _args(template_create, "code", "name")
    template_create.add_argument("--role", required=True)
    template_create.add_argument("--pattern", required=True, help="7 marks Mon-first: D N O .")
    template_list = crew_cmd.add_parser("roster-template-list", help="list roster templates")
    template_list.add_argument("--role", default=None)
    template_assign = crew_cmd.add_parser("roster-template-assign", help="template a member")
    _args(template_assign, "period", "template", "crew")
    roster_check = crew_cmd.add_parser("roster-check", help="dry-run rostering rules")
    _args(roster_check, "service", "date", "crew")
    swap_request = crew_cmd.add_parser("swap-request", help="request a duty swap")
    _args(swap_request, "service", "date", "from_crew", "to_crew")
    swap_request.add_argument("--reason", required=True)
    swap_list = crew_cmd.add_parser("swap-list", help="list duty swap requests")
    _status(swap_list)
    swap_list.add_argument("--crew", default=None)
    for name in ("swap-approve", "swap-reject"):
        sub = crew_cmd.add_parser(name, help=f"{name} a duty swap")
        sub.add_argument("reference")
        _note(sub)
    swap_cancel = crew_cmd.add_parser("swap-cancel", help="cancel a duty swap request")
    swap_cancel.add_argument("reference")
    fatigue = crew_cmd.add_parser("fatigue-report", help="fatigue score by member")
    _range_args(fatigue)
    escalation = crew_cmd.add_parser("escalation-report", help="uncovered duties by urgency")
    _range_args(escalation)
    _on(escalation, required=True)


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

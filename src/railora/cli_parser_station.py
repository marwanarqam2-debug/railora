"""Station command declaration: facilities, accessibility, retail, lost
property, and station operations (staffing through scorecards)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora.cli_parser_helpers import (
    args,
    group,
    named_leaves,
    on,
    range_args,
    station_option,
    station_status,
    status,
)
from railora.cli_parser_station_ops import add_station_ops_commands

if TYPE_CHECKING:
    from railora.cli_parser_helpers import SubParsers


def add_lost_property_commands(station: SubParsers) -> None:
    """Declare the station lost-* commands."""
    lost_reg = station.add_parser("lost-register", help="register a found item")
    lost_reg.add_argument("category")
    lost_reg.add_argument("--description", required=True)
    lost_reg.add_argument("--station", required=True)
    lost_reg.add_argument("--found-on", required=True)
    lost_reg.add_argument("--service", default=None)
    lost_reg.add_argument("--value", default=None, help="estimated value, e.g. 40.00")
    lost_list = station.add_parser("lost-list", help="list lost property")
    status(lost_list)
    lost_list.add_argument("--category", default=None)
    station_option(lost_list)
    lost_show = station.add_parser("lost-show", help="show one found item")
    args(lost_show, "reference")
    lost_claim = station.add_parser("lost-claim", help="lodge a claim for an item")
    args(lost_claim, "reference")
    lost_claim.add_argument("--claimant", required=True)
    lost_claim.add_argument("--proof", required=True)
    lost_claim.add_argument("--claimed-on", required=True)
    lost_decide = station.add_parser("lost-decide", help="approve or reject a claim")
    args(lost_decide, "reference")
    lost_decide.add_argument("--approve", action="store_true")
    lost_decide.add_argument("--decided-on", required=True)
    lost_decide.add_argument("--identification", default=None)
    lost_decide.add_argument("--reason", default=None)
    lost_dispose = station.add_parser("lost-dispose", help="dispose of an expired item")
    args(lost_dispose, "reference")
    lost_dispose.add_argument("--disposed-on", required=True)
    lost_dispose.add_argument("--method", required=True)
    lost_dispose.add_argument("--witness", default=None)
    lost_due = station.add_parser("lost-due", help="items past retention")
    on(lost_due, required=True)
    lost_search = station.add_parser("lost-search", help="public lost property search")
    lost_search.add_argument("category")
    station_option(lost_search)
    lost_report = station.add_parser("lost-report", help="lost property by category")
    range_args(lost_report)


def add_assistance_commands(station: SubParsers) -> None:
    """Declare the station assist-* commands."""
    assist_req = station.add_parser("assist-request", help="book passenger assistance")
    args(assist_req, "reference", "kind")
    assist_req.add_argument("--passenger", required=True)
    assist_req.add_argument("--from-station", required=True)
    assist_req.add_argument("--to-station", required=True)
    assist_req.add_argument("--requested-on", required=True)
    assist_req.add_argument("--notes", default="")
    assist_show = station.add_parser("assist-show", help="show one assistance booking")
    args(assist_show, "reference")
    assist_confirm = station.add_parser("assist-confirm", help="confirm with staff")
    args(assist_confirm, "reference")
    assist_confirm.add_argument("--staff", required=True)
    named_leaves(
        station,
        ("assist-complete", "assist-cancel", "assist-no-show"),
        "an assistance booking",
    )
    assist_list = station.add_parser("assist-list", help="list assistance bookings")
    assist_list.add_argument("--date", default=None)
    station_status(assist_list)
    assist_day = station.add_parser("assist-day", help="station assistance day list")
    args(assist_day, "station", "date")
    assist_report = station.add_parser("assist-report", help="assistance by kind")
    range_args(assist_report)
    assist_pending = station.add_parser(
        "assist-pending", help="unconfirmed upcoming assistance"
    )
    on(assist_pending, required=True)
    assist_pending.add_argument("--within-days", type=int, default=7)
    assist_missed = station.add_parser("assist-missed", help="record missed assistance")
    args(assist_missed, "reference")
    assist_missed.add_argument("--reason", required=True)
    assist_comp = station.add_parser(
        "assist-compensation", help="pay or waive missed-assistance compensation"
    )
    args(assist_comp, "reference")
    assist_comp.add_argument("--outcome", required=True, help="paid or waived")
    assist_comp.add_argument("--note", default="")
    assist_sla = station.add_parser(
        "assist-sla", help="assistance lead time and fulfilment"
    )
    range_args(assist_sla)


def add_accessibility_commands(station: SubParsers) -> None:
    """Declare the station access-* commands: profiles, audits, outages."""
    profile_set = station.add_parser(
        "access-profile-set", help="set accessibility profile"
    )
    args(profile_set, "station")
    profile_set.add_argument("--route", required=True, help="full, partial or none")
    for flag in ("--tactile-paving", "--hearing-loops", "--accessible-toilets"):
        profile_set.add_argument(flag, action="store_true")
    profile_set.add_argument("--staffed-from", default=None, help="HH:MM")
    profile_set.add_argument("--staffed-to", default=None, help="HH:MM")
    profile_set.add_argument("--assistance-point", default="")
    profile_set.add_argument("--notes", default="")
    profile = station.add_parser("access-profile", help="station accessibility profile")
    args(profile, "station")
    on(profile)
    audit = station.add_parser(
        "access-audit-record", help="record an accessibility audit"
    )
    args(audit, "station")
    on(audit, required=True)
    audit.add_argument("--auditor", required=True)
    audit.add_argument("--outcome", required=True, help="pass, conditional or fail")
    audit.add_argument("--score", type=int, required=True)
    audit.add_argument("--findings", default="")
    audit.add_argument("--validity-days", type=int, default=365)
    audit_list = station.add_parser(
        "access-audit-list", help="list accessibility audits"
    )
    station_status(audit_list)
    audits_due = station.add_parser(
        "access-audits-due", help="audits expired or expiring"
    )
    on(audits_due, required=True)
    audits_due.add_argument("--within-days", type=int, default=90)
    outage_open = station.add_parser(
        "access-outage-open", help="open an accessibility outage"
    )
    args(outage_open, "station", "code")
    outage_open.add_argument("--cause", required=True)
    on(outage_open, required=True)
    outage_open.add_argument("--expected-restore", default=None)
    outage_open.add_argument("--note", default="")
    outage_restore = station.add_parser(
        "access-outage-restore", help="restore an outage"
    )
    args(outage_restore, "reference")
    on(outage_restore, required=True)
    outage_show = station.add_parser(
        "access-outage-show", help="outage and affected bookings"
    )
    args(outage_show, "reference")
    outage_list = station.add_parser(
        "access-outage-list", help="list accessibility outages"
    )
    station_status(outage_list)
    journey = station.add_parser("access-journey", help="step-free journey feasibility")
    args(journey, "origin", "destination", "date")
    journey.add_argument("--earliest", default=None, help="HH:MM")
    journey.add_argument("--min-connection", type=int, default=10)
    compliance = station.add_parser(
        "access-compliance", help="accessibility compliance"
    )
    on(compliance, required=True)
    station_option(compliance)
    compliance.add_argument("--service", default=None)
    compliance.add_argument("--date", default=None)


def add_retail_commands(station: SubParsers) -> None:
    """Declare the station retail-* commands: units, tenants, leases."""
    unit_add = station.add_parser("retail-unit-add", help="add a lettable retail unit")
    args(unit_add, "station", "code", "kind", "name")
    unit_add.add_argument("--area-sqm", type=int, required=True)
    unit_list = station.add_parser("retail-unit-list", help="list retail units")
    station_status(unit_list)
    unit_list.add_argument("--kind", default=None)
    unit_show = station.add_parser("retail-unit-show", help="show one retail unit")
    args(unit_show, "station", "code")
    unit_status = station.add_parser(
        "retail-unit-status", help="withdraw or return a retail unit"
    )
    args(unit_status, "station", "code")
    unit_status.add_argument("--status", required=True)
    unit_status.add_argument("--reason", default="")
    on(unit_status)
    tenant_add = station.add_parser(
        "retail-tenant-add", help="register a retail tenant"
    )
    args(tenant_add, "code", "name")
    tenant_add.add_argument("--contact", default="")
    tenant_add.add_argument(
        "--credit-limit", default=None, help="billing limit, e.g. 50000.00"
    )
    tenant_add.add_argument("--terms-days", type=int, default=14)
    tenant_list = station.add_parser("retail-tenant-list", help="list retail tenants")
    status(tenant_list)
    named_leaves(
        station,
        ("retail-tenant-show", "retail-tenant-suspend", "retail-tenant-reactivate"),
        "for a retail tenant",
        "code",
    )
    lease_create = station.add_parser(
        "retail-lease-create", help="let a unit to a tenant"
    )
    args(lease_create, "station", "unit", "tenant")
    range_args(lease_create, "starts_on", "ends_on")
    lease_create.add_argument(
        "--rent", required=True, help="monthly rent, e.g. 1200.00"
    )
    lease_create.add_argument("--escalation-percent", type=int, default=0)
    lease_create.add_argument(
        "--deposit", default=None, help="deposit held, e.g. 3600.00"
    )
    lease_create.add_argument("--break-on", default=None)
    lease_create.add_argument("--notice-days", type=int, default=90)
    lease_list = station.add_parser("retail-lease-list", help="list retail leases")
    station_option(lease_list)
    lease_list.add_argument("--tenant", default=None)
    status(lease_list)
    lease_show = station.add_parser(
        "retail-lease-show", help="lease, deposit and rent bills"
    )
    args(lease_show, "reference")
    lease_renew = station.add_parser("retail-lease-renew", help="renew a lease")
    args(lease_renew, "reference")
    lease_renew.add_argument("--to", dest="ends_on", required=True)
    lease_renew.add_argument("--from", dest="starts_on", default=None)
    lease_renew.add_argument("--rent", default=None, help="monthly rent, e.g. 1300.00")
    lease_renew.add_argument("--escalation-percent", type=int, default=None)
    lease_renew.add_argument("--deposit", default=None)
    lease_renew.add_argument("--break-on", default=None)
    lease_renew.add_argument("--notice-days", type=int, default=None)
    lease_term = station.add_parser(
        "retail-lease-terminate", help="terminate a lease at its break date"
    )
    args(lease_term, "reference")
    on(lease_term, required=True)
    lease_term.add_argument("--notice-on", required=True)
    lease_term.add_argument("--reason", required=True)
    lease_expire = station.add_parser("retail-lease-expire", help="mark a lease ended")
    args(lease_expire, "reference")
    on(lease_expire, required=True)
    rent_invoice = station.add_parser(
        "retail-rent-invoice", help="bill one month of rent"
    )
    args(rent_invoice, "reference")
    rent_invoice.add_argument("--period", required=True, help="rent month YYYY-MM")
    on(rent_invoice)
    deposit_apply = station.add_parser(
        "retail-deposit-apply", help="apply deposit against a rent invoice"
    )
    args(deposit_apply, "reference", "invoice")
    deposit_apply.add_argument("--amount", required=True)
    on(deposit_apply, required=True)
    deposit_apply.add_argument("--reason", default="deposit applied to rent arrears")
    deposit_return = station.add_parser(
        "retail-deposit-return", help="return held deposit"
    )
    args(deposit_return, "reference")
    deposit_return.add_argument("--amount", required=True)
    on(deposit_return, required=True)
    occupancy = station.add_parser("retail-occupancy", help="unit occupancy on a day")
    on(occupancy, required=True)
    station_option(occupancy)
    rent_roll = station.add_parser(
        "retail-rent-roll", help="live leases and monthly rent"
    )
    on(rent_roll, required=True)
    rent_roll.add_argument("--expiring-within-days", type=int, default=90)
    arrears = station.add_parser("retail-arrears", help="rent invoices past due")
    on(arrears, required=True)


def add_station_commands(commands: SubParsers) -> None:
    """Declare the station group, with its lost-property and assistance leaves."""
    station = group(commands, "station", "stations")
    add = station.add_parser("add", help="add a station")
    args(add, "code", "name")
    add.add_argument("--platforms", type=int, required=True)
    add.add_argument("--zone", type=int, default=1)
    add.add_argument("--step-free", action="store_true")
    add.add_argument("--opened-on", default=None)
    listing = station.add_parser("list", help="list stations")
    listing.add_argument("--zone", type=int, default=None)
    show = station.add_parser("show", help="show one station")
    show.add_argument("code")
    fadd = station.add_parser("facility-add", help="add a station facility")
    args(fadd, "station", "code")
    fadd.add_argument("--kind", required=True)
    fadd.add_argument("--name", required=True)
    fadd.add_argument("--capacity", type=int, default=0)
    fadd.add_argument("--step-free", action="store_true")
    fadd.add_argument("--opens", default=None, help="opening time HH:MM")
    fadd.add_argument("--closes", default=None, help="closing time HH:MM")
    fadd.add_argument("--inspection-days", type=int, default=90)
    fadd.add_argument("--inspected-on", default=None, help="last inspection YYYY-MM-DD")
    flist = station.add_parser("facility-list", help="list station facilities")
    station_status(flist)
    flist.add_argument("--kind", default=None)
    for name in ("facility-show", "facility-reopen", "facility-access"):
        sub = station.add_parser(name, help=f"{name} for a station facility")
        args(sub, "station", "code") if name != "facility-access" else sub.add_argument(
            "station"
        )
    fclose = station.add_parser(
        "facility-close", help="close a facility or send it to maintenance"
    )
    args(fclose, "station", "code")
    fclose.add_argument("--reason", required=True)
    fclose.add_argument("--status", default="closed", help="closed or maintenance")
    finspect = station.add_parser(
        "facility-inspect", help="record a facility inspection"
    )
    args(finspect, "station", "code")
    on(finspect, required=True)
    finspect.add_argument("--outcome", default="pass", help="pass or fail")
    finspect.add_argument("--interval-days", type=int, default=None)
    foverdue = station.add_parser(
        "facility-overdue", help="facilities past inspection due date"
    )
    on(foverdue, required=True)
    station.add_parser(
        "facility-report", help="facilities by kind and status, with access gaps"
    )
    add_retail_commands(station)
    add_lost_property_commands(station)
    add_assistance_commands(station)
    add_accessibility_commands(station)
    add_station_ops_commands(station)

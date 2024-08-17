"""Station command dispatch: facilities, accessibility, retail, lost
property, and station operations (staffing through scorecards)."""

from __future__ import annotations

import argparse
from typing import TypedDict

from railora import (
    accessibility,
    accessibility_reports,
    assistance,
    assistance_reports,
    facilities,
    lease_billing,
    lease_lifecycle,
    leases,
    lost_property,
    network,
    retail,
    retail_reports,
)
from railora import accessibility_outages as access_outages
from railora.cli_commands_station_ops import STATION_OPS_COMMANDS
from railora.cli_handlers import (
    Handler,
    amount_cents,
    call,
    clock_or_none,
    dicts,
    listed_kwargs,
    presented,
)
from railora.values import parse_money_cents


class LeaseTerms(TypedDict):
    """Shared create/renew lease options from parsed arguments."""

    escalation_percent: int
    deposit_cents: int
    break_on: str | None
    notice_days: int


def _lease_terms(a: argparse.Namespace) -> LeaseTerms:
    return {
        "escalation_percent": a.escalation_percent,
        "deposit_cents": parse_money_cents(a.deposit, field="deposit")
        if a.deposit
        else 0,
        "break_on": a.break_on,
        "notice_days": a.notice_days,
    }


def _assist_transition(status: str) -> Handler:
    return lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status=status
    ).to_dict()


def _tenant_status(status: str) -> Handler:
    return lambda a, s: retail.set_tenant_status(s, a.actor, a.code, status).to_dict()


STATION_COMMANDS: dict[str, Handler] = {
    "add": presented(
        network.add_station,
        "actor",
        "code",
        "name",
        platforms=None,
        zone=None,
        step_free=None,
        opened_on=None,
    ),
    "list": lambda a, s: dicts(network.list_stations(s, zone=a.zone)),
    "show": presented(network.get_station, "code"),
    "facility-add": lambda a, s: facilities.add_facility(
        s,
        a.actor,
        a.station,
        a.code,
        kind=a.kind,
        name=a.name,
        capacity=a.capacity,
        step_free=a.step_free,
        opens_min=clock_or_none(a.opens, field="opens"),
        closes_min=clock_or_none(a.closes, field="closes"),
        inspection_interval_days=a.inspection_days,
        last_inspected_on=a.inspected_on,
    ).to_dict(),
    "facility-list": lambda a, s: dicts(
        facilities.list_facilities(
            s, station_code=a.station, status=a.status, kind=a.kind
        )
    ),
    "facility-show": presented(facilities.get_facility, "station", "code"),
    "facility-close": presented(
        facilities.transition_facility,
        "actor",
        "station",
        "code",
        "status",
        reason=None,
    ),
    "facility-reopen": lambda a, s: facilities.transition_facility(
        s, a.actor, a.station, a.code, "open"
    ).to_dict(),
    "facility-inspect": presented(
        facilities.inspect_facility,
        "actor",
        "station",
        "code",
        on_date=None,
        outcome=None,
        interval_days=None,
    ),
    "facility-overdue": call(facilities.overdue_inspections, "on_date"),
    "facility-access": call(facilities.station_accessibility, "station"),
    "facility-report": call(facilities.facility_report),
    "lost-register": lambda a, s: lost_property.register_item(
        s,
        a.actor,
        a.category,
        a.description,
        found_at_station=a.station,
        found_on=a.found_on,
        service_code=a.service,
        estimated_value_cents=(
            parse_money_cents(a.value, field="value") if a.value else 0
        ),
    ).to_dict(),
    "lost-list": lambda a, s: dicts(
        lost_property.list_items(
            s, status=a.status, category=a.category, station=a.station
        )
    ),
    "lost-show": presented(lost_property.get_item, "reference"),
    "lost-claim": presented(
        lost_property.lodge_claim,
        "actor",
        "reference",
        claimant=None,
        proof=None,
        claimed_on=None,
    ),
    "lost-decide": presented(
        lost_property.decide_claim,
        "actor",
        "reference",
        approve=None,
        decided_on=None,
        identification=None,
        reason=None,
    ),
    "lost-dispose": presented(
        lost_property.dispose_item,
        "actor",
        "reference",
        disposed_on=None,
        method=None,
        witness=None,
    ),
    "lost-due": call(lost_property.retention_due, on_date=None),
    "lost-search": call(lost_property.search_items, category=None, station=None),
    "lost-report": call(lost_property.lost_property_report, "from_date", "to_date"),
    "assist-request": presented(
        assistance.request_assistance,
        "actor",
        "reference",
        "kind",
        passenger_name="passenger",
        from_station=None,
        to_station=None,
        requested_on=None,
        notes=None,
    ),
    "assist-show": presented(assistance.get_booking, "reference"),
    "assist-confirm": lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status="confirmed", staff=a.staff
    ).to_dict(),
    "assist-complete": _assist_transition("completed"),
    "assist-cancel": _assist_transition("cancelled"),
    "assist-no-show": _assist_transition("no_show"),
    "assist-missed": lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status="missed", reason=a.reason
    ).to_dict(),
    "assist-compensation": presented(
        assistance.settle_compensation, "actor", "reference", outcome=None, note=None
    ),
    "assist-sla": call(accessibility_reports.assistance_sla, "from_date", "to_date"),
    "assist-list": lambda a, s: dicts(
        assistance.list_bookings(
            s, service_date=a.date, station=a.station, status=a.status
        )
    ),
    "assist-day": call(assistance.station_day_list, "station", "date"),
    "assist-report": call(assistance_reports.assistance_report, "from_date", "to_date"),
    "assist-pending": call(
        assistance_reports.upcoming_unconfirmed, on_date=None, within_days=None
    ),
    "access-profile-set": lambda a, s: accessibility.set_profile(
        s,
        a.actor,
        a.station,
        step_free_route=a.route,
        tactile_paving=a.tactile_paving,
        hearing_loops=a.hearing_loops,
        accessible_toilets=a.accessible_toilets,
        staffed_from_min=clock_or_none(a.staffed_from, field="staffed-from"),
        staffed_to_min=clock_or_none(a.staffed_to, field="staffed-to"),
        assistance_point=a.assistance_point,
        notes=a.notes,
    ).to_dict(),
    "access-profile": call(
        accessibility_reports.station_profile, "station", on_date=None
    ),
    "access-audit-record": presented(
        accessibility.record_audit,
        "actor",
        "station",
        audited_on="on_date",
        auditor=None,
        outcome=None,
        score=None,
        findings=None,
        validity_days=None,
    ),
    "access-audit-list": listed_kwargs(
        accessibility.list_audits, station_code="station", status=None
    ),
    "access-audits-due": call(accessibility.audits_due, "on_date", within_days=None),
    "access-outage-open": call(
        access_outages.open_outage,
        "actor",
        "station",
        "code",
        cause=None,
        started_on="on_date",
        expected_restore_on="expected_restore",
        note=None,
    ),
    "access-outage-restore": call(
        access_outages.restore_outage, "actor", "reference", restored_on="on_date"
    ),
    "access-outage-show": call(access_outages.outage_detail, "reference"),
    "access-outage-list": listed_kwargs(
        access_outages.list_outages, station_code="station", status=None
    ),
    "access-journey": lambda a, s: accessibility_reports.step_free_journey(
        s,
        a.origin,
        a.destination,
        a.date,
        earliest_min=clock_or_none(a.earliest, field="earliest") or 0,
        min_connection_min=a.min_connection,
    ),
    "access-compliance": call(
        accessibility_reports.compliance_report,
        "on_date",
        station_code="station",
        service_code="service",
        service_date="date",
    ),
    "retail-unit-add": presented(
        retail.add_unit, "actor", "station", "code", "kind", "name", area_sqm=None
    ),
    "retail-unit-list": listed_kwargs(
        retail.list_units, station_code="station", status=None, kind=None
    ),
    "retail-unit-show": presented(retail.get_unit, "station", "code"),
    "retail-unit-status": presented(
        retail.transition_unit,
        "actor",
        "station",
        "code",
        "status",
        reason=None,
        on_date=None,
    ),
    "retail-tenant-add": lambda a, s: retail.add_tenant(
        s,
        a.actor,
        a.code,
        a.name,
        contact=a.contact,
        credit_limit_cents=(
            parse_money_cents(a.credit_limit, field="credit-limit")
            if a.credit_limit
            else retail.DEFAULT_CREDIT_LIMIT_CENTS
        ),
        terms_days=a.terms_days,
    ).to_dict(),
    "retail-tenant-list": listed_kwargs(retail.list_tenants, status=None),
    "retail-tenant-show": call(retail.tenant_billing, "code"),
    "retail-tenant-suspend": _tenant_status("suspended"),
    "retail-tenant-reactivate": _tenant_status("active"),
    "retail-lease-create": lambda a, s: leases.create_lease(
        s,
        a.actor,
        a.station,
        a.unit,
        a.tenant,
        starts_on=a.starts_on,
        ends_on=a.ends_on,
        rent_cents_monthly=parse_money_cents(a.rent, field="rent"),
        **_lease_terms(a),
    ).to_dict(),
    "retail-lease-list": listed_kwargs(
        leases.list_leases, station_code="station", tenant_code="tenant", status=None
    ),
    "retail-lease-show": call(lease_billing.lease_detail, "reference"),
    "retail-lease-renew": lambda a, s: lease_lifecycle.renew_lease(
        s,
        a.actor,
        a.reference,
        ends_on=a.ends_on,
        starts_on=a.starts_on,
        rent_cents_monthly=parse_money_cents(a.rent, field="rent") if a.rent else None,
        **_lease_terms(a),
    ).to_dict(),
    "retail-lease-terminate": presented(
        lease_lifecycle.terminate_lease,
        "actor",
        "reference",
        on_date=None,
        notice_on=None,
        reason=None,
    ),
    "retail-lease-expire": presented(
        lease_lifecycle.expire_lease, "actor", "reference", on_date=None
    ),
    "retail-rent-invoice": presented(
        lease_billing.invoice_rent,
        "actor",
        "reference",
        period=None,
        issued_on="on_date",
    ),
    "retail-deposit-apply": lambda a, s: lease_billing.apply_deposit(
        s,
        a.actor,
        a.reference,
        a.invoice,
        **amount_cents(a),
        on_date=a.on_date,
        reason=a.reason,
    ).to_dict(),
    "retail-deposit-return": lambda a, s: lease_billing.return_deposit(
        s,
        a.actor,
        a.reference,
        **amount_cents(a),
        on_date=a.on_date,
    ).to_dict(),
    "retail-occupancy": call(
        retail_reports.occupancy_report, "on_date", station_code="station"
    ),
    "retail-rent-roll": call(
        retail_reports.rent_roll, "on_date", expiring_within_days=None
    ),
    "retail-arrears": call(retail_reports.arrears_report, "on_date"),
    **STATION_OPS_COMMANDS,
}

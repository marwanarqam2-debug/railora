"""Station command dispatch: facilities, retail leases, lost property."""

from __future__ import annotations

from railora import (
    assistance,
    facilities,
    lease_billing,
    leases,
    lost_property,
    network,
    retail,
    retail_reports,
)
from railora.cli_handlers import Handler, amount_cents, dicts, listed
from railora.values import parse_clock, parse_money_cents


def _lease_terms(a: object) -> dict[str, object]:
    """Shared create/renew lease options from parsed arguments."""
    return {
        "escalation_percent": a.escalation_percent,  # type: ignore[attr-defined]
        "deposit_cents": (
            parse_money_cents(a.deposit, field="deposit") if a.deposit else 0  # type: ignore[attr-defined]
        ),
        "break_on": a.break_on,  # type: ignore[attr-defined]
        "notice_days": a.notice_days,  # type: ignore[attr-defined]
    }


STATION_COMMANDS: dict[str, Handler] = {
    "add": lambda a, s: network.add_station(
        s,
        a.actor,
        a.code,
        a.name,
        platforms=a.platforms,
        zone=a.zone,
        step_free=a.step_free,
        opened_on=a.opened_on,
    ).to_dict(),
    "list": lambda a, s: dicts(network.list_stations(s, zone=a.zone)),
    "show": lambda a, s: network.get_station(s, a.code).to_dict(),
    "facility-add": lambda a, s: facilities.add_facility(
        s,
        a.actor,
        a.station,
        a.code,
        kind=a.kind,
        name=a.name,
        capacity=a.capacity,
        step_free=a.step_free,
        opens_min=parse_clock(a.opens, field="opens") if a.opens else None,
        closes_min=parse_clock(a.closes, field="closes") if a.closes else None,
        inspection_interval_days=a.inspection_days,
        last_inspected_on=a.inspected_on,
    ).to_dict(),
    "facility-list": lambda a, s: dicts(
        facilities.list_facilities(s, station_code=a.station, status=a.status, kind=a.kind)
    ),
    "facility-show": lambda a, s: facilities.get_facility(s, a.station, a.code).to_dict(),
    "facility-close": lambda a, s: facilities.transition_facility(
        s, a.actor, a.station, a.code, a.status, reason=a.reason
    ).to_dict(),
    "facility-reopen": lambda a, s: facilities.transition_facility(
        s, a.actor, a.station, a.code, "open"
    ).to_dict(),
    "facility-inspect": lambda a, s: facilities.inspect_facility(
        s,
        a.actor,
        a.station,
        a.code,
        on_date=a.on_date,
        outcome=a.outcome,
        interval_days=a.interval_days,
    ).to_dict(),
    "facility-overdue": lambda a, s: facilities.overdue_inspections(s, a.on_date),
    "facility-access": lambda a, s: facilities.station_accessibility(s, a.station),
    "facility-report": lambda _a, s: facilities.facility_report(s),
    "lost-register": lambda a, s: lost_property.register_item(
        s,
        a.actor,
        a.category,
        a.description,
        found_at_station=a.station,
        found_on=a.found_on,
        service_code=a.service,
        estimated_value_cents=(parse_money_cents(a.value, field="value") if a.value else 0),
    ).to_dict(),
    "lost-list": lambda a, s: dicts(
        lost_property.list_items(s, status=a.status, category=a.category, station=a.station)
    ),
    "lost-show": lambda a, s: lost_property.get_item(s, a.reference).to_dict(),
    "lost-claim": lambda a, s: lost_property.lodge_claim(
        s,
        a.actor,
        a.reference,
        claimant=a.claimant,
        proof=a.proof,
        claimed_on=a.claimed_on,
    ).to_dict(),
    "lost-decide": lambda a, s: lost_property.decide_claim(
        s,
        a.actor,
        a.reference,
        approve=a.approve,
        decided_on=a.decided_on,
        identification=a.identification,
        reason=a.reason,
    ).to_dict(),
    "lost-dispose": lambda a, s: lost_property.dispose_item(
        s,
        a.actor,
        a.reference,
        disposed_on=a.disposed_on,
        method=a.method,
        witness=a.witness,
    ).to_dict(),
    "lost-due": lambda a, s: lost_property.retention_due(s, on_date=a.on_date),
    "lost-search": lambda a, s: lost_property.search_items(
        s, category=a.category, station=a.station
    ),
    "lost-report": lambda a, s: lost_property.lost_property_report(s, a.from_date, a.to_date),
    "assist-request": lambda a, s: assistance.request_assistance(
        s,
        a.actor,
        a.reference,
        a.kind,
        passenger_name=a.passenger,
        from_station=a.from_station,
        to_station=a.to_station,
        requested_on=a.requested_on,
        notes=a.notes,
    ).to_dict(),
    "assist-show": lambda a, s: assistance.get_booking(s, a.reference).to_dict(),
    "assist-confirm": lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status="confirmed", staff=a.staff
    ).to_dict(),
    "assist-complete": lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status="completed"
    ).to_dict(),
    "assist-cancel": lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status="cancelled"
    ).to_dict(),
    "assist-no-show": lambda a, s: assistance.transition_booking(
        s, a.actor, a.reference, status="no_show"
    ).to_dict(),
    "assist-list": lambda a, s: dicts(
        assistance.list_bookings(s, service_date=a.date, station=a.station, status=a.status)
    ),
    "assist-day": lambda a, s: assistance.station_day_list(s, a.station, a.date),
    "assist-report": lambda a, s: assistance.assistance_report(s, a.from_date, a.to_date),
    "assist-pending": lambda a, s: assistance.upcoming_unconfirmed(
        s, on_date=a.on_date, within_days=a.within_days
    ),
    "retail-unit-add": lambda a, s: retail.add_unit(
        s, a.actor, a.station, a.code, a.kind, a.name, area_sqm=a.area_sqm
    ).to_dict(),
    "retail-unit-list": listed(
        lambda a, s: retail.list_units(s, station_code=a.station, status=a.status, kind=a.kind)
    ),
    "retail-unit-show": lambda a, s: retail.get_unit(s, a.station, a.code).to_dict(),
    "retail-unit-status": lambda a, s: retail.transition_unit(
        s, a.actor, a.station, a.code, a.status, reason=a.reason, on_date=a.on_date
    ).to_dict(),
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
    "retail-tenant-list": listed(lambda a, s: retail.list_tenants(s, status=a.status)),
    "retail-tenant-show": lambda a, s: retail.tenant_billing(s, a.code),
    "retail-tenant-suspend": lambda a, s: retail.set_tenant_status(
        s, a.actor, a.code, "suspended"
    ).to_dict(),
    "retail-tenant-reactivate": lambda a, s: retail.set_tenant_status(
        s, a.actor, a.code, "active"
    ).to_dict(),
    "retail-lease-create": lambda a, s: leases.create_lease(
        s,
        a.actor,
        a.station,
        a.unit,
        a.tenant,
        starts_on=a.starts_on,
        ends_on=a.ends_on,
        rent_cents_monthly=parse_money_cents(a.rent, field="rent"),
        **_lease_terms(a),  # type: ignore[arg-type]
    ).to_dict(),
    "retail-lease-list": listed(
        lambda a, s: leases.list_leases(
            s, station_code=a.station, tenant_code=a.tenant, status=a.status
        )
    ),
    "retail-lease-show": lambda a, s: lease_billing.lease_detail(s, a.reference),
    "retail-lease-renew": lambda a, s: leases.renew_lease(
        s,
        a.actor,
        a.reference,
        ends_on=a.ends_on,
        starts_on=a.starts_on,
        rent_cents_monthly=parse_money_cents(a.rent, field="rent") if a.rent else None,
        **_lease_terms(a),  # type: ignore[arg-type]
    ).to_dict(),
    "retail-lease-terminate": lambda a, s: leases.terminate_lease(
        s, a.actor, a.reference, on_date=a.on_date, notice_on=a.notice_on, reason=a.reason
    ).to_dict(),
    "retail-lease-expire": lambda a, s: leases.expire_lease(
        s, a.actor, a.reference, on_date=a.on_date
    ).to_dict(),
    "retail-rent-invoice": lambda a, s: lease_billing.invoice_rent(
        s, a.actor, a.reference, period=a.period, issued_on=a.on_date
    ).to_dict(),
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
    "retail-occupancy": lambda a, s: retail_reports.occupancy_report(
        s, a.on_date, station_code=a.station
    ),
    "retail-rent-roll": lambda a, s: retail_reports.rent_roll(
        s, a.on_date, expiring_within_days=a.expiring_within_days
    ),
    "retail-arrears": lambda a, s: retail_reports.arrears_report(s, a.on_date),
}

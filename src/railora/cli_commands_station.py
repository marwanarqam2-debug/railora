"""Station command dispatch: facilities, lost property, assistance."""

from __future__ import annotations

from railora import assistance, facilities, lost_property, network
from railora.cli_handlers import Handler, dicts
from railora.values import parse_clock, parse_money_cents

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
}

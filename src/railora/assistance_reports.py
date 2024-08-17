"""Assistance reporting, split from :mod:`railora.assistance`.

Bookings and their lifecycle live with the ticket; the range report
-- kind/status groups, lead-time buckets, fulfilment over settled
bookings and missed-assistance compensation due, paid and waived --
and the upcoming-unconfirmed board are read-only views over them.
One computation serves the plain report and the accessibility SLA
report, so the two can never disagree.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from railora import assistance, values
from railora.store import Store


def _lead_bucket(lead_days: int) -> str:
    if lead_days <= 0:
        return "same_day"
    if lead_days == 1:
        return "one_day"
    return "two_to_six_days" if lead_days < 7 else "week_plus"


def assistance_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Kind/status groups plus the SLA view: lead time and fulfilment.

    One computation serves the plain report and the SLA report, so the
    two can never disagree. Fulfilment is completed over settled
    bookings (completed, missed, passenger no-show); lead time is
    service date minus requested date, cancelled bookings excluded;
    missed-assistance compensation is stated due, paid and waived.
    """
    range_start, range_end = values.parse_date_range(from_date, to_date)
    bookings = [
        booking
        for booking in assistance.list_bookings(store)
        if range_start.isoformat() <= booking.service_date <= range_end.isoformat()
    ]
    groups = Counter((booking.kind, booking.status) for booking in bookings)
    statuses = Counter(booking.status for booking in bookings)
    leads = [
        (
            date.fromisoformat(booking.service_date)
            - date.fromisoformat(booking.requested_on)
        ).days
        for booking in bookings
        if booking.status != "cancelled"
    ]
    buckets = Counter(_lead_bucket(lead) for lead in leads)
    settled = statuses["completed"] + statuses["missed"] + statuses["no_show"]
    by_station: dict[str, Counter[str]] = {}
    for booking in bookings:
        by_station.setdefault(booking.from_station, Counter())[booking.status] += 1
    money = {
        status: sum(
            booking.compensation_cents
            for booking in bookings
            if booking.compensation_status == status
        )
        for status in ("due", "paid", "waived")
    }
    live_total = sum(
        count for status, count in statuses.items() if status != "cancelled"
    )
    return {
        **values.range_entry(range_start, range_end),
        "groups": [
            {"kind": kind, "status": status, "count": count}
            for (kind, status), count in sorted(groups.items())
        ],
        "bookings": len(bookings),
        "by_status": dict(sorted(statuses.items())),
        "completed": statuses["completed"],
        "missed": statuses["missed"],
        "unconfirmed": statuses["requested"],
        "completion_rate_percent": (
            round(100 * statuses["completed"] / live_total, 1) if live_total else 0.0
        ),
        "fulfilment_percent": (
            round(100 * statuses["completed"] / settled, 1) if settled else 0.0
        ),
        "lead_time_buckets": {
            bucket: buckets[bucket]
            for bucket in ("same_day", "one_day", "two_to_six_days", "week_plus")
        },
        "booked_in_advance_percent": (
            round(100 * sum(1 for lead in leads if lead >= 1) / len(leads), 1)
            if leads
            else 0.0
        ),
        "compensation_due_cents": money["due"],
        "compensation_paid_cents": money["paid"],
        "compensation_waived_cents": money["waived"],
        "by_station": [
            {"station": station, **dict(sorted(counts.items()))}
            for station, counts in sorted(by_station.items())
        ],
        "partial": bool(statuses["requested"] or statuses["missed"] or money["due"]),
    }


def upcoming_unconfirmed(
    store: Store, *, on_date: str, within_days: int = 7
) -> values.Report:
    pending_from = values.parse_date(on_date, field="on date")
    horizon_days = values.require_int_range(
        within_days, field="within_days", minimum=0, maximum=90
    )
    pending = [
        booking
        for booking in assistance.list_bookings(store, status="requested")
        if pending_from.isoformat()
        <= booking.service_date
        <= date.fromordinal(pending_from.toordinal() + horizon_days).isoformat()
    ]
    return {
        "on_date": pending_from.isoformat(),
        "within_days": horizon_days,
        "pending": [booking.to_dict() for booking in pending],
        "count": len(pending),
        "partial": bool(pending),
    }

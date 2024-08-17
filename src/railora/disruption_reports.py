"""Disruption reporting: detail, impact, compensation exposure, ranges.

Read-only views over :mod:`railora.disruptions` and its alterations.
Compensation eligibility is a hook, not a second claims system: it
prices what the existing delay ladder would owe tickets on cancelled
or retimed services, so control can see the exposure while the event
is still live; filing still happens per incident and ticket.
"""

from __future__ import annotations

from railora import (
    compensation,
    disruption_alterations,
    disruption_notices,
    disruptions,
    network,
    records,
    tickets,
    timetable,
    values,
)
from railora.errors import ValidationError
from railora.store import Store


def disruption_detail(store: Store, reference: str) -> values.Report:
    """One disruption with every alteration and notice attached to it."""
    detailed = disruptions.get_disruption(store, reference)
    return {
        **detailed.to_dict(),
        "alterations": [
            alteration.to_dict()
            for alteration in disruption_alterations.list_alterations(
                store, disruption_reference=detailed.reference
            )
        ],
        "notices": [
            notice.to_dict()
            for notice in disruption_notices.list_notices(store, detailed.reference)
        ],
        "partial": detailed.live,
    }


def disruption_summary(store: Store, reference: str) -> values.Report:
    """Duration, services touched and alteration mix for one event."""
    summarised = disruptions.get_disruption(store, reference)
    summary_alterations = disruption_alterations.list_alterations(
        store, disruption_reference=summarised.reference
    )
    by_kind: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for counted in summary_alterations:
        by_kind[counted.kind] = by_kind.get(counted.kind, 0) + 1
        by_status[counted.status] = by_status.get(counted.status, 0) + 1
    cancellations = sum(
        1
        for counted in summary_alterations
        if counted.kind == "cancel" and counted.status == "applied"
    )
    summary_notices = disruption_notices.list_notices(store, summarised.reference)
    return {
        "reference": summarised.reference,
        "cause": summarised.cause,
        "severity": summarised.severity,
        "status": summarised.status,
        "declared_on": summarised.declared_on,
        "duration_min": summarised.duration_min,
        "expected_end": (
            values.format_clock(summarised.expected_end_min)
            if summarised.expected_end_min is not None
            else None
        ),
        "services_affected": len(
            {
                (counted.service_code, counted.service_date)
                for counted in summary_alterations
            }
        ),
        "alterations_by_kind": by_kind,
        "alterations_by_status": by_status,
        "cancellations": cancellations,
        "notices_issued": sum(
            1 for notice in summary_notices if notice.status == "issued"
        ),
        "partial": summarised.live,
    }


def affected_services(
    store: Store, reference: str, *, on_date: str | None = None
) -> values.Report:
    """Published services touching the location on one date (default: declared)."""
    scoped = disruptions.get_disruption(store, reference)
    scoped_day = (
        values.parse_date(on_date, field="on date").isoformat()
        if on_date
        else scoped.declared_on
    )
    scoped_sections = network.sections_by_pair(store)
    already_altered = {
        (alteration.service_code, alteration.service_date)
        for alteration in disruption_alterations.list_alterations(store)
        if alteration.status in ("planned", "applied")
    }
    touching: list[values.Report] = []
    for candidate in timetable.list_services(
        store, service_date=scoped_day, status="published"
    ):
        if not disruptions.service_affected(scoped, candidate, scoped_sections):
            continue
        touching.append(
            {
                **candidate.identity_fields(),
                "kind": candidate.kind,
                "origin": candidate.origin,
                "destination": candidate.destination,
                "departs": (
                    values.format_clock(candidate.stops[0].start_min)
                    if candidate.stops
                    else None
                ),
                "already_altered": (candidate.code, candidate.service_date)
                in already_altered,
            }
        )
    return {
        "reference": scoped.reference,
        "date": scoped_day,
        "services": touching,
        "count": len(touching),
        "partial": scoped.live,
    }


def _alteration_percent(alteration: disruption_alterations.Alteration) -> int:
    """Ladder percent an alteration implies: cancellation pays in full."""
    if alteration.kind == "cancel":
        return 100
    if alteration.kind == "retime":
        return compensation.compensation_percent(alteration.delay_min)
    return 0


def compensation_eligibility(store: Store, reference: str) -> values.Report:
    """Tickets the delay ladder would pay for, priced but not filed."""
    priced_parent = disruptions.get_disruption(store, reference)
    eligible_rows: list[values.Report] = []
    exposure_cents = 0
    for priced_alteration in disruption_alterations.list_alterations(
        store, disruption_reference=priced_parent.reference
    ):
        if priced_alteration.status == "withdrawn":
            continue
        percent = _alteration_percent(priced_alteration)
        if not percent:
            continue
        altered_service = timetable.get_service(
            store, priced_alteration.service_code, priced_alteration.service_date
        )
        for held_ticket in tickets.list_tickets(store, altered_service):
            if held_ticket.status not in ("sold", "used"):
                continue
            owed_cents = values.percent_of(held_ticket.net_paid_cents, percent)
            exposure_cents += owed_cents
            eligible_rows.append(
                {
                    "ticket": held_ticket.reference,
                    "service": held_ticket.service_code,
                    "date": held_ticket.service_date,
                    "alteration": priced_alteration.kind,
                    "percent": percent,
                    "amount_cents": owed_cents,
                    "amount": values.format_money(owed_cents),
                }
            )
    return {
        "reference": priced_parent.reference,
        "eligible": eligible_rows,
        "tickets": len(eligible_rows),
        "exposure_cents": exposure_cents,
        "exposure": values.format_money(exposure_cents),
        "partial": priced_parent.live,
    }


def station_notices(store: Store, station: str, *, on_date: str) -> values.Report:
    """Live passenger notices relevant to one station on one date."""
    board_station = network.require_station_code(store, station)
    board_day = values.parse_date(on_date, field="on date").isoformat()
    board_rows = store.fetchall(
        "SELECT n.reference AS reference, n.channel AS channel, n.message AS message, "
        "n.issued_on AS issued_on, n.issued_min AS issued_min, "
        "d.reference AS disruption, d.title AS title, d.severity AS severity "
        "FROM disruption_notices n JOIN disruptions d ON d.id = n.disruption_id "
        "LEFT JOIN sections s ON s.id = d.section_id "
        "WHERE n.status = 'issued' AND d.status IN ('declared', 'active') "
        "AND n.issued_on <= ? AND d.declared_on <= ? "
        "AND (n.station_code = ? OR d.station_code = ? OR s.from_code = ? OR s.to_code = ?) "
        "ORDER BY n.issued_on, n.issued_min, n.reference",
        records.nullable_params(board_day, board_station, board_station),
    )
    board_notices = [
        {
            "reference": str(row["reference"]),
            "disruption": str(row["disruption"]),
            "title": str(row["title"]),
            "severity": str(row["severity"]),
            "channel": str(row["channel"]),
            "message": str(row["message"]),
            "issued_on": str(row["issued_on"]),
            "issued_at": values.format_clock(int(row["issued_min"])),
        }
        for row in board_rows
    ]
    return {
        "station": board_station,
        "date": board_day,
        "notices": board_notices,
        "count": len(board_notices),
        "partial": bool(board_notices),
    }


def disruption_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Declared disruptions in a range, by cause/severity/status."""
    report_start, report_end = values.parse_date_range(from_date, to_date)
    if (report_end - report_start).days > 366:
        raise ValidationError("disruption report range must be at most 366 days")
    range_bounds = (report_start.isoformat(), report_end.isoformat())
    range_rows = store.fetchall(
        "SELECT cause, severity, status, COUNT(*) AS n FROM disruptions "
        "WHERE declared_on >= ? AND declared_on <= ? "
        "GROUP BY cause, severity, status ORDER BY cause, severity, status",
        range_bounds,
    )
    groups = [
        {
            "cause": str(row["cause"]),
            "severity": str(row["severity"]),
            "status": str(row["status"]),
            "disruptions": int(row["n"]),
        }
        for row in range_rows
    ]
    resolved = [
        event
        for event in disruptions.list_disruptions(store)
        if report_start.isoformat() <= event.declared_on <= report_end.isoformat()
        and event.duration_min is not None
    ]
    total_duration = sum(event.duration_min or 0 for event in resolved)
    alteration_rows = store.fetchall(
        "SELECT alt.kind AS kind, COUNT(*) AS n FROM disruption_alterations alt "
        "JOIN disruptions dis ON dis.id = alt.disruption_id "
        "WHERE dis.declared_on >= ? AND dis.declared_on <= ? AND alt.status <> 'withdrawn' "
        "GROUP BY alt.kind ORDER BY alt.kind",
        range_bounds,
    )
    return {
        **values.range_entry(report_start, report_end),
        "groups": groups,
        "disruptions": sum(records.as_int(group["disruptions"]) for group in groups),
        "resolved": len(resolved),
        "total_duration_min": total_duration,
        "mean_duration_min": round(total_duration / len(resolved), 1)
        if resolved
        else None,
        "alterations_by_kind": {
            str(row["kind"]): int(row["n"]) for row in alteration_rows
        },
        "cancellations": sum(
            int(row["n"]) for row in alteration_rows if str(row["kind"]) == "cancel"
        ),
        "partial": any(
            group["status"] in disruptions.LIVE_DISRUPTION_STATUSES for group in groups
        ),
    }

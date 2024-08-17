"""Running reports: planned against actual, and delay over a range.

Split from :mod:`railora.running` (which owns the register and
its corrections) because judging the facts is a different
concern from recording them: one service's events side by side,
and a range's delay by reason, source and worst service. Live
records only throughout -- a superseded first report must not
count twice.
"""

from __future__ import annotations

from railora import records, running, timetable, values
from railora.store import Store


def service_running(
    store: Store, service_code: str, service_date: str
) -> values.Report:
    """Planned against actual for every stop event of one service."""
    service = timetable.get_service(store, service_code, service_date)
    actuals = {
        (record.stop_seq, record.event_kind): record
        for record in running.live_records(store, service)
    }
    events: list[values.Report] = []
    for stop in service.stops:
        for kind, planned in (
            ("arrival", stop.arrival_min),
            ("departure", stop.departure_min),
        ):
            if planned is None:
                continue
            record = actuals.get((stop.seq, kind))
            events.append(
                {
                    "seq": stop.seq,
                    "station": stop.station_code,
                    "event": kind,
                    "planned": values.format_clock(planned),
                    "actual": (
                        values.format_clock(record.actual_min)
                        if record is not None
                        else None
                    ),
                    "delay_min": record.delay_min if record is not None else None,
                    "reason": record.reason if record is not None else None,
                    "reference": record.reference if record is not None else None,
                }
            )
    delays = [record.delay_min for record in actuals.values()]
    return service.entry(
        status=service.status,
        reported_events=len(delays),
        planned_events=len(events),
        max_delay_min=max(delays) if delays else None,
        mean_delay_min=values.mean_or_none(sum(delays), len(delays)),
        late_events=sum(1 for delay in delays if delay >= running.LATE_THRESHOLD_MIN),
        events=events,
    )


@values.range_report
def delay_report(store: Store, first: str, last: str) -> values.Report:
    """Delay over a range: totals, reasons, sources, worst services.

    Live records only -- a superseded first report must not count
    twice -- judged by the service date the train ran on.
    """
    rows = store.fetchall(
        "SELECT r.delay_min AS delay, r.reason AS reason, r.source AS source, "
        "s.code AS service, s.service_date AS date FROM running_records r "
        "JOIN services s ON s.id = r.service_id "
        "WHERE r.status = 'live' AND s.service_date BETWEEN ? AND ?",
        (first, last),
    )
    delays = [int(row["delay"]) for row in rows]
    by_reason: dict[str, list[int]] = {}
    by_source: dict[str, int] = {}
    by_service: dict[tuple[str, str], list[int]] = {}
    for row in rows:
        by_reason.setdefault(str(row["reason"]), []).append(int(row["delay"]))
        by_source[str(row["source"])] = by_source.get(str(row["source"]), 0) + 1
        by_service.setdefault((str(row["service"]), str(row["date"])), []).append(
            int(row["delay"])
        )
    worst = sorted(
        (
            {
                "service": code,
                "date": day,
                "events": len(service_delays),
                "max_delay_min": max(service_delays),
                "mean_delay_min": values.mean_or_none(
                    sum(service_delays), len(service_delays)
                ),
            }
            for (code, day), service_delays in by_service.items()
        ),
        key=lambda entry: (-int(entry["max_delay_min"]), str(entry["service"])),  # type: ignore[arg-type]
    )[:10]
    late = sum(1 for delay in delays if delay >= running.LATE_THRESHOLD_MIN)
    return {
        "records": len(delays),
        "services": len(by_service),
        "late_records": late,
        "late_percent": values.ratio_percent(late, len(delays)),
        "mean_delay_min": values.mean_or_none(sum(delays), len(delays)),
        "max_delay_min": max(delays) if delays else None,
        "early_records": sum(1 for delay in delays if delay < 0),
        "by_reason": [
            {
                "reason": reason,
                "records": len(reason_delays),
                "delay_min": sum(reason_delays),
                "mean_delay_min": values.mean_or_none(
                    sum(reason_delays), len(reason_delays)
                ),
            }
            for reason, reason_delays in sorted(
                by_reason.items(), key=lambda item: (-sum(item[1]), item[0])
            )
        ],
        "by_source": records.ranked_counter(by_source, key="source"),
        "worst_services": worst,
    }

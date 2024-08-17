"""Punctuality measures judged from running records.

The timetable is the promise and the live running record is the
fact; this module is where the two are turned into the numbers a
performance regime is held to. The headline measure follows the
public performance measure shape: a train counts when its final
arrival is recorded, it is right-time when it arrives no later
than planned, and it meets a PPM-style threshold when it arrives
within that many minutes of plan. Cancellations are counted from
the service register itself -- a cancelled train has no arrival to
measure, and excluding it from the denominator of the arrival
measures while stating it beside them is the honest presentation:
a railway cannot improve its punctuality by cancelling its late
trains without the cancellation rate saying so.

Coverage is stated everywhere a measure is: measured final
arrivals over trains that ran. A PPM figure over half the trains
is a different claim from one over all of them, and the report
refuses to let the two look alike. Draft services never count --
they were never promised to anyone -- and superseded running
records never count, because a corrected fact replaces the first
report rather than voting alongside it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import values
from railora.punctuality_scope import _COUNTED_STATUSES
from railora.punctuality_scope import (
    DEFAULT_PPM_THRESHOLD_MIN as DEFAULT_PPM_THRESHOLD_MIN,
)
from railora.punctuality_scope import SCOPE_KINDS as SCOPE_KINDS
from railora.punctuality_scope import SERVICE_KINDS as SERVICE_KINDS
from railora.punctuality_scope import THRESHOLDS_MIN as THRESHOLDS_MIN
from railora.punctuality_scope import Scope as Scope
from railora.punctuality_scope import ScopedRecord as ScopedRecord
from railora.punctuality_scope import checked_scope as checked_scope
from railora.punctuality_scope import mean_tenths as mean_tenths
from railora.punctuality_scope import percent_tenths as percent_tenths
from railora.punctuality_scope import percentile as percentile
from railora.punctuality_scope import scope_of as scope_of
from railora.punctuality_scope import tenths_percent as tenths_percent
from railora.store import Store


@dataclass(frozen=True)
class _Train:
    """One counted service with the facts measures judge."""

    service_id: int
    code: str
    date: str
    kind: str
    status: str
    origin: str | None
    destination: str | None
    stations: tuple[str, ...]
    final_delay: int | None
    origin_delay: int | None
    origin_planned_min: int | None
    event_delays: tuple[int, ...]
    station_arrivals: tuple[tuple[str, int], ...]

    @property
    def route(self) -> str | None:
        if self.origin is None or self.destination is None:
            return None
        return f"{self.origin}-{self.destination}"

    @property
    def weekday(self) -> str:
        """Weekday name of the service date, for pattern breakdowns."""
        return values.parse_date(self.date).strftime("%A")

    @property
    def time_band(self) -> str | None:
        """Origin-departure band: peaks judge differently from midday."""
        if self.origin_planned_min is None:
            return None
        minute = self.origin_planned_min % 1440
        if minute < 360:
            return "early"
        if minute < 570:
            return "morning_peak"
        if minute < 960:
            return "midday"
        if minute < 1170:
            return "evening_peak"
        return "evening"

    @property
    def cancelled(self) -> bool:
        return self.status == "cancelled"

    def in_scope(self, scope: Scope) -> bool:
        if scope.kind == "network":
            return True
        if scope.kind == "route":
            return self.route == scope.code
        if scope.kind == "station":
            return scope.code in self.stations
        return self.kind == scope.code


def _trains(store: Store, first: str, last: str) -> list[_Train]:
    """Counted services in a range with their live running facts."""
    services = store.fetchall(
        "SELECT id, code, service_date, kind, status FROM services "
        "WHERE service_date BETWEEN ? AND ? AND status IN (?, ?, ?) "
        "ORDER BY service_date, code",
        (first, last, *_COUNTED_STATUSES),
    )
    if not services:
        return []
    stops: dict[int, list[tuple[int, str, int | None, int | None]]] = {}
    for row in store.fetchall(
        "SELECT st.service_id AS sid, st.seq AS seq, st.station_code AS station, "
        "st.arrival_min AS arr, st.departure_min AS dep FROM stops st "
        "JOIN services s ON s.id = st.service_id "
        "WHERE s.service_date BETWEEN ? AND ? ORDER BY st.service_id, st.seq",
        (first, last),
    ):
        stops.setdefault(int(row["sid"]), []).append(
            (int(row["seq"]), str(row["station"]), row["arr"], row["dep"])
        )
    records: dict[int, list[tuple[int, str, str, int]]] = {}
    for row in store.fetchall(
        "SELECT r.service_id AS sid, r.stop_seq AS seq, r.station_code AS station, "
        "r.event_kind AS kind, r.delay_min AS delay FROM running_records r "
        "JOIN services s ON s.id = r.service_id "
        "WHERE r.status = 'live' AND s.service_date BETWEEN ? AND ?",
        (first, last),
    ):
        records.setdefault(int(row["sid"]), []).append(
            (int(row["seq"]), str(row["station"]), str(row["kind"]), int(row["delay"]))
        )
    trains: list[_Train] = []
    for service in services:
        sid = int(service["id"])
        service_stops = stops.get(sid, [])
        live = records.get(sid, [])
        by_event = {(seq, kind): delay for seq, _st, kind, delay in live}
        arrival_seqs = [seq for seq, _st, arr, _dep in service_stops if arr is not None]
        departure_seqs = [
            seq for seq, _st, _arr, dep in service_stops if dep is not None
        ]
        trains.append(
            _Train(
                service_id=sid,
                code=str(service["code"]),
                date=str(service["service_date"]),
                kind=str(service["kind"]),
                status=str(service["status"]),
                origin=service_stops[0][1] if service_stops else None,
                destination=service_stops[-1][1] if service_stops else None,
                stations=tuple(station for _seq, station, _a, _d in service_stops),
                final_delay=(
                    by_event.get((max(arrival_seqs), "arrival"))
                    if arrival_seqs
                    else None
                ),
                origin_delay=(
                    by_event.get((min(departure_seqs), "departure"))
                    if departure_seqs
                    else None
                ),
                origin_planned_min=(
                    next(
                        dep
                        for seq, _st, _arr, dep in service_stops
                        if seq == min(departure_seqs)
                    )
                    if departure_seqs
                    else None
                ),
                event_delays=tuple(delay for _seq, _st, _kind, delay in live),
                station_arrivals=tuple(
                    (station, delay)
                    for _seq, station, kind, delay in live
                    if kind == "arrival"
                ),
            )
        )
    return trains


def _delay_table(delays: list[int], ppm_threshold_min: int) -> values.Report:
    """The threshold table and distribution for one delay list."""
    measured = len(delays)
    right_time = sum(1 for delay in delays if delay <= 0)
    within_ppm = sum(1 for delay in delays if delay <= ppm_threshold_min)
    return {
        "measured": measured,
        "right_time": right_time,
        "right_time_percent": tenths_percent(percent_tenths(right_time, measured)),
        "ppm_threshold_min": ppm_threshold_min,
        "within_ppm": within_ppm,
        "ppm_percent": tenths_percent(percent_tenths(within_ppm, measured)),
        "mean_delay_min": (
            None if measured == 0 else (mean_tenths(sum(delays), measured) or 0) / 10
        ),
        "median_delay_min": percentile(delays, 50),
        "p90_delay_min": percentile(delays, 90),
        "max_delay_min": max(delays) if delays else None,
        "total_delay_min": sum(delays),
        "early": sum(1 for delay in delays if delay < 0),
        "thresholds": [
            {
                "within_min": threshold,
                "trains": sum(1 for delay in delays if delay <= threshold),
                "percent": tenths_percent(
                    percent_tenths(
                        sum(1 for delay in delays if delay <= threshold), measured
                    )
                ),
            }
            for threshold in THRESHOLDS_MIN
        ],
    }


def _summarise(trains: list[_Train], ppm_threshold_min: int) -> values.Report:
    """Headline measures for one set of trains."""
    ran = [train for train in trains if not train.cancelled]
    cancelled = len(trains) - len(ran)
    final = [train.final_delay for train in ran if train.final_delay is not None]
    origin = [train.origin_delay for train in ran if train.origin_delay is not None]
    events = [delay for train in ran for delay in train.event_delays]
    return {
        "services": len(trains),
        "ran": len(ran),
        "cancelled": cancelled,
        "cancellation_percent": tenths_percent(percent_tenths(cancelled, len(trains))),
        "measured_final_arrivals": len(final),
        "coverage_percent": tenths_percent(percent_tenths(len(final), len(ran))),
        "final_arrival": _delay_table(final, ppm_threshold_min),
        "origin_departure": _delay_table(origin, ppm_threshold_min),
        "all_events": _delay_table(events, ppm_threshold_min),
    }


def _breakdown(
    trains: list[_Train], key: str, label: object, ppm_threshold_min: int
) -> list[values.Report]:
    """Headline measures per group, worst PPM first where judged."""
    groups: dict[str, list[_Train]] = {}
    for train in trains:
        name = label(train)  # type: ignore[operator]
        if name is not None:
            groups.setdefault(str(name), []).append(train)
    rows: list[values.Report] = []
    for name, members in groups.items():
        summary = _summarise(members, ppm_threshold_min)
        final = final_table(summary)
        rows.append(
            {
                key: name,
                "services": summary["services"],
                "cancelled": summary["cancelled"],
                "cancellation_percent": summary["cancellation_percent"],
                "measured_final_arrivals": summary["measured_final_arrivals"],
                "coverage_percent": summary["coverage_percent"],
                "right_time_percent": final["right_time_percent"],
                "ppm_percent": final["ppm_percent"],
                "mean_delay_min": final["mean_delay_min"],
                "max_delay_min": final["max_delay_min"],
            }
        )
    rows.sort(
        key=lambda row: (
            row["ppm_percent"] is None,
            row["ppm_percent"] if isinstance(row["ppm_percent"], float) else 0.0,
            str(row[key]),
        )
    )
    return rows


_WEEKDAY_ORDER = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
_BAND_ORDER = ("early", "morning_peak", "midday", "evening_peak", "evening")


def _ordered_breakdown(
    trains: list[_Train],
    key: str,
    label: object,
    order: tuple[str, ...],
    ppm_threshold_min: int,
) -> list[values.Report]:
    """Breakdown rows in calendar/band order, not worst-first.

    Route and station breakdowns sort worst PPM first because the
    reader hunts problems; weekday and time-band rows keep their
    natural order because the reader hunts patterns, and a pattern
    scrambled by severity is no pattern at all. Groups with no
    trains are omitted rather than stated as measured zeroes.
    """
    rows = _breakdown(trains, key, label, ppm_threshold_min)
    rows.sort(key=lambda row: order.index(str(row[key])))
    return rows


def _weekday_breakdown(
    trains: list[_Train], ppm_threshold_min: int
) -> list[values.Report]:
    """Final-arrival measures per weekday, Monday first."""
    return _ordered_breakdown(
        trains, "weekday", lambda t: t.weekday, _WEEKDAY_ORDER, ppm_threshold_min
    )


def _band_breakdown(
    trains: list[_Train], ppm_threshold_min: int
) -> list[values.Report]:
    """Final-arrival measures per origin-departure time band."""
    return _ordered_breakdown(
        trains, "time_band", lambda t: t.time_band, _BAND_ORDER, ppm_threshold_min
    )


def measure(
    store: Store,
    from_date: str,
    to_date: str,
    scope: Scope | None = None,
    *,
    ppm_threshold_min: int = DEFAULT_PPM_THRESHOLD_MIN,
) -> values.Report:
    """Punctuality over a range and scope, with breakdowns.

    The headline judges final arrivals; origin departures and all
    recorded events ride along because a train that leaves late
    and recovers is a different operational story from one that
    leaves on time and loses minutes en route.
    """
    first, last = values.year_range_text(from_date, to_date)
    threshold = values.int_range(ppm_threshold_min, "ppm_threshold_min", 1, 60)
    chosen = scope or Scope()
    trains = [train for train in _trains(store, first, last) if train.in_scope(chosen)]
    station_delays: dict[str, list[int]] = {}
    for train in trains:
        if train.cancelled:
            continue
        for station, delay in train.station_arrivals:
            station_delays.setdefault(station, []).append(delay)
    by_station = [
        {
            "station": station,
            "arrivals": len(delays),
            "right_time_percent": tenths_percent(
                percent_tenths(sum(1 for d in delays if d <= 0), len(delays))
            ),
            "ppm_percent": tenths_percent(
                percent_tenths(sum(1 for d in delays if d <= threshold), len(delays))
            ),
            "mean_delay_min": (mean_tenths(sum(delays), len(delays)) or 0) / 10,
            "max_delay_min": max(delays),
        }
        for station, delays in station_delays.items()
    ]
    by_station.sort(key=lambda row: (row["ppm_percent"] or 0.0, str(row["station"])))
    worst = sorted(
        (
            {
                "service": train.code,
                "date": train.date,
                "route": train.route,
                "final_delay_min": train.final_delay,
                "origin_delay_min": train.origin_delay,
            }
            for train in trains
            if train.final_delay is not None
        ),
        key=lambda row: (-_int(row["final_delay_min"]), str(row["service"])),
    )[:10]
    return {
        **range_scope_fields(first, last, chosen),
        **_summarise(trains, threshold),
        "by_route": _breakdown(trains, "route", lambda t: t.route, threshold),
        "by_service_kind": _breakdown(trains, "kind", lambda t: t.kind, threshold),
        "by_day": _breakdown(trains, "date", lambda t: t.date, threshold),
        "by_weekday": _weekday_breakdown(trains, threshold),
        "by_time_band": _band_breakdown(trains, threshold),
        "by_station": by_station,
        "worst_final_arrivals": worst,
        "cancelled_services": [
            {"service": train.code, "date": train.date, "route": train.route}
            for train in trains
            if train.cancelled
        ][:50],
    }


def _int(value: object) -> int:
    """A report count as an int, zero where absent."""
    return value if isinstance(value, int) else 0


def headline_tenths(summary: values.Report) -> dict[str, int | None]:
    """Headline measures as exact tenths, for regimes and packs.

    Reports present decimals; registers store tenths. Converting
    here, once, keeps a regime verdict and a frozen pack from
    rounding the same measure two ways.
    """
    final = final_table(summary)
    services = _int(summary["services"])
    cancelled = _int(summary["cancelled"])
    measured = _int(final["measured"])
    return {
        "right_time_tenths": percent_tenths(_int(final["right_time"]), measured),
        "ppm_tenths": percent_tenths(_int(final["within_ppm"]), measured),
        "cancellation_tenths": percent_tenths(cancelled, services),
        "mean_delay_tenths": mean_tenths(_int(final["total_delay_min"]), measured),
        "coverage_tenths": percent_tenths(
            _int(summary["measured_final_arrivals"]),
            _int(summary["ran"]),
        ),
    }


#: Headline measure name to its exact-tenths key in headline_tenths.
MEASURE_TENTHS_KEYS = {
    "right_time": "right_time_tenths",
    "ppm": "ppm_tenths",
    "cancellations": "cancellation_tenths",
    "mean_delay": "mean_delay_tenths",
}


def measure_tenths(summary: values.Report, measure: str) -> int | None:
    """One named headline measure in exact tenths, or None."""
    return headline_tenths(summary)[MEASURE_TENTHS_KEYS[measure]]


def final_table(summary: values.Report) -> values.Report:
    """The final-arrival table inside a measure summary."""
    final = summary["final_arrival"]
    return final if isinstance(final, dict) else {}


def range_scope_fields(
    first: date | str, last: date | str, scope: Scope
) -> values.Report:
    """Range and scope envelope every scoped report carries."""
    return {**values.range_fields(first, last), **scope.entry()}


def count_of(value: object) -> int:
    """A report count as an int, zero where it is not one."""
    return value if isinstance(value, int) else 0

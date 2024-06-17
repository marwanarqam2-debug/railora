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
from railora.errors import ValidationError
from railora.store import Store

SCOPE_KINDS = ("network", "route", "station", "service_kind")
SERVICE_KINDS = ("passenger", "freight", "empty")
#: Delay thresholds every measure table states, minutes late.
THRESHOLDS_MIN = (0, 1, 3, 5, 10, 15, 30, 60)
DEFAULT_PPM_THRESHOLD_MIN = 5
#: Statuses that were promised to passengers or freight customers.
_COUNTED_STATUSES = ("published", "completed", "cancelled")


@dataclass(frozen=True)
class Scope:
    """The slice of the network a measure or regime judges.

    ``network`` carries no code; ``route`` carries
    ``ORIGIN-DESTINATION`` station codes; ``station`` one station
    code; ``service_kind`` one of the service kinds. Stating the
    scope as a value keeps regimes, plans, packs and measures
    addressing the same slice in the same words.
    """

    kind: str = "network"
    code: str | None = None

    @property
    def label(self) -> str:
        return self.kind if self.code is None else f"{self.kind}:{self.code}"

    def entry(self) -> values.Report:
        return {"scope_kind": self.kind, "scope_code": self.code, "scope": self.label}


def checked_scope(store: Store, kind: str, code: str | None) -> Scope:
    """Validate a scope against the registers it names."""
    wanted = values.require_choice(kind, SCOPE_KINDS, field="scope_kind")
    if wanted == "network":
        if code:
            raise ValidationError("a network scope carries no code", code="performance_scope_code")
        return Scope(wanted, None)
    if not code:
        raise ValidationError(f"a {wanted} scope needs a code", code="performance_scope_code")
    if wanted == "service_kind":
        return Scope(wanted, values.require_choice(code, SERVICE_KINDS, field="scope_code"))
    if wanted == "station":
        station = values.require_code(code, field="scope_code")
        _require_station(store, station)
        return Scope(wanted, station)
    parts = code.strip().upper().split("-")
    if len(parts) != 2 or parts[0] == parts[1]:
        raise ValidationError(
            f"a route scope is ORIGIN-DESTINATION, got {code!r}",
            code="performance_route_scope",
        )
    origin, destination = (values.require_code(part, field="scope_code") for part in parts)
    _require_station(store, origin)
    _require_station(store, destination)
    return Scope(wanted, f"{origin}-{destination}")


def _require_station(store: Store, code: str) -> None:
    if store.fetchone("SELECT code FROM stations WHERE code = ?", (code,)) is None:
        raise ValidationError(f"station {code} does not exist", code="performance_no_station")


def scope_of(kind: str, code: str | None) -> Scope:
    """A scope read back from a register row, already validated."""
    return Scope(kind, code)


class ScopedRecord:
    """Scope access for register rows carrying scope_kind/scope_code.

    Regimes, plans and packs each store the scope pair; reading it
    back as a Scope value is stated once here so the three
    registers cannot drift in how they name their slice.
    """

    scope_kind: str
    scope_code: str | None

    @property
    def scope(self) -> Scope:
        return scope_of(self.scope_kind, self.scope_code)


def percent_tenths(part: int, whole: int) -> int | None:
    """A share in tenths of a percent, rounded half up, or None."""
    if whole <= 0:
        return None
    return (part * 1000 * 2 + whole) // (2 * whole)


def tenths_percent(tenths: int | None) -> float | None:
    """Tenths of a percent as the decimal a report presents."""
    return None if tenths is None else tenths / 10


def mean_tenths(total: int, count: int) -> int | None:
    """A mean in tenths of its unit, rounded half away from zero."""
    if count <= 0:
        return None
    scaled = total * 10
    quotient, remainder = divmod(abs(scaled), count)
    if remainder * 2 >= count:
        quotient += 1
    return quotient if scaled >= 0 else -quotient


def percentile(delays: list[int], percent: int) -> int | None:
    """Nearest-rank percentile of a delay list, or None when empty."""
    if not delays:
        return None
    ordered = sorted(delays)
    rank = max(1, (percent * len(ordered) + 99) // 100)
    return ordered[min(rank, len(ordered)) - 1]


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
        departure_seqs = [seq for seq, _st, _arr, dep in service_stops if dep is not None]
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
                    by_event.get((max(arrival_seqs), "arrival")) if arrival_seqs else None
                ),
                origin_delay=(
                    by_event.get((min(departure_seqs), "departure")) if departure_seqs else None
                ),
                origin_planned_min=(
                    next(dep for seq, _st, _arr, dep in service_stops if seq == min(departure_seqs))
                    if departure_seqs
                    else None
                ),
                event_delays=tuple(delay for _seq, _st, _kind, delay in live),
                station_arrivals=tuple(
                    (station, delay) for _seq, station, kind, delay in live if kind == "arrival"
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
                    percent_tenths(sum(1 for delay in delays if delay <= threshold), measured)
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


def _weekday_breakdown(trains: list[_Train], ppm_threshold_min: int) -> list[values.Report]:
    """Final-arrival measures per weekday, Monday first."""
    return _ordered_breakdown(
        trains, "weekday", lambda t: t.weekday, _WEEKDAY_ORDER, ppm_threshold_min
    )


def _band_breakdown(trains: list[_Train], ppm_threshold_min: int) -> list[values.Report]:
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


def range_scope_fields(first: date | str, last: date | str, scope: Scope) -> values.Report:
    """Range and scope envelope every scoped report carries."""
    return {**values.range_fields(first, last), **scope.entry()}


def count_of(value: object) -> int:
    """A report count as an int, zero where it is not one."""
    return value if isinstance(value, int) else 0

"""Service patterns: reusable weekday timetables that generate services.

A pattern is the standing timetable for one service code: its kind,
the weekdays it runs, a validity window and an ordered stop list with
the same structural rules as a draft service (connected sections,
increasing times, running time at the speed limit, real platforms).
Generation materialises draft services for matching dates inside the
validity window, skipping dates that already have the service, so it
is safe to re-run after extending the window. Generated services are
ordinary drafts: publishing, crewing and stock assignment stay
explicit per-date decisions. Deactivating a pattern stops generation
without touching services already created.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from railora import records, timetable, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

PATTERN_STATUSES = ("active", "inactive")


@dataclass(frozen=True)
class ServicePattern(records.Record):
    code: str
    kind: str
    weekdays: str
    valid_from: str
    valid_to: str
    status: str
    stops: tuple[timetable.Stop, ...] = ()

    @property
    def weekday_set(self) -> tuple[int, ...]:
        return tuple(int(day) for day in self.weekdays.split(",") if day != "")

    presentation_drop = ("stops",)

    def presentation_extra(self) -> dict[str, object]:
        return {
            "weekday_list": list(self.weekday_set),
            "stops": [stop.to_dict() for stop in self.stops],
        }


_stop_from_row = records.row_factory(timetable.Stop)


def _pattern_from_row(store: Store, row: sqlite3.Row) -> ServicePattern:
    stops = store.query(
        "SELECT seq, station_code, arrival_min, departure_min, platform "
        "FROM pattern_stops WHERE pattern_code = ? ORDER BY seq",
        (row["code"],),
        _stop_from_row,
    )
    return ServicePattern(
        code=row["code"],
        kind=row["kind"],
        weekdays=row["weekdays"],
        valid_from=row["valid_from"],
        valid_to=row["valid_to"],
        status=row["status"],
        stops=tuple(stops),
    )


def get_pattern(store: Store, code: str) -> ServicePattern:
    wanted = values.require_code(code, field="pattern code")
    row = store.fetchone("SELECT * FROM service_patterns WHERE code = ?", (wanted,))
    if row is None:
        raise ConflictError(f"service pattern {wanted} not found", code="pattern_not_found")
    return _pattern_from_row(store, row)


def _normalise_weekdays(weekdays: list[int] | tuple[int, ...]) -> str:
    if not weekdays:
        raise ValidationError("a pattern needs at least one weekday")
    chosen = sorted(
        {values.require_int_range(day, field="weekday", minimum=0, maximum=6) for day in weekdays}
    )
    return ",".join(str(day) for day in chosen)


def create_pattern(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str = "passenger",
    weekdays: list[int] | tuple[int, ...],
    valid_from: str,
    valid_to: str,
) -> ServicePattern:
    """Create an active pattern with no stops yet."""
    pattern_code = values.require_code(code, field="pattern code")
    service_kind = values.require_choice(kind, timetable.SERVICE_KINDS, field="kind")
    days = _normalise_weekdays(weekdays)
    start, end = values.parse_date_range(valid_from, valid_to, max_days=1096)
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM service_patterns WHERE code = ?", (pattern_code,)):
            raise ConflictError(
                f"service pattern {pattern_code} already exists", code="pattern_exists"
            )
        store.execute(
            "INSERT INTO service_patterns(code, kind, weekdays, valid_from, valid_to, "
            "status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                pattern_code,
                service_kind,
                days,
                start.isoformat(),
                end.isoformat(),
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "service.pattern_create", "service_pattern", pattern_code, days)
    return get_pattern(store, pattern_code)


def add_pattern_stop(
    store: Store,
    actor: str | None,
    code: str,
    station_code: str,
    *,
    arrival_min: int | None = None,
    departure_min: int | None = None,
    platform: int = 1,
) -> ServicePattern:
    """Append a stop, enforcing the draft-service structural rules."""
    with store.mutation(actor) as who:
        pattern = get_pattern(store, code)
        station, platform_number = timetable.validate_next_stop(
            store,
            pattern.stops[-1] if pattern.stops else None,
            station_code,
            arrival_min=arrival_min,
            departure_min=departure_min,
            platform=platform,
        )
        seq = len(pattern.stops) + 1
        store.execute(
            "INSERT INTO pattern_stops(pattern_code, seq, station_code, arrival_min, "
            "departure_min, platform) VALUES (?, ?, ?, ?, ?, ?)",
            (pattern.code, seq, station.code, arrival_min, departure_min, platform_number),
        )
        store.audit(
            who,
            "service.pattern_stop",
            "service_pattern",
            pattern.code,
            f"{seq}:{station.code}",
        )
    return get_pattern(store, code)


def set_pattern_status(store: Store, actor: str | None, code: str, status: str) -> ServicePattern:
    wanted = values.require_choice(status, PATTERN_STATUSES, field="status")
    with store.mutation(actor) as who:
        toggled = get_pattern(store, code)
        if toggled.status == wanted:
            raise StateError(
                f"pattern {toggled.code} is already {wanted}", code="pattern_status_unchanged"
            )
        store.execute(
            "UPDATE service_patterns SET status = ? WHERE code = ?", (wanted, toggled.code)
        )
        store.audit(who, f"service.pattern_{wanted}", "service_pattern", toggled.code, wanted)
    return get_pattern(store, code)


def list_patterns(store: Store, *, status: str | None = None) -> list[ServicePattern]:
    wanted = values.require_choice(status, PATTERN_STATUSES, field="status") if status else None
    rows = store.fetchall(
        "SELECT * FROM service_patterns WHERE (? IS NULL OR status = ?) ORDER BY code",
        (wanted, wanted),
    )
    return [_pattern_from_row(store, row) for row in rows]


def _matching_dates(pattern: ServicePattern, start: date, end: date) -> list[date]:
    days: list[date] = []
    day = start
    while day <= end:
        if day.weekday() in pattern.weekday_set:
            days.append(day)
        day += timedelta(days=1)
    return days


def _stop_kwargs(stop: timetable.Stop) -> dict[str, int | None]:
    return {
        "arrival_min": stop.arrival_min,
        "departure_min": stop.departure_min,
        "platform": stop.platform,
    }


def generate_services(
    store: Store, actor: str | None, code: str, from_date: str, to_date: str
) -> dict[str, object]:
    """Materialise draft services for matching dates, skipping existing."""
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    generating = get_pattern(store, code)
    if generating.status != "active":
        raise StateError(f"pattern {generating.code} is inactive", code="pattern_inactive")
    if len(generating.stops) < 2:
        raise ConflictError(
            f"pattern {generating.code} needs at least two stops to generate",
            code="pattern_incomplete",
        )
    window_start = max(start, date.fromisoformat(generating.valid_from))
    window_end = min(end, date.fromisoformat(generating.valid_to))
    created: list[str] = []
    skipped: list[str] = []
    for day in _matching_dates(generating, window_start, window_end):
        existing = store.fetchone(
            "SELECT id FROM services WHERE code = ? AND service_date = ?",
            (generating.code, day.isoformat()),
        )
        if existing is not None:
            skipped.append(day.isoformat())
        else:
            timetable.create_service(
                store, actor, generating.code, day.isoformat(), kind=generating.kind
            )
            for stop in generating.stops:
                timetable.add_stop(
                    store,
                    actor,
                    generating.code,
                    day.isoformat(),
                    stop.station_code,
                    arrival_min=stop.arrival_min,
                    departure_min=stop.departure_min,
                    platform=stop.platform,
                )
            created.append(day.isoformat())
    return {
        "pattern": generating.code,
        **values.range_fields(start, end),
        "created": created,
        "created_count": len(created),
        "skipped_existing": skipped,
        "partial": bool(skipped),
    }


def pattern_coverage(store: Store, code: str) -> dict[str, object]:
    """Generated services for a pattern inside its validity, by status."""
    covered = get_pattern(store, code)
    rows = store.fetchall(
        "SELECT status, COUNT(*) AS services FROM services WHERE code = ? "
        "AND service_date BETWEEN ? AND ? GROUP BY status ORDER BY status",
        (covered.code, covered.valid_from, covered.valid_to),
    )
    by_status = {str(row["status"]): int(row["services"]) for row in rows}
    expected = len(
        _matching_dates(
            covered, date.fromisoformat(covered.valid_from), date.fromisoformat(covered.valid_to)
        )
    )
    generated = sum(by_status.values())
    return {
        "pattern": covered.code,
        "valid_from": covered.valid_from,
        "valid_to": covered.valid_to,
        "expected_dates": expected,
        "generated": generated,
        "missing_dates": max(expected - generated, 0),
        "by_status": by_status,
        "partial": generated < expected,
    }


def clone_pattern(
    store: Store,
    actor: str | None,
    source_code: str,
    new_code: str,
    *,
    valid_from: str,
    valid_to: str,
) -> ServicePattern:
    """Copy a pattern's kind, weekdays and stops under a new code.

    The clone starts active with its own validity window, so a seasonal
    variant can diverge from the original without rewriting history.
    """
    source = get_pattern(store, source_code)
    clone = create_pattern(
        store,
        actor,
        new_code,
        kind=source.kind,
        weekdays=list(source.weekday_set),
        valid_from=valid_from,
        valid_to=valid_to,
    )
    for stop in source.stops:
        add_pattern_stop(
            store,
            actor,
            clone.code,
            stop.station_code,
            **_stop_kwargs(stop),  # type: ignore[arg-type]
        )
    return get_pattern(store, clone.code)

"""Copying and repeating timetabled services.

Split from :mod:`railora.timetable` at the duplication seam: building
and validating one service lives there, while cloning it onto another
date or across a weekday range -- reporting dates that already exist
as skipped rather than failing the whole range -- lives here.
"""

from __future__ import annotations

from datetime import timedelta

from railora import timetable
from railora.errors import ConflictError, ValidationError
from railora.store import Store
from railora.timetable import Service
from railora.values import parse_date


def copy_service(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    new_code: str,
    new_date: str,
) -> Service:
    """Copy a service and its stops as a new draft on another date."""
    with store.mutation(actor):
        source = timetable.get_service(store, code, service_date)
        created = timetable.create_service(store, actor, new_code, new_date, kind=source.kind)
        for stop in source.stops:
            timetable.add_stop(
                store,
                actor,
                created.code,
                created.service_date,
                stop.station_code,
                arrival_min=stop.arrival_min,
                departure_min=stop.departure_min,
                platform=stop.platform,
            )
    return timetable.get_service(store, new_code, new_date)


def repeat_service(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    *,
    start_date: str,
    end_date: str,
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6),
) -> dict[str, object]:
    """Copy a service onto every matching weekday in a date range.

    Dates where the service already exists are reported as skipped and the
    result is marked partial, rather than failing the whole range or
    silently pretending every date was created.
    """
    start = parse_date(start_date, field="start date")
    end = parse_date(end_date, field="end date")
    if end < start:
        raise ValidationError("end date must not be before start date")
    if (end - start).days > 366:
        raise ValidationError("repeat range must be at most 366 days")
    if not weekdays or any(day < 0 or day > 6 for day in weekdays):
        raise ValidationError("weekdays must be numbers 0 (Monday) to 6 (Sunday)")
    created: list[str] = []
    skipped: list[str] = []
    with store.mutation(actor):
        source = timetable.get_service(store, code, service_date)
        current = start
        while current <= end:
            if current.weekday() in weekdays:
                day = current.isoformat()
                try:
                    with store.savepoint("repeat_one"):
                        copy_service(
                            store,
                            actor,
                            source.code,
                            source.service_date,
                            source.code,
                            day,
                        )
                    created.append(day)
                except ConflictError:
                    skipped.append(day)
            current += timedelta(days=1)
    return {
        "service": code,
        "created": created,
        "skipped_existing": skipped,
        "partial": bool(skipped),
    }

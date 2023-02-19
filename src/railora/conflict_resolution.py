"""Timetable conflict diagnosis: what clashes, how hard, what it strains.

Detection lives in :mod:`railora.scheduling`; this module explains a
clash. A diagnosis names every conflict with its shared minutes and
severity, the platform capacity the day strains and the crew, stock
and sold tickets a change would disturb. The publication gate mirrors
publishing itself, optionally strictly (drafts count too), and the
recurring report groups a service code's dated instances by clash
shape so a pattern that collides every time it runs stands out from
one bad day. Pricing the ways out lives in
:mod:`railora.conflict_proposals`.
"""

from __future__ import annotations

from collections import Counter

from railora import crew, network, scheduling, stock, timetable, values
from railora.store import Store

_SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}


def _knock_on(
    store: Store, service: timetable.Service, conflicts: list[dict[str, object]]
) -> list[dict[str, object]]:
    """Crew, stock and sold tickets a change to the clash would disturb."""
    affected = [service.code]
    for conflict in conflicts:
        other = conflict.get("with_service")
        if isinstance(other, str) and other not in affected:
            affected.append(other)
    entries: list[dict[str, object]] = []
    for code in affected:
        dated = timetable.get_service(store, code, service.service_date)
        sold = store.scalar_int(
            "SELECT COUNT(*) AS total FROM tickets WHERE service_id = ? AND status = 'sold'",
            (dated.id,),
            "total",
        )
        rostered = [member.code for member in crew.roster_for(store, dated)]
        units = [unit.code for unit in stock.formation(store, dated)]
        if rostered or units or sold:
            entries.append(
                {
                    "service": code,
                    "crew": rostered,
                    "stock": units,
                    "tickets_sold": sold,
                    "warning": (
                        f"changing {code} disturbs {len(rostered)} crew, "
                        f"{len(units)} units and {sold} sold tickets"
                    ),
                }
            )
    return entries


def summarise(conflicts: list[dict[str, object]]) -> dict[str, object]:
    by_kind = Counter(str(conflict["kind"]) for conflict in conflicts)
    by_severity = Counter(str(conflict["severity"]) for conflict in conflicts)
    return {
        "conflict_count": len(conflicts),
        "by_kind": dict(sorted(by_kind.items())),
        "by_severity": dict(sorted(by_severity.items())),
        "worst_severity": (
            max(by_severity, key=lambda name: _SEVERITY_RANK[name]) if by_severity else None
        ),
        "total_overlap_minutes": sum(int(str(c["overlap_minutes"])) for c in conflicts),
    }


def envelope(
    service: timetable.Service, conflicts: list[dict[str, object]], *, include_drafts: bool
) -> dict[str, object]:
    """Identity, draft scope and clash summary every report carries."""
    return {
        **service.summary_fields(),
        "include_drafts": include_drafts,
        **summarise(conflicts),
    }


def diagnose_service(
    store: Store, code: str, service_date: str, *, include_drafts: bool = False
) -> dict[str, object]:
    """Every conflict around one service, measured and explained."""
    service = timetable.get_service(store, code, service_date)
    conflicts = scheduling.find_conflicts(store, service, include_drafts=include_drafts)
    return {
        **envelope(service, conflicts, include_drafts=include_drafts),
        "conflicts": conflicts,
        "knock_on": _knock_on(store, service, conflicts),
        "conflict_free": not conflicts,
        "partial": bool(conflicts),
    }


def _platform_pressure(store: Store, services: list[timetable.Service]) -> list[dict[str, object]]:
    """Peak simultaneous platform demand per station against capacity."""
    events: dict[str, list[tuple[int, int]]] = {}
    for service in services:
        for stop in service.stops:
            span = (stop.start_min, stop.end_min + scheduling.PLATFORM_BUFFER_MIN)
            events.setdefault(stop.station_code, []).append(span)
    pressure = []
    for station_code in sorted(events):
        station = network.get_station(store, station_code)
        peak = 0
        for start, _end in events[station_code]:
            peak = max(peak, sum(1 for a, b in events[station_code] if a <= start < b))
        pressure.append(
            {
                "station": station_code,
                "platforms": station.platforms,
                "peak_demand": peak,
                "over_capacity": peak > station.platforms,
            }
        )
    return pressure


def diagnose_day(
    store: Store, service_date: str, *, include_drafts: bool = True
) -> dict[str, object]:
    """The whole day's clashes, each pair counted once, with capacity."""
    day = values.parse_date(service_date, field="service date").isoformat()
    wanted = ("published", "draft") if include_drafts else ("published",)
    services = [
        service
        for service in timetable.list_services(store, service_date=day)
        if service.status in wanted
    ]
    seen: set[tuple[object, ...]] = set()
    conflicts: list[dict[str, object]] = []
    for service in services:
        for conflict in scheduling.find_conflicts(store, service, include_drafts=include_drafts):
            pair = tuple(sorted((service.code, str(conflict.get("with_service", "")))))
            key = (
                conflict["kind"],
                pair,
                conflict.get("station", conflict.get("section_id")),
                conflict.get("possession_id"),
            )
            if key not in seen:
                seen.add(key)
                conflicts.append({"service": service.code, **conflict})
    pressure = _platform_pressure(store, services)
    return {
        "date": day,
        "include_drafts": include_drafts,
        "services_examined": len(services),
        **summarise(conflicts),
        "conflicts": conflicts,
        "platform_pressure": pressure,
        "stations_over_capacity": sum(1 for row in pressure if row["over_capacity"]),
        "partial": bool(conflicts),
    }


def publication_gate(
    store: Store, code: str, service_date: str, *, strict: bool = False
) -> dict[str, object]:
    """Whether a service may publish conflict-free, optionally strictly.

    The plain gate mirrors publishing itself: published services and
    approved possessions block. The strict gate also counts draft
    services still being planned around it and reports the crew, stock
    and tickets a late change would disturb as warnings.
    """
    service = timetable.get_service(store, code, service_date)
    blockers: list[str] = []
    if len(service.stops) < 2:
        blockers.append("needs at least an origin and a destination stop")
    else:
        if service.stops[0].departure_min is None:
            blockers.append("first stop has no departure")
        if service.stops[-1].arrival_min is None:
            blockers.append("last stop has no arrival")
    conflicts = scheduling.find_conflicts(store, service, include_drafts=strict)
    blockers.extend(str(conflict["detail"]) for conflict in conflicts)
    warnings = (
        [str(entry["warning"]) for entry in _knock_on(store, service, conflicts)] if strict else []
    )
    return {
        **service.summary_fields(),
        "strict": strict,
        "publishable": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        **summarise(conflicts),
        "partial": bool(blockers),
    }


def recurring_conflicts(store: Store, code: str, from_date: str, to_date: str) -> dict[str, object]:
    """Conflicts repeating across a service code's dated instances.

    Pattern-generated services share a code across dates, so grouping
    their diagnoses by clash shape separates a one-off bad day from a
    pattern that collides every time it runs.
    """
    wanted = values.require_code(code, field="service code")
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    instances = [
        service
        for service in timetable.list_services(store)
        if service.code == wanted and start.isoformat() <= service.service_date <= end.isoformat()
    ]
    groups: dict[tuple[object, ...], dict[str, object]] = {}
    for service in instances:
        for conflict in scheduling.find_conflicts(store, service, include_drafts=True):
            shape = (
                conflict["kind"],
                conflict.get("with_service", conflict.get("possession_id")),
                conflict.get("station", conflict.get("from")),
            )
            group = groups.setdefault(
                shape,
                {
                    "kind": conflict["kind"],
                    "with_service": conflict.get("with_service"),
                    "at": conflict.get("station", conflict.get("from")),
                    "dates": [],
                    "max_overlap_minutes": 0,
                    "worst_severity": conflict["severity"],
                },
            )
            dates = group["dates"]
            if isinstance(dates, list) and service.service_date not in dates:
                dates.append(service.service_date)
            group["max_overlap_minutes"] = max(
                int(str(group["max_overlap_minutes"])), int(str(conflict["overlap_minutes"]))
            )
            if (
                _SEVERITY_RANK[str(conflict["severity"])]
                > _SEVERITY_RANK[str(group["worst_severity"])]
            ):
                group["worst_severity"] = conflict["severity"]
    entries = sorted(
        (
            {**group, "occurrences": len(group["dates"]), "recurring": len(group["dates"]) > 1}  # type: ignore[arg-type]
            for group in groups.values()
        ),
        key=lambda entry: (-int(str(entry["occurrences"])), str(entry["kind"])),
    )
    return {
        **values.range_entry(start, end),
        "service": wanted,
        "instances_examined": len(instances),
        "groups": entries,
        "recurring_groups": sum(1 for entry in entries if entry["recurring"]),
        "partial": any(entry["recurring"] for entry in entries),
    }

"""Signalling coverage analytics: inventory, fitment and routes.

Reliability asks how the signalling has behaved; coverage asks
whether what is installed and fitted is enough for what the
timetable demands. The inventory counts signals by kind, direction
and protection level and states how many are backed by a linked
asset whose inspections drive their clock. Protection coverage is
judged per powered unit against the highest level any active
signal demands, with certification expiry laid out in forecast
buckets so a renewal cliff is visible before it arrives. Service
coverage walks one day's services and names the formations whose
protection cannot cover their route. Route utilisation counts how
hard interlocking routes worked each section over a range.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from sqlite3 import Row
from typing import cast

from railora import records, signalling, signalling_protection, timetable, values
from railora.store import Store

_EXPIRY_BUCKETS = (
    ("expired", None, -1),
    ("within_30_days", 0, 30),
    ("within_90_days", 31, 90),
    ("within_180_days", 91, 180),
    ("within_365_days", 181, 365),
    ("beyond_365_days", 366, None),
)
_DUE_BUCKETS = (
    ("overdue", None, -1),
    ("due_within_7_days", 0, 7),
    ("due_within_30_days", 8, 30),
    ("due_within_90_days", 31, 90),
    ("due_later", 91, None),
)


def _bucket_name(
    days: int, buckets: tuple[tuple[str, int | None, int | None], ...]
) -> str:
    """Which forecast bucket a day offset falls into."""
    for name, low, high in buckets:
        if (low is None or days >= low) and (high is None or days <= high):
            return name
    return buckets[-1][0]


def _unit_entry(
    fitment: signalling_protection.ProtectionFitment, **extra: object
) -> values.Report:
    """One powered unit's fitment as a coverage entry."""
    return {
        "unit": fitment.unit_code,
        "kind": fitment.unit_kind,
        "system": fitment.system,
        "level": fitment.level,
        "expires_on": fitment.expires_on,
        **extra,
    }


def signal_inventory(store: Store, *, on_date: str) -> values.Report:
    """The signal register counted every way the manager asks for.

    Kind, direction, status, place and protection level, plus the
    inspection position on the stated day: how many are overdue,
    how many fall due inside a month, and which single signal has
    waited longest past its due date.
    """
    inventory_day = values.on_day(on_date)
    signals = signalling.list_signals(store)
    active = [signal for signal in signals if signal.status == "active"]
    by_kind = Counter(signal.kind for signal in signals)
    by_direction = Counter(signal.direction for signal in active)
    by_status = Counter(signal.status for signal in signals)
    by_place = Counter(
        signal.section or signal.station_code or "unplaced" for signal in active
    )
    by_level = Counter(str(signal.protection_level) for signal in active)
    by_aspects = Counter(str(signal.aspects) for signal in active)
    overdue = [
        signal for signal in active if signal.next_inspection_due_on < inventory_day
    ]
    due_soon = [
        signal
        for signal in active
        if inventory_day
        <= signal.next_inspection_due_on
        <= inventory_day.fromordinal(inventory_day.toordinal() + 30)
    ]
    longest_waiting = (
        min(overdue, key=lambda signal: signal.next_inspection_due_on)
        if overdue
        else None
    )
    cab_zones = [signal for signal in active if signal.kind == "cab_zone"]
    return {
        "on": inventory_day.isoformat(),
        "signals": len(signals),
        "active": len(active),
        "retired": len(signals) - len(active),
        "by_kind": records.ranked_counter(by_kind, "kind"),
        "by_direction": records.ranked_counter(by_direction, "direction"),
        "by_status": records.ranked_counter(by_status, "status"),
        "by_place": records.ranked_counter(by_place, "place"),
        "by_protection_level": records.ranked_counter(by_level, "level"),
        "by_aspects": records.ranked_counter(by_aspects, "aspects"),
        "section_signals": sum(1 for signal in active if signal.section_id is not None),
        "station_signals": sum(
            1 for signal in active if signal.station_code is not None
        ),
        "asset_linked": sum(1 for signal in active if signal.asset_code is not None),
        "cab_zones": len(cab_zones),
        "highest_protection_level": max(
            (signal.protection_level for signal in active), default=0
        ),
        "open_failures": sum(signal.open_failures for signal in active),
        "inspection_overdue": [signal.code for signal in overdue],
        "inspection_due_within_30_days": [signal.code for signal in due_soon],
        "longest_overdue": (
            {
                "signal": longest_waiting.code,
                "due_on": longest_waiting.next_inspection_due_on.isoformat(),
                "overdue_days": (
                    inventory_day - longest_waiting.next_inspection_due_on
                ).days,
            }
            if longest_waiting is not None
            else None
        ),
        "partial": bool(overdue),
    }


def inspection_forecast(
    store: Store, *, on_date: str, horizon_days: int = 90
) -> values.Report:
    """Signal inspections bucketed by how soon they fall due.

    The plan command lists the signals; the forecast counts them
    into buckets so a month with forty inspections due is visible
    as a workload problem, not discovered one due date at a time.
    """
    day, horizon = values.plan_window(on_date, horizon_days)
    buckets: dict[str, list[values.Report]] = {name: [] for name, _, _ in _DUE_BUCKETS}
    for signal in signalling.list_signals(store, status="active"):
        due_in = (signal.next_inspection_due_on - day).days
        if due_in > horizon and due_in > 90:
            name = "due_later"
        else:
            name = _bucket_name(due_in, _DUE_BUCKETS)
        buckets[name].append(
            {
                "signal": signal.code,
                "kind": signal.kind,
                "place": signal.section or signal.station_code,
                "due_on": signal.next_inspection_due_on.isoformat(),
                "due_in_days": due_in,
                "open_failures": signal.open_failures,
            }
        )
    for entries in buckets.values():
        entries.sort(
            key=lambda entry: (cast(int, entry["due_in_days"]), str(entry["signal"]))
        )
    overdue_count = len(buckets["overdue"])
    return values.plan_fields(
        day,
        horizon,
        buckets=[
            {"bucket": name, "signals": len(buckets[name]), "entries": buckets[name]}
            for name, _, _ in _DUE_BUCKETS
        ],
        overdue=overdue_count,
        due_within_horizon=sum(
            len(entries)
            for name, entries in buckets.items()
            if name != "overdue"
            and entries
            and cast(int, entries[0]["due_in_days"]) <= horizon
        ),
        busiest_bucket=max(buckets, key=lambda name: len(buckets[name])),
        partial=bool(overdue_count),
    )


def _fitment_state(fitment: signalling_protection.ProtectionFitment, day: date) -> str:
    """One fitment's standing on a day: unfitted, expired or certified."""
    if fitment.level == 0:
        return "unfitted"
    if fitment.expires_on is not None and fitment.expires_on < day.isoformat():
        return "expired"
    return "certified"


def protection_coverage(store: Store, *, on_date: str) -> values.Report:
    """Powered-fleet protection coverage judged on a stated day.

    A unit counts as covered only when its level meets the highest
    level any active signal demands and its certification has not
    expired; the report names every unit that falls short and why,
    and breaks coverage down by unit kind so a weak class of stock
    cannot hide inside a healthy fleet average.
    """
    coverage_day = values.on_day(on_date)
    fitments = signalling_protection.list_fitments(store)
    demanding = store.scalar_int(
        "SELECT COALESCE(MAX(protection_level), 0) AS level FROM signals WHERE status = 'active'",
        (),
        "level",
    )
    by_system = Counter(fitment.system for fitment in fitments)
    by_state = Counter(_fitment_state(fitment, coverage_day) for fitment in fitments)
    kinds: dict[str, dict[str, int]] = {}
    shortfalls: list[values.Report] = []
    covered = 0
    for fitment in fitments:
        kind_entry = kinds.setdefault(
            fitment.unit_kind or "unknown", {"units": 0, "covered": 0}
        )
        kind_entry["units"] += 1
        state = _fitment_state(fitment, coverage_day)
        reasons: list[str] = []
        if fitment.level < demanding:
            reasons.append(
                f"level {fitment.level} below the level {demanding} signals demand"
            )
        if state == "expired":
            reasons.append(f"certification expired {fitment.expires_on}")
        if reasons:
            shortfalls.append(_unit_entry(fitment, state=state, reasons=reasons))
        else:
            covered += 1
            kind_entry["covered"] += 1
    return {
        "on": coverage_day.isoformat(),
        "powered_units": len(fitments),
        "highest_required_level": demanding,
        "covered_units": covered,
        "coverage_percent": values.ratio_percent(covered, len(fitments)),
        "by_system": records.ranked_counter(by_system, "system"),
        "by_state": records.ranked_counter(by_state, "state"),
        "by_kind": [
            {
                "kind": kind,
                "units": entry["units"],
                "covered": entry["covered"],
                "coverage_percent": values.ratio_percent(
                    entry["covered"], entry["units"]
                ),
            }
            for kind, entry in sorted(kinds.items())
        ],
        "unfitted_units": [
            fitment.unit_code for fitment in fitments if fitment.level == 0
        ],
        "expired_units": [
            fitment.unit_code
            for fitment in fitments
            if _fitment_state(fitment, coverage_day) == "expired"
        ],
        "shortfalls": shortfalls,
        "partial": bool(shortfalls),
    }


def expiry_forecast(store: Store, *, on_date: str) -> values.Report:
    """Protection certifications bucketed by time left to run.

    The expiry plan lists units inside one horizon; the forecast
    spreads the whole fitted fleet across buckets out to a year and
    beyond, so a certification cliff -- half the fleet expiring in
    the same quarter -- is a planning fact, not a surprise.
    """
    forecast_day = values.on_day(on_date)
    buckets: dict[str, list[values.Report]] = {
        name: [] for name, _, _ in _EXPIRY_BUCKETS
    }
    no_expiry: list[str] = []
    for fitment in signalling_protection.list_fitments(store):
        if fitment.expires_on is None:
            no_expiry.append(fitment.unit_code)
            continue
        expires_in = (date.fromisoformat(fitment.expires_on) - forecast_day).days
        buckets[_bucket_name(expires_in, _EXPIRY_BUCKETS)].append(
            _unit_entry(fitment, expires_in_days=expires_in)
        )
    for entries in buckets.values():
        entries.sort(
            key=lambda entry: (cast(int, entry["expires_in_days"]), str(entry["unit"]))
        )
    expired_count = len(buckets["expired"])
    cliff = max(
        (
            (name, len(entries))
            for name, entries in buckets.items()
            if name != "expired"
        ),
        key=lambda item: item[1],
        default=("none", 0),
    )
    return {
        "on": forecast_day.isoformat(),
        "buckets": [
            {"bucket": name, "units": len(buckets[name]), "entries": buckets[name]}
            for name, _, _ in _EXPIRY_BUCKETS
        ],
        "no_expiry_units": no_expiry,
        "expired": expired_count,
        "expiring_within_90_days": len(buckets["within_30_days"])
        + len(buckets["within_90_days"]),
        "largest_bucket": cliff[0],
        "largest_bucket_units": cliff[1],
        "partial": bool(expired_count),
    }


def service_coverage(store: Store, *, on_date: str) -> values.Report:
    """One service_day's services judged against their route's protection demand.

    Every service states the level its route demands, the powered
    units in its formation, and the protection problems that would
    refuse publication; a service with no formation yet is named
    as unformed rather than silently counted as covered.
    """
    service_day = values.on_day(on_date)
    services = timetable.list_services(store, service_date=service_day.isoformat())
    coverage_entries: list[values.Report] = []
    covered_services = 0
    uncovered_services = 0
    unformed_services = 0
    highest_demand = 0
    for service in services:
        requirement = signalling_protection.required_level(store, service)
        needed = cast(int, requirement["required_level"])
        highest_demand = max(highest_demand, needed)
        formation_rows = store.fetchall(
            "SELECT u.code AS code, u.kind AS kind FROM formations f "
            "JOIN stock_units u ON u.id = f.unit_id WHERE f.service_id = ? "
            "ORDER BY u.code",
            (service.id,),
        )
        powered = [
            str(row["code"])
            for row in formation_rows
            if row["kind"] in ("locomotive", "dmu", "emu")
        ]
        problems = signalling_protection.formation_problems(store, service)
        if not powered:
            standing = "unformed"
            unformed_services += 1
        elif problems:
            standing = "uncovered"
            uncovered_services += 1
        else:
            standing = "covered"
            covered_services += 1
        coverage_entries.append(
            {
                **service.summary_fields(),
                "required_level": needed,
                "demanding_signals": requirement["demanding_signals"],
                "formation_units": [str(row["code"]) for row in formation_rows],
                "powered_units": powered,
                "problems": problems,
                "standing": standing,
            }
        )
    judged = covered_services + uncovered_services
    return {
        "on": service_day.isoformat(),
        "services": len(coverage_entries),
        "covered_services": covered_services,
        "uncovered_services": uncovered_services,
        "unformed_services": unformed_services,
        "coverage_percent": values.ratio_percent(covered_services, judged),
        "highest_required_level": highest_demand,
        "entries": coverage_entries,
        "partial": bool(uncovered_services),
    }


def _route_rows(store: Store, start: date, end: date) -> list[Row]:
    """Interlocking routes in the range, with section and service."""
    return store.fetchall(
        "SELECT r.route_date AS route_date, r.status AS status, "
        "r.start_min AS start_min, r.end_min AS end_min, "
        "r.from_signal AS from_signal, r.to_signal AS to_signal, "
        "r.service_id AS service_id, "
        "sec.from_code || '-' || sec.to_code AS section "
        "FROM interlocking_routes r JOIN sections sec ON sec.id = r.section_id "
        "WHERE r.route_date BETWEEN ? AND ? ORDER BY r.route_date, r.start_min, r.id",
        (start.isoformat(), end.isoformat()),
    )


@values.range_report
def route_utilisation(store: Store, start: date, end: date) -> values.Report:
    """How hard interlocking routes worked each section over a range.

    Route minutes are the section time locked by set routes;
    released and cancelled routes state their planned window too,
    so utilisation can be read as what ran against what was asked
    for. The busiest section and peak day headline the answer.
    """
    rows = _route_rows(store, start, end)
    sections: dict[str, values.Report] = {}
    statuses: Counter[str] = Counter()
    status_minutes: Counter[str] = Counter()
    day_routes: Counter[str] = Counter()
    signal_pairs: Counter[str] = Counter()
    linked_to_service = 0
    for row in rows:
        minutes = max(0, int(row["end_min"]) - int(row["start_min"]))
        entry = sections.setdefault(
            str(row["section"]),
            {
                "section": row["section"],
                "routes": 0,
                "route_minutes": 0,
                "set_minutes": 0,
                "released": 0,
                "cancelled": 0,
                "services_linked": 0,
            },
        )
        entry["routes"] = cast(int, entry["routes"]) + 1
        entry["route_minutes"] = cast(int, entry["route_minutes"]) + minutes
        if row["status"] == "set":
            entry["set_minutes"] = cast(int, entry["set_minutes"]) + minutes
        if row["status"] in ("released", "cancelled"):
            entry[str(row["status"])] = cast(int, entry[str(row["status"])]) + 1
        if row["service_id"] is not None:
            entry["services_linked"] = cast(int, entry["services_linked"]) + 1
            linked_to_service += 1
        statuses[str(row["status"])] += 1
        status_minutes[str(row["status"])] += minutes
        day_routes[str(row["route_date"])] += 1
        signal_pairs[f"{row['from_signal']}->{row['to_signal']}"] += 1
    ranked_sections = sorted(
        sections.values(),
        key=lambda entry: (-cast(int, entry["route_minutes"]), str(entry["section"])),
    )
    peak_day = max(
        day_routes.items(), key=lambda item: (item[1], item[0]), default=None
    )
    total_minutes = sum(status_minutes.values())
    return {
        "routes": len(rows),
        "route_minutes": total_minutes,
        "mean_route_minutes": round(total_minutes / len(rows), 1) if rows else None,
        "by_status": [
            {
                "status": status,
                "routes": count,
                "minutes": status_minutes[status],
                "share_percent": values.ratio_percent(count, len(rows)),
            }
            for status, count in sorted(statuses.items())
        ],
        "by_section": ranked_sections,
        "busiest_section": ranked_sections[0]["section"] if ranked_sections else None,
        "peak_day": {"date": peak_day[0], "routes": peak_day[1]}
        if peak_day is not None
        else None,
        "busiest_signal_pair": records.ranked_counter(signal_pairs, "pair")[:1],
        "service_linked_routes": linked_to_service,
        "unlinked_routes": len(rows) - linked_to_service,
    }


def coverage_report(store: Store, *, on_date: str) -> values.Report:
    """Inventory, protection and service coverage in one dated answer.

    The headline a signalling manager opens the report_day with: how many
    signals stand where, whether the fleet's protection covers what
    they demand, and whether today's formations can legally run.
    Partial while any inspection is overdue, any unit falls short,
    or any formed service is uncovered.
    """
    report_day = values.on_day(on_date)
    inventory = signal_inventory(store, on_date=report_day.isoformat())
    protection = protection_coverage(store, on_date=report_day.isoformat())
    services = service_coverage(store, on_date=report_day.isoformat())
    forecast = expiry_forecast(store, on_date=report_day.isoformat())
    return {
        "on": report_day.isoformat(),
        "inventory": inventory,
        "protection": protection,
        "services": services,
        "expiry": {
            "expired": forecast["expired"],
            "expiring_within_90_days": forecast["expiring_within_90_days"],
            "largest_bucket": forecast["largest_bucket"],
        },
        "headline": {
            "active_signals": inventory["active"],
            "open_failures": inventory["open_failures"],
            "inspection_overdue": len(cast(list[str], inventory["inspection_overdue"])),
            "fleet_coverage_percent": protection["coverage_percent"],
            "uncovered_services": services["uncovered_services"],
            "unformed_services": services["unformed_services"],
        },
        "partial": bool(
            inventory["partial"] or protection["partial"] or services["partial"]
        ),
    }

"""Wagon utilisation, availability, digest, trend and export.

Utilisation is judged over a window from the assignments and
detentions that overlap it: loaded days, empty days, dwell,
detained days and idle days per wagon, rolled up by type and
owner, with the window's day count stated so a percent can be
checked by hand. Availability is the sharper question for today:
which wagons may be assigned now, and for those that may not,
every reason -- status, detention, critical defect, lapsed
inspection, or a live assignment already holding the wagon.

The digest is the period's whole wagon story on one page with an
attention list worst first; the trend chunks the window into
weeks. Registers export as CSV or a JSON snapshot through the
shared register machinery.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import (
    dangerous_goods,
    freight_sla,
    records,
    register_export,
    terminal_ops,
    values,
    wagon_cycles,
    wagon_fitness,
    wagon_inspections,
    wagons,
)
from railora.store import Store


def _overlap_days(start: date, end: date, first: date, last: date) -> int:
    """Whole days two inclusive date spans share, zero when disjoint."""
    low, high = max(start, first), min(end, last)
    return max(0, (high - low).days + 1) if high >= low else 0


def _wagon_window(
    store: Store, profile: wagons.WagonProfile, first: date, last: date
) -> values.Report:
    legs = wagon_cycles.list_assignments(store, unit_code=profile.unit_code)
    loaded_days = empty_days = dwell_days = 0
    loaded_legs = empty_legs = weight_kg = 0
    for leg in legs:
        if leg.status == "cancelled" or leg.departed_on is None:
            continue
        departed = date.fromisoformat(leg.departed_on)
        arrived = date.fromisoformat(leg.arrived_on) if leg.arrived_on else last
        days = _overlap_days(departed, arrived, first, last)
        if leg.load_state == "loaded":
            loaded_days += days
            loaded_legs += 1 if days else 0
            weight_kg += leg.weight_kg if days else 0
        else:
            empty_days += days
            empty_legs += 1 if days else 0
        if leg.arrived_on and leg.released_on:
            dwell_days += _overlap_days(
                date.fromisoformat(leg.arrived_on),
                date.fromisoformat(leg.released_on),
                first,
                last,
            )
    detained_days = 0
    for detention in wagon_inspections.list_detentions(
        store, unit_code=profile.unit_code
    ):
        detained = date.fromisoformat(detention.detained_on)
        released = (
            date.fromisoformat(detention.released_on) if detention.released_on else last
        )
        detained_days += _overlap_days(detained, released, first, last)
    window_days = (last - first).days + 1
    busy_days = loaded_days + empty_days
    return {
        **wagons.identity_fields(profile, status=True),
        "window_days": window_days,
        "loaded_days": loaded_days,
        "empty_days": empty_days,
        "dwell_days": dwell_days,
        "detained_days": detained_days,
        "idle_days": max(0, window_days - busy_days - detained_days),
        "loaded_legs": loaded_legs,
        "empty_legs": empty_legs,
        "weight_kg": weight_kg,
        "utilisation_percent": values.ratio_percent(loaded_days, window_days),
        "busy_percent": values.ratio_percent(busy_days, window_days),
        "empty_percent": values.ratio_percent(empty_days, busy_days),
    }


@values.range_report
def utilisation(store: Store, first: date, last: date) -> values.Report:
    """Fleet utilisation over a window, per wagon, type and owner."""
    rows = [
        _wagon_window(store, profile, first, last)
        for profile in wagons.list_profiles(store)
    ]
    rows.sort(
        key=lambda row: (
            -float(str(row["utilisation_percent"] or 0)),
            str(row["wagon"]),
        )
    )

    def rollup(key: str) -> list[values.Report]:
        groups: dict[str, list[values.Report]] = {}
        for row in rows:
            groups.setdefault(str(row[key] or "unowned"), []).append(row)
        rolled: list[values.Report] = []
        for name in sorted(groups):
            members = groups[name]
            window = sum(records.as_int(row["window_days"]) for row in members)
            loaded = sum(records.as_int(row["loaded_days"]) for row in members)
            empty = sum(records.as_int(row["empty_days"]) for row in members)
            rolled.append(
                {
                    key: name,
                    "wagons": len(members),
                    "loaded_days": loaded,
                    "empty_days": empty,
                    "detained_days": sum(
                        records.as_int(row["detained_days"]) for row in members
                    ),
                    "weight_kg": sum(
                        records.as_int(row["weight_kg"]) for row in members
                    ),
                    "utilisation_percent": values.ratio_percent(loaded, window),
                    "empty_percent": values.ratio_percent(empty, loaded + empty),
                }
            )
        return rolled

    window_days = (last - first).days + 1
    loaded_total = sum(records.as_int(row["loaded_days"]) for row in rows)
    empty_total = sum(records.as_int(row["empty_days"]) for row in rows)
    return {
        "window_days": window_days,
        "wagons": rows,
        "by_type": rollup("wagon_type"),
        "by_owner": rollup("owner"),
        "fleet_wagons": len(rows),
        "loaded_days": loaded_total,
        "empty_days": empty_total,
        "detained_days": sum(records.as_int(row["detained_days"]) for row in rows),
        "weight_kg": sum(records.as_int(row["weight_kg"]) for row in rows),
        "utilisation_percent": values.ratio_percent(
            loaded_total, window_days * len(rows)
        ),
        "empty_percent": values.ratio_percent(empty_total, loaded_total + empty_total),
        "partial": empty_total > loaded_total and loaded_total > 0,
    }


def availability(
    store: Store, on_date: str, *, wagon_type: str | None = None
) -> values.Report:
    """Which wagons may be assigned on a day, and why the rest may not."""
    day = values.parse_date(on_date, field="on date")
    wanted_type = (
        values.require_choice(wagon_type, wagons.WAGON_TYPES, field="wagon_type")
        if wagon_type
        else None
    )
    rows: list[values.Report] = []
    for profile in wagons.list_profiles(store):
        if wanted_type and profile.wagon_type != wanted_type:
            continue
        problems: list[values.Report] = []
        if profile.status != "available":
            problems.append(
                {"code": "wagon_not_available", "detail": f"wagon is {profile.status}"}
            )
        problems.extend(wagon_fitness.fitness_problems(store, profile, day))
        for leg in wagon_cycles.list_assignments(store, unit_code=profile.unit_code):
            if leg.status in wagon_cycles.LIVE_STATUSES and (
                leg.planned_depart_on <= day.isoformat() <= leg.planned_arrive_on
                or leg.status in ("loaded", "in_transit", "arrived", "unloading")
            ):
                problems.append(
                    {
                        "code": "wagon_assigned",
                        "detail": f"on assignment {leg.reference} ({leg.status}) "
                        f"{leg.origin_terminal}->{leg.destination_terminal}",
                    }
                )
                break
        rows.append(
            {
                **wagons.identity_fields(profile),
                "capacity_kg": profile.capacity_kg,
                "home_station": profile.home_station,
                "available": not problems,
                "problems": problems,
            }
        )
    rows.sort(key=lambda row: (not bool(row["available"]), str(row["wagon"])))
    free = [row for row in rows if row["available"]]
    return {
        **values.dated_entry(day),
        "wagon_type": wanted_type,
        "wagons": rows,
        "available": len(free),
        "unavailable": len(rows) - len(free),
        "available_capacity_kg": sum(
            records.as_int(row["capacity_kg"]) for row in free
        ),
        "partial": bool(rows) and not free,
    }


def wagon_detail(
    store: Store, unit_code: str, *, on_date: str | None = None
) -> values.Report:
    """One wagon whole: profile, fitness, defects, detentions, legs."""
    day = values.date_or_today(on_date, field="on date")
    profile = wagons.get_profile(store, unit_code)
    return {
        **profile.to_dict(),
        "on": day.isoformat(),
        "inspection": wagon_inspections.inspection_state(store, profile, day),
        "fitness_problems": wagon_fitness.fitness_problems(store, profile, day),
        "open_defects": [
            defect.to_dict()
            for defect in wagon_inspections.open_defects(store, profile.unit_code)
        ],
        "detentions": [
            detention.to_dict()
            for detention in wagon_inspections.list_detentions(
                store, unit_code=profile.unit_code
            )
        ],
        "assignments": [
            leg.to_dict()
            for leg in wagon_cycles.list_assignments(store, unit_code=profile.unit_code)
        ],
    }


def _balance_fields(balance: values.Report) -> values.Report:
    """Loaded/empty/weight fields digest and trend both lift from balance."""
    return {
        "loaded_legs": balance["loaded_legs"],
        "empty_legs": balance["empty_legs"],
        "empty_percent": balance["empty_percent"],
        "weight_kg": balance["weight_kg"],
    }


def digest(
    store: Store, from_date: str, to_date: str, *, on_date: str
) -> values.Report:
    """The period's wagon and terminal story on one page."""
    first, last = values.year_range(from_date, to_date)
    judged = values.parse_date(on_date, field="on date")
    fleet = wagons.fleet_summary(store)
    used = utilisation(store, from_date, to_date)
    balance = wagon_cycles.flow_balance(store, from_date, to_date)
    fitness = wagon_fitness.fitness_board(store, judged.isoformat())
    available = availability(store, judged.isoformat())
    segregation = dangerous_goods.segregation_board(store)
    sla = freight_sla.sla_board(store, judged.isoformat())
    demurrage = terminal_ops.list_demurrage(store)
    outstanding = [row for row in demurrage if row.status in ("assessed", "disputed")]
    defects = [
        defect
        for defect in wagon_inspections.list_defects(store)
        if defect.status in wagon_inspections.OPEN_DEFECT_STATUSES
    ]
    attention: list[values.Report] = []

    def attend(level: str, item: str, detail: str) -> None:
        attention.append({"level": level, "item": item, "detail": detail})

    for row in values.report_rows(fitness["wagons"]):
        for problem in values.report_rows(row["problems"]):
            attend(
                "severe" if problem["code"] == "wagon_critical_defect" else "high",
                f"wagon {row['wagon']}",
                str(problem["detail"]),
            )
    for defect in defects:
        if defect.due_on < judged.isoformat():
            attend(
                "high" if defect.severity != "minor" else "moderate",
                f"overdue defect {defect.reference}",
                f"{defect.unit_code} {defect.category} due {defect.due_on}",
            )
    for load in values.report_rows(segregation["loads"]):
        if not load["compliant"]:
            attend(
                "severe", f"load {load['load']}", "segregation or placarding violation"
            )
    for charge in outstanding:
        attend(
            "moderate",
            f"demurrage {charge.reference}",
            f"{charge.unit_code} {values.format_money(charge.amount_cents)} {charge.status}",
        )
    if fleet["unprofiled"]:
        attend(
            "moderate",
            "unprofiled wagons",
            f"{fleet['unprofiled']} wagon unit(s) have no fleet profile",
        )
    level_order = {"severe": 0, "high": 1, "moderate": 2, "low": 3}
    attention.sort(
        key=lambda item: (level_order[str(item["level"])], str(item["item"]))
    )
    return {
        **values.range_fields(first, last),
        "on_date": judged.isoformat(),
        "fleet": fleet,
        "utilisation_percent": used["utilisation_percent"],
        **_balance_fields(balance),
        "fit_wagons": fitness["fit"],
        "unfit_wagons": fitness["unfit"],
        "available_wagons": available["available"],
        "open_defects": len(defects),
        "overdue_defects": sum(
            1 for defect in defects if defect.due_on < judged.isoformat()
        ),
        "loads_non_compliant": segregation["non_compliant"],
        "demurrage_outstanding_cents": sum(
            charge.amount_cents for charge in outstanding
        ),
        "sla_penalty_outstanding_cents": sla["penalty_outstanding_cents"],
        "sla_bonus_outstanding_cents": sla["bonus_outstanding_cents"],
        "attention": attention,
        "partial": bool(attention),
    }


@values.range_report
def trend(store: Store, first: date, last: date) -> values.Report:
    """Weekly chunks: legs, empty share, defects and demurrage."""
    weeks: list[values.Report] = []
    cursor = first
    while cursor <= last:
        chunk_end = min(cursor + timedelta(days=6), last)
        balance = wagon_cycles.flow_balance(
            store, cursor.isoformat(), chunk_end.isoformat()
        )
        defects = [
            defect
            for defect in wagon_inspections.list_defects(store)
            if cursor.isoformat() <= defect.reported_on <= chunk_end.isoformat()
        ]
        assessed = [
            row
            for row in terminal_ops.list_demurrage(store)
            if cursor.isoformat() <= row.assessed_on <= chunk_end.isoformat()
        ]
        weeks.append(
            {
                "from": cursor.isoformat(),
                "to": chunk_end.isoformat(),
                **_balance_fields(balance),
                "defects_reported": len(defects),
                "critical_defects": sum(
                    1 for defect in defects if defect.severity == "critical"
                ),
                "demurrage_cents": sum(row.amount_cents for row in assessed),
            }
        )
        cursor = chunk_end + timedelta(days=1)
    return {
        "weeks": weeks,
        "total_loaded_legs": sum(records.as_int(week["loaded_legs"]) for week in weeks),
        "total_empty_legs": sum(records.as_int(week["empty_legs"]) for week in weeks),
        "total_demurrage_cents": sum(
            records.as_int(week["demurrage_cents"]) for week in weeks
        ),
        "partial": any(records.as_int(week["critical_defects"]) for week in weeks),
    }


REGISTERS: register_export.RegisterTable = {
    "wagon_profiles": (
        (
            "unit_code",
            "wagon_type",
            "tare_kg",
            "capacity_kg",
            "brake_system",
            "coupler_kind",
            "loading_gauge",
            "owner_code",
            "status",
        ),
        lambda store: register_export.rows_of(wagons.list_profiles, store),
    ),
    "wagon_inspections": (
        (
            "reference",
            "unit_code",
            "kind",
            "inspected_on",
            "inspector",
            "result",
            "next_due_on",
        ),
        lambda store: register_export.rows_of(
            wagon_inspections.list_inspections, store
        ),
    ),
    "wagon_defects": (
        (
            "reference",
            "unit_code",
            "category",
            "severity",
            "reported_on",
            "due_on",
            "status",
        ),
        lambda store: register_export.rows_of(wagon_inspections.list_defects, store),
    ),
    "wagon_detentions": (
        (
            "reference",
            "unit_code",
            "terminal_code",
            "reason",
            "authority",
            "detained_on",
            "status",
            "released_on",
        ),
        lambda store: register_export.rows_of(wagon_inspections.list_detentions, store),
    ),
    "wagon_assignments": (
        (
            "reference",
            "unit_code",
            "customer_code",
            "origin_terminal",
            "destination_terminal",
            "load_state",
            "hazard_class",
            "weight_kg",
            "planned_depart_on",
            "planned_arrive_on",
            "status",
        ),
        lambda store: register_export.rows_of(wagon_cycles.list_assignments, store),
    ),
    "terminal_slots": (
        (
            "reference",
            "terminal_code",
            "slot_date",
            "kind",
            "capacity_wagons",
            "booked_wagons",
            "status",
        ),
        lambda store: register_export.rows_of(terminal_ops.list_slots, store),
    ),
    "shunt_jobs": (
        (
            "reference",
            "terminal_code",
            "unit_code",
            "direction",
            "planned_on",
            "driver_code",
            "shunter_code",
            "status",
        ),
        lambda store: register_export.rows_of(terminal_ops.list_jobs, store),
    ),
    "demurrage": (
        (
            "reference",
            "assignment_reference",
            "unit_code",
            "terminal_code",
            "chargeable_days",
            "amount_cents",
            "status",
        ),
        lambda store: register_export.rows_of(terminal_ops.list_demurrage, store),
    ),
    "dg_rules": (
        ("reference", "hazard_a", "hazard_b", "rule", "separation_wagons", "status"),
        lambda store: register_export.rows_of(dangerous_goods.list_rules, store),
    ),
    "service_levels": (
        (
            "reference",
            "customer_code",
            "metric",
            "target",
            "starts_on",
            "ends_on",
            "status",
        ),
        lambda store: register_export.rows_of(freight_sla.list_slas, store),
    ),
    "sla_assessments": (
        (
            "reference",
            "sla_reference",
            "customer_code",
            "metric",
            "period_from",
            "period_to",
            "measured",
            "breach_count",
            "penalty_cents",
            "bonus_cents",
            "status",
        ),
        lambda store: register_export.rows_of(freight_sla.list_assessments, store),
    ),
}


def export_csv(store: Store, kind: str) -> str:
    """One wagon register as CSV text."""
    return register_export.export_csv(store, REGISTERS, kind)


def snapshot(store: Store) -> values.Report:
    """Every wagon register as one JSON-ready snapshot."""
    return register_export.snapshot(store, "railora-wagon", REGISTERS)

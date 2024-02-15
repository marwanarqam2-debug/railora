"""Traction demand against supply, regenerative credit, pantographs.

Demand is derived from the timetable actually published: every
electric unit in a formation states a rated power, and a service
draws it over each leg it runs on an electrified section. Peak
simultaneous demand on a feeder is the largest sum of rated power
of services on its electrical sections at one minute, judged
against total and firm (N-1) capacity. Regenerative-braking credit
is accounted from the frozen consumption records in
:mod:`railora.energy`, priced at the current electric rate so the
credit is comparable across periods. Pantograph inspections judge
carbon-strip thickness and uplift force against stated limits; the
result must agree with the measurements, never merely assert.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from railora import (
    assets,
    electrification,
    energy,
    network,
    power_feeders,
    records,
    stock,
    timetable,
    values,
)
from railora.errors import ConflictError, ValidationError
from railora.store import Store

PANTOGRAPH_RESULTS = ("pass", "monitor", "fail")
# Carbon strip limits in tenths of a millimetre, uplift in newtons.
_CARBON_FAIL_TENTHS = 30
_CARBON_MONITOR_TENTHS = 60
_UPLIFT_MIN_N = 60
_UPLIFT_MAX_N = 140
_RESULT_INTERVAL_DAYS = {"pass": 90, "monitor": 30, "fail": 0}


@dataclass(frozen=True)
class PantographInspection(records.ReferencedRecord):
    id: int
    reference: str
    unit_id: int
    inspected_on: str
    inspector: str
    carbon_tenths_mm: int
    uplift_force_n: int
    condition_grade: str
    result: str
    findings: str
    recorded_by: str
    unit_code: str = ""

    presentation_drop_extra = ("unit_id",)

    @property
    def carbon_mm(self) -> float:
        return round(self.carbon_tenths_mm / 10, 1)

    @property
    def next_due_on(self) -> str:
        day = values.parse_date(self.inspected_on, field="inspected_on")
        return (day + timedelta(days=_RESULT_INTERVAL_DAYS[self.result])).isoformat()

    def presentation_extra(self) -> values.Report:
        extra = super().presentation_extra()
        extra["carbon_mm"] = self.carbon_mm
        extra["next_due_on"] = self.next_due_on
        return extra


_PANTOGRAPH_SELECT = (
    "SELECT p.*, u.code AS unit_code FROM pantograph_inspections p "
    "JOIN stock_units u ON u.id = p.unit_id "
)
_pantograph_from_row = records.row_factory(PantographInspection)
get_pantograph = records.reference_getter(
    _PANTOGRAPH_SELECT + "WHERE p.reference = ?", _pantograph_from_row, "pantograph inspection"
)
list_pantographs = records.list_factory(
    _PANTOGRAPH_SELECT,
    _pantograph_from_row,
    "p.inspected_on, u.code, p.reference",
    (
        stock.unit_filter("u.code"),
        records.choice_filter("result", "p.result", PANTOGRAPH_RESULTS, field="result"),
    ),
)


def _judged_result(carbon_tenths_mm: int, uplift_force_n: int) -> str:
    """The worst result the measurements allow."""
    if carbon_tenths_mm < _CARBON_FAIL_TENTHS:
        return "fail"
    if carbon_tenths_mm < _CARBON_MONITOR_TENTHS or not (
        _UPLIFT_MIN_N <= uplift_force_n <= _UPLIFT_MAX_N
    ):
        return "monitor"
    return "pass"


def record_pantograph(
    store: Store,
    actor: str | None,
    unit_code: str,
    *,
    inspected_on: str,
    inspector: str,
    carbon_tenths_mm: int,
    uplift_force_n: int,
    condition_grade: str,
    result: str,
    findings: str = "",
) -> PantographInspection:
    """Record one pantograph/carbon inspection on an electric unit.

    Only a unit collecting by pantograph (or dual) has a carbon
    strip to measure. The stated result may be stricter than the
    measurements require, never laxer: thin carbon cannot pass by
    assertion. A fail takes the unit out of service in the same
    transaction, so a failed collector cannot be formed tomorrow.
    """
    day = values.parse_date(inspected_on, field="inspected_on")
    examiner = values.require_text(inspector, field="inspector", max_length=120)
    carbon = values.int_range(carbon_tenths_mm, "carbon_tenths_mm", 0, 1000)
    uplift = values.int_range(uplift_force_n, "uplift_force_n", 0, 1000)
    grade = assets.require_condition(condition_grade)
    chosen = values.require_choice(result, PANTOGRAPH_RESULTS, field="result")
    found = values.optional_text(findings, field="findings", max_length=1000)
    if chosen != "pass" and not found:
        raise ValidationError(
            "a monitor or fail pantograph result must state findings",
            code="pantograph_findings",
        )
    judged = _judged_result(carbon, uplift)
    order = {"pass": 0, "monitor": 1, "fail": 2}
    if order[chosen] < order[judged]:
        raise ConflictError(
            f"carbon {carbon / 10:.1f}mm at {uplift}N uplift judges {judged}; "
            f"it cannot be recorded as {chosen}",
            code="pantograph_result",
        )
    with store.mutation(actor) as who:
        unit = stock.get_unit(store, unit_code)
        if unit.power != "electric" or unit.collector_kind not in ("pantograph", "dual"):
            raise ConflictError(
                f"unit {unit.code} collects by {unit.collector_kind}; "
                "it has no pantograph carbon to inspect",
                code="pantograph_unit",
            )
        reference = records.new_reference(store, "pantograph_inspections", "PA")
        store.insert_audited(
            who,
            "INSERT INTO pantograph_inspections(reference, unit_id, inspected_on, "
            "inspector, carbon_tenths_mm, uplift_force_n, condition_grade, result, "
            "findings, recorded_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                unit.id,
                day.isoformat(),
                examiner,
                carbon,
                uplift,
                grade,
                chosen,
                found,
            ),
            ("power.pantograph", "pantograph_inspection", reference, f"{unit.code} {chosen}"),
        )
        if chosen == "fail" and unit.status == "available":
            stock.apply_status_change(store, who, unit, "maintenance")
    return get_pantograph(store, reference)


def pantograph_due(store: Store, *, on_date: str) -> values.Report:
    """Electric pantograph units due or overdue for inspection.

    A unit never inspected is due now; a failed unit is due now
    whatever the calendar says, because its collector is unfit.
    """
    day = values.on_day(on_date)
    latest: dict[str, PantographInspection] = {}
    for recorded in list_pantographs(store):
        latest[recorded.unit_code] = recorded
    entries: list[values.Report] = []
    for unit in stock.list_units(store):
        if unit.power != "electric" or unit.collector_kind not in ("pantograph", "dual"):
            continue
        if unit.status == "withdrawn":
            continue
        inspection: PantographInspection | None = latest.get(unit.code)
        due_on = inspection.next_due_on if inspection else None
        overdue = inspection is None or due_on is None or due_on <= day.isoformat()
        if overdue:
            entries.append(
                {
                    "unit": unit.code,
                    "status": unit.status,
                    "last_inspected_on": inspection.inspected_on if inspection else None,
                    "last_result": inspection.result if inspection else None,
                    "due_on": due_on,
                    "carbon_mm": inspection.carbon_mm if inspection else None,
                }
            )
    return {
        "as_of": day.isoformat(),
        "due": entries,
        "count": len(entries),
        "partial": bool(entries),
    }


def _service_demand(store: Store, service_date: str) -> list[values.Report]:
    """Rated-power intervals per published service leg that day.

    Each entry is one leg over one track section: the formation's
    total rated electric power, the minutes it occupies the leg,
    and how many electric units state no rated power (judged as
    unknown demand, never as zero).
    """
    sections = network.sections_by_pair(store)
    rows = store.fetchall(
        "SELECT s.id AS service_id, s.code AS code FROM services s "
        "WHERE s.service_date = ? AND s.status IN ('published', 'completed') "
        "ORDER BY s.code",
        (service_date,),
    )
    services = timetable.services_by_ids(store, [int(row["service_id"]) for row in rows])
    entries: list[values.Report] = []
    for service in services:
        formation = stock.formation(store, service)
        electric = [unit for unit in formation if unit.power == "electric"]
        if not electric:
            continue
        rated = sum(unit.rated_power_kw for unit in electric)
        unstated = sum(1 for unit in electric if unit.rated_power_kw == 0)
        for previous, current in zip(service.stops, service.stops[1:], strict=False):
            section = sections.get((previous.station_code, current.station_code))
            if section is None or not section.electrified:
                continue
            start = previous.end_min
            end = current.start_min
            if end <= start:
                end = start + 1
            entries.append(
                {
                    "service": service.code,
                    "section_id": section.id,
                    "section": section.label,
                    "start_min": start,
                    "end_min": end,
                    "rated_kw": rated,
                    "unstated_units": unstated,
                }
            )
    return entries


def _peak_kw(intervals: list[values.Report]) -> int:
    """Largest simultaneous rated demand across leg intervals."""
    events: list[tuple[int, int]] = []
    for entry in intervals:
        events.append((records.as_int(entry["start_min"]), records.as_int(entry["rated_kw"])))
        events.append((records.as_int(entry["end_min"]), -records.as_int(entry["rated_kw"])))
    peak = current = 0
    for _minute, delta in sorted(events, key=lambda item: (item[0], item[1])):
        current += delta
        peak = max(peak, current)
    return peak


def feeder_demand(store: Store, feeder_code: str, *, on_date: str) -> values.Report:
    """Peak demand on one feeder on a day against its capacities."""
    feeder = power_feeders.get_feeder(store, feeder_code)
    day = values.on_day(on_date)
    fed_sections = {
        electrical.section_id
        for electrical in electrification.list_electrical(store, feeder_code=feeder.code)
        if electrical.status != "retired"
    }
    intervals = [
        entry
        for entry in _service_demand(store, day.isoformat())
        if entry["section_id"] in fed_sections
    ]
    peak = _peak_kw(intervals)
    services = sorted({str(entry["service"]) for entry in intervals})
    unstated = sum(records.as_int(entry["unstated_units"]) for entry in intervals)
    return {
        "feeder": feeder.code,
        "status": feeder.status,
        "date": day.isoformat(),
        "capacity_kw": feeder.capacity_kw,
        "firm_capacity_kw": feeder.firm_capacity_kw,
        "peak_demand_kw": peak,
        "peak_percent_of_capacity": round(peak * 100 / feeder.capacity_kw, 1),
        "peak_percent_of_firm": (
            round(peak * 100 / feeder.firm_capacity_kw, 1) if feeder.firm_capacity_kw else None
        ),
        "headroom_kw": feeder.capacity_kw - peak,
        "firm_headroom_kw": feeder.firm_capacity_kw - peak,
        "services": services,
        "legs": len(intervals),
        "unstated_rated_units": unstated,
        "over_capacity": peak > feeder.capacity_kw,
        "over_firm": peak > feeder.firm_capacity_kw,
        "partial": peak > feeder.firm_capacity_kw or unstated > 0,
    }


def electrical_demand(store: Store, electrical_code: str, *, on_date: str) -> values.Report:
    """Peak demand on one electrical section against its current limit.

    Demand in amps is rated power over supply voltage; a neutral
    section carries no demand and says so.
    """
    electrical = electrification.get_electrical(store, electrical_code)
    day = values.on_day(on_date)
    if electrical.kind == "neutral":
        return {
            "electrical": electrical.code,
            "kind": electrical.kind,
            "date": day.isoformat(),
            "peak_demand_kw": 0,
            "peak_current_a": 0,
            "max_current_a": 0,
            "partial": False,
            "note": "neutral section; trains coast through",
        }
    intervals = [
        entry
        for entry in _service_demand(store, day.isoformat())
        if entry["section_id"] == electrical.section_id
    ]
    peak_kw = _peak_kw(intervals)
    peak_a = round(peak_kw * 1000 / electrical.voltage_v) if electrical.voltage_v else 0
    return {
        "electrical": electrical.code,
        "kind": electrical.kind,
        "section": electrical.section,
        "status": electrical.status,
        "date": day.isoformat(),
        "voltage_v": electrical.voltage_v,
        "max_current_a": electrical.max_current_a,
        "peak_demand_kw": peak_kw,
        "peak_current_a": peak_a,
        "current_headroom_a": electrical.max_current_a - peak_a,
        "services": sorted({str(entry["service"]) for entry in intervals}),
        "over_current": peak_a > electrical.max_current_a,
        "partial": peak_a > electrical.max_current_a or not electrical.live,
    }


def capacity_board(store: Store, *, on_date: str) -> values.Report:
    """Every feeder's peak demand on a day, tightest firm headroom first."""
    day = values.on_day(on_date)
    entries = [
        feeder_demand(store, feeder.code, on_date=day.isoformat())
        for feeder in power_feeders.list_feeders(store)
        if feeder.status != "retired"
    ]
    entries.sort(key=lambda entry: records.as_int(entry["firm_headroom_kw"]))
    return {
        "date": day.isoformat(),
        "feeders": entries,
        "count": len(entries),
        "partial": any(bool(entry["partial"]) for entry in entries),
    }


def regen_account(store: Store, from_date: str, to_date: str) -> values.Report:
    """Regenerative-braking credit over a range, by unit and total.

    Gross, regenerated and net milli-kWh come from the frozen
    consumption records; the credit is priced at the current
    electric rate and carbon factor, stated in the answer so the
    valuation basis is never ambiguous.
    """
    start, end = values.parse_date_range(from_date, to_date, max_days=366)
    rate = energy.get_rate(store, "electric")
    rows = store.fetchall(
        "SELECT u.code AS unit, COUNT(*) AS records, "
        "SUM(c.quantity_milli) AS gross_milli, "
        "SUM(c.regenerated_milli) AS regenerated_milli, "
        "SUM(c.quantity_milli - c.regenerated_milli) AS net_milli, "
        "SUM(c.cost_cents) AS cost_cents, SUM(c.carbon_grams) AS carbon_grams "
        "FROM energy_consumption c JOIN services s ON s.id = c.service_id "
        "JOIN stock_units u ON u.id = c.unit_id "
        "WHERE c.kind = 'electric' AND s.service_date BETWEEN ? AND ? "
        "GROUP BY u.code ORDER BY regenerated_milli DESC, u.code",
        (start.isoformat(), end.isoformat()),
    )
    entries: list[values.Report] = []
    for row in rows:
        gross = int(row["gross_milli"] or 0)
        regenerated = int(row["regenerated_milli"] or 0)
        entries.append(
            {
                "unit": row["unit"],
                "records": int(row["records"]),
                "gross_kwh": values.format_milli(gross),
                "regenerated_kwh": values.format_milli(regenerated),
                "net_kwh": values.format_milli(int(row["net_milli"] or 0)),
                "regen_share_percent": round(regenerated * 100 / gross, 1) if gross else 0.0,
                "credit_cents": (regenerated * rate.price_cents_per_unit + 500) // 1000,
                "carbon_saved_grams": (regenerated * rate.carbon_grams_per_unit + 500) // 1000,
                "cost_cents": int(row["cost_cents"] or 0),
            }
        )
    total_gross = sum(int(row["gross_milli"] or 0) for row in rows)
    total_regen = sum(int(row["regenerated_milli"] or 0) for row in rows)
    return values.range_entry(
        start,
        end,
        rate_price_cents_per_kwh=rate.price_cents_per_unit,
        rate_carbon_grams_per_kwh=rate.carbon_grams_per_unit,
        gross_kwh=values.format_milli(total_gross),
        regenerated_kwh=values.format_milli(total_regen),
        regen_share_percent=round(total_regen * 100 / total_gross, 1) if total_gross else 0.0,
        credit_cents=(total_regen * rate.price_cents_per_unit + 500) // 1000,
        credit=values.format_money((total_regen * rate.price_cents_per_unit + 500) // 1000),
        carbon_saved_kg=round(((total_regen * rate.carbon_grams_per_unit + 500) // 1000) / 1000, 3),
        by_unit=entries,
        partial=False,
    )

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
from datetime import date, timedelta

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
from railora.records import insert_register
from railora.store import Store

PANTOGRAPH_RESULTS = ("pass", "monitor", "fail")
# Carbon strip limits in tenths of a millimetre, uplift in newtons.
CARBON_FAIL_TENTHS = 30
CARBON_MONITOR_TENTHS = 60
UPLIFT_MIN_N = 60
UPLIFT_MAX_N = 140
RESULT_INTERVAL_DAYS = {"pass": 90, "monitor": 30, "fail": 0}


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
        return (day + timedelta(days=RESULT_INTERVAL_DAYS[self.result])).isoformat()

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
    _PANTOGRAPH_SELECT + "WHERE p.reference = ?",
    _pantograph_from_row,
    "pantograph inspection",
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
    if carbon_tenths_mm < CARBON_FAIL_TENTHS:
        return "fail"
    if carbon_tenths_mm < CARBON_MONITOR_TENTHS or not (
        UPLIFT_MIN_N <= uplift_force_n <= UPLIFT_MAX_N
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
    inspected_day = values.parse_date(inspected_on, field="inspected_on")
    pantograph_examiner = values.require_text(
        inspector, field="inspector", max_length=120
    )
    carbon_tenths = values.int_range(carbon_tenths_mm, "carbon_tenths_mm", 0, 1000)
    uplift_n = values.int_range(uplift_force_n, "uplift_force_n", 0, 1000)
    pantograph_condition = assets.require_condition(condition_grade)
    stated_result = values.require_choice(result, PANTOGRAPH_RESULTS, field="result")
    pantograph_findings = values.optional_text(
        findings, field="findings", max_length=1000
    )
    if stated_result != "pass" and not pantograph_findings:
        raise ValidationError(
            "a monitor or fail pantograph result must state findings",
            code="pantograph_findings",
        )
    measured_result = _judged_result(carbon_tenths, uplift_n)
    result_rank = {"pass": 0, "monitor": 1, "fail": 2}
    if result_rank[stated_result] < result_rank[measured_result]:
        raise ConflictError(
            f"carbon {carbon_tenths / 10:.1f}mm at {uplift_n}N uplift judges {measured_result}; "
            f"it cannot be recorded as {stated_result}",
            code="pantograph_result",
        )
    with store.mutation(actor) as who:
        inspected_unit = stock.get_unit(store, unit_code)
        if inspected_unit.power != "electric" or inspected_unit.collector_kind not in (
            "pantograph",
            "dual",
        ):
            raise ConflictError(
                f"unit {inspected_unit.code} collects by {inspected_unit.collector_kind}; "
                "it has no pantograph carbon to inspect",
                code="pantograph_unit",
            )
        inspection_reference = records.new_reference(
            store, "pantograph_inspections", "PA"
        )
        insert_register(
            store,
            who,
            "pantograph_inspections",
            (
                "power.pantograph",
                "pantograph_inspection",
                inspection_reference,
                f"{inspected_unit.code} {stated_result}",
            ),
            reference=inspection_reference,
            unit_id=inspected_unit.id,
            inspected_on=inspected_day.isoformat(),
            inspector=pantograph_examiner,
            carbon_tenths_mm=carbon_tenths,
            uplift_force_n=uplift_n,
            condition_grade=pantograph_condition,
            result=stated_result,
            findings=pantograph_findings,
            stamp=("recorded_by", "created_at"),
        )
        if stated_result == "fail" and inspected_unit.status == "available":
            stock.apply_status_change(store, who, inspected_unit, "maintenance")
    return get_pantograph(store, inspection_reference)


def pantograph_due(store: Store, on_date: str) -> values.Report:
    """Electric pantograph units due or overdue for inspection.

    A unit never inspected is due now; a failed unit is due now
    whatever the calendar says, because its collector is unfit.
    """
    due_day = values.on_day(on_date)
    latest_by_unit: dict[str, PantographInspection] = {}
    for recorded_inspection in list_pantographs(store):
        latest_by_unit[recorded_inspection.unit_code] = recorded_inspection
    due_entries: list[values.Report] = []
    for candidate_unit in stock.list_units(store):
        if candidate_unit.power != "electric" or candidate_unit.collector_kind not in (
            "pantograph",
            "dual",
        ):
            continue
        if candidate_unit.status == "withdrawn":
            continue
        latest_inspection: PantographInspection | None = latest_by_unit.get(
            candidate_unit.code
        )
        inspection_due_on = latest_inspection.next_due_on if latest_inspection else None
        inspection_overdue = (
            latest_inspection is None
            or inspection_due_on is None
            or inspection_due_on <= due_day.isoformat()
        )
        if inspection_overdue:
            due_entries.append(
                {
                    "unit": candidate_unit.code,
                    "status": candidate_unit.status,
                    "last_inspected_on": latest_inspection.inspected_on
                    if latest_inspection
                    else None,
                    "last_result": latest_inspection.result
                    if latest_inspection
                    else None,
                    "due_on": inspection_due_on,
                    "carbon_mm": latest_inspection.carbon_mm
                    if latest_inspection
                    else None,
                }
            )
    return {
        "as_of": due_day.isoformat(),
        "due": due_entries,
        "count": len(due_entries),
        "partial": bool(due_entries),
    }


def _service_demand(store: Store, service_date: str) -> list[values.Report]:
    """Rated-power intervals per published service leg that day.

    Each entry is one leg over one track section: the formation's
    total rated electric power, the minutes it occupies the leg,
    and how many electric units state no rated power (judged as
    unknown demand, never as zero).
    """
    demand_sections = network.sections_by_pair(store)
    service_rows = store.fetchall(
        "SELECT s.id AS service_id, s.code AS code FROM services s "
        "WHERE s.service_date = ? AND s.status IN ('published', 'completed') "
        "ORDER BY s.code",
        (service_date,),
    )
    demand_services = timetable.services_by_ids(
        store, [int(row["service_id"]) for row in service_rows]
    )
    demand_entries: list[values.Report] = []
    for demand_service in demand_services:
        service_formation = stock.formation(store, demand_service)
        electric_units = [
            unit for unit in service_formation if unit.power == "electric"
        ]
        if not electric_units:
            continue
        formation_rated_kw = sum(unit.rated_power_kw for unit in electric_units)
        unstated_count = sum(1 for unit in electric_units if unit.rated_power_kw == 0)
        for leg_origin, leg_destination in zip(
            demand_service.stops, demand_service.stops[1:], strict=False
        ):
            leg_section = demand_sections.get(
                (leg_origin.station_code, leg_destination.station_code)
            )
            if leg_section is None or not leg_section.electrified:
                continue
            leg_start_min = leg_origin.end_min
            leg_end_min = leg_destination.start_min
            if leg_end_min <= leg_start_min:
                leg_end_min = leg_start_min + 1
            demand_entries.append(
                {
                    "service": demand_service.code,
                    "section_id": leg_section.id,
                    "section": leg_section.label,
                    "start_min": leg_start_min,
                    "end_min": leg_end_min,
                    "rated_kw": formation_rated_kw,
                    "unstated_units": unstated_count,
                }
            )
    return demand_entries


def _peak_kw(intervals: list[values.Report]) -> int:
    """Largest simultaneous rated demand across leg intervals."""
    demand_events: list[tuple[int, int]] = []
    for demand_interval in intervals:
        demand_events.append(
            (
                records.as_int(demand_interval["start_min"]),
                records.as_int(demand_interval["rated_kw"]),
            )
        )
        demand_events.append(
            (
                records.as_int(demand_interval["end_min"]),
                -records.as_int(demand_interval["rated_kw"]),
            )
        )
    peak_demand_kw = running_kw = 0
    for _minute, demand_delta in sorted(
        demand_events, key=lambda item: (item[0], item[1])
    ):
        running_kw += demand_delta
        peak_demand_kw = max(peak_demand_kw, running_kw)
    return peak_demand_kw


def feeder_demand(store: Store, feeder_code: str, *, on_date: str) -> values.Report:
    """Peak demand on one feeder on a day against its capacities."""
    demand_feeder = power_feeders.get_feeder(store, feeder_code)
    feeder_demand_day = values.on_day(on_date)
    fed_section_ids = {
        electrical.section_id
        for electrical in electrification.list_electrical(
            store, feeder_code=demand_feeder.code
        )
        if electrical.status != "retired"
    }
    feeder_intervals = [
        feeder_interval
        for feeder_interval in _service_demand(store, feeder_demand_day.isoformat())
        if feeder_interval["section_id"] in fed_section_ids
    ]
    feeder_peak_kw = _peak_kw(feeder_intervals)
    feeder_services = sorted(
        {str(feeder_interval["service"]) for feeder_interval in feeder_intervals}
    )
    feeder_unstated = sum(
        records.as_int(feeder_interval["unstated_units"])
        for feeder_interval in feeder_intervals
    )
    return {
        "feeder": demand_feeder.code,
        "status": demand_feeder.status,
        "date": feeder_demand_day.isoformat(),
        "capacity_kw": demand_feeder.capacity_kw,
        "firm_capacity_kw": demand_feeder.firm_capacity_kw,
        "peak_demand_kw": feeder_peak_kw,
        "peak_percent_of_capacity": round(
            feeder_peak_kw * 100 / demand_feeder.capacity_kw, 1
        ),
        "peak_percent_of_firm": (
            round(feeder_peak_kw * 100 / demand_feeder.firm_capacity_kw, 1)
            if demand_feeder.firm_capacity_kw
            else None
        ),
        "headroom_kw": demand_feeder.capacity_kw - feeder_peak_kw,
        "firm_headroom_kw": demand_feeder.firm_capacity_kw - feeder_peak_kw,
        "services": feeder_services,
        "legs": len(feeder_intervals),
        "unstated_rated_units": feeder_unstated,
        "over_capacity": feeder_peak_kw > demand_feeder.capacity_kw,
        "over_firm": feeder_peak_kw > demand_feeder.firm_capacity_kw,
        "partial": feeder_peak_kw > demand_feeder.firm_capacity_kw
        or feeder_unstated > 0,
    }


def electrical_demand(
    store: Store, electrical_code: str, *, on_date: str
) -> values.Report:
    """Peak demand on one electrical section against its current limit.

    Demand in amps is rated power over supply voltage; a neutral
    section carries no demand and says so.
    """
    section_demand_target = electrification.get_electrical(store, electrical_code)
    section_demand_day = values.on_day(on_date)
    if section_demand_target.kind == "neutral":
        return {
            "electrical": section_demand_target.code,
            "kind": section_demand_target.kind,
            "date": section_demand_day.isoformat(),
            "peak_demand_kw": 0,
            "peak_current_a": 0,
            "max_current_a": 0,
            "partial": False,
            "note": "neutral section; trains coast through",
        }
    section_intervals = [
        section_interval
        for section_interval in _service_demand(store, section_demand_day.isoformat())
        if section_interval["section_id"] == section_demand_target.section_id
    ]
    section_peak_kw = _peak_kw(section_intervals)
    section_peak_a = (
        round(section_peak_kw * 1000 / section_demand_target.voltage_v)
        if section_demand_target.voltage_v
        else 0
    )
    return {
        "electrical": section_demand_target.code,
        "kind": section_demand_target.kind,
        "section": section_demand_target.section,
        "status": section_demand_target.status,
        "date": section_demand_day.isoformat(),
        "voltage_v": section_demand_target.voltage_v,
        "max_current_a": section_demand_target.max_current_a,
        "peak_demand_kw": section_peak_kw,
        "peak_current_a": section_peak_a,
        "current_headroom_a": section_demand_target.max_current_a - section_peak_a,
        "services": sorted(
            {str(section_interval["service"]) for section_interval in section_intervals}
        ),
        "over_current": section_peak_a > section_demand_target.max_current_a,
        "partial": section_peak_a > section_demand_target.max_current_a
        or not section_demand_target.live,
    }


def capacity_board(store: Store, *, on_date: str) -> values.Report:
    """Every feeder's peak demand on a day, tightest firm headroom first."""
    capacity_board_day = values.on_day(on_date)
    capacity_board_entries = [
        feeder_demand(
            store, capacity_board_feeder.code, on_date=capacity_board_day.isoformat()
        )
        for capacity_board_feeder in power_feeders.list_feeders(store)
        if capacity_board_feeder.status != "retired"
    ]
    capacity_board_entries.sort(
        key=lambda capacity_board_entry: records.as_int(
            capacity_board_entry["firm_headroom_kw"]
        )
    )
    return {
        "date": capacity_board_day.isoformat(),
        "feeders": capacity_board_entries,
        "count": len(capacity_board_entries),
        "partial": any(
            bool(capacity_board_entry["partial"])
            for capacity_board_entry in capacity_board_entries
        ),
    }


@values.range_report
def regen_account(store: Store, regen_start: date, regen_end: date) -> values.Report:
    """Regenerative-braking credit over a range, by unit and total.

    Gross, regenerated and net milli-kWh come from the frozen
    consumption records; the credit is priced at the current
    electric rate and carbon factor, stated in the answer so the
    valuation basis is never ambiguous.
    """
    regen_electric_rate = energy.get_rate(store, "electric")
    regen_unit_rows = store.fetchall(
        "SELECT u.code AS unit, COUNT(*) AS records, "
        "SUM(c.quantity_milli) AS gross_milli, "
        "SUM(c.regenerated_milli) AS regenerated_milli, "
        "SUM(c.quantity_milli - c.regenerated_milli) AS net_milli, "
        "SUM(c.cost_cents) AS cost_cents, SUM(c.carbon_grams) AS carbon_grams "
        "FROM energy_consumption c JOIN services s ON s.id = c.service_id "
        "JOIN stock_units u ON u.id = c.unit_id "
        "WHERE c.kind = 'electric' AND s.service_date BETWEEN ? AND ? "
        "GROUP BY u.code ORDER BY regenerated_milli DESC, u.code",
        (regen_start.isoformat(), regen_end.isoformat()),
    )
    regen_entries: list[values.Report] = []
    for regen_unit_row in regen_unit_rows:
        unit_gross_milli = int(regen_unit_row["gross_milli"] or 0)
        unit_regen_milli = int(regen_unit_row["regenerated_milli"] or 0)
        regen_entries.append(
            {
                "unit": regen_unit_row["unit"],
                "records": int(regen_unit_row["records"]),
                "gross_kwh": values.format_milli(unit_gross_milli),
                "regenerated_kwh": values.format_milli(unit_regen_milli),
                "net_kwh": values.format_milli(int(regen_unit_row["net_milli"] or 0)),
                "regen_share_percent": round(
                    unit_regen_milli * 100 / unit_gross_milli, 1
                )
                if unit_gross_milli
                else 0.0,
                "credit_cents": (
                    unit_regen_milli * regen_electric_rate.price_cents_per_unit + 500
                )
                // 1000,
                "carbon_saved_grams": (
                    unit_regen_milli * regen_electric_rate.carbon_grams_per_unit + 500
                )
                // 1000,
                "cost_cents": int(regen_unit_row["cost_cents"] or 0),
            }
        )
    account_gross_milli = sum(
        int(regen_unit_row["gross_milli"] or 0) for regen_unit_row in regen_unit_rows
    )
    account_regen_milli = sum(
        int(regen_unit_row["regenerated_milli"] or 0)
        for regen_unit_row in regen_unit_rows
    )
    return {
        "rate_price_cents_per_kwh": regen_electric_rate.price_cents_per_unit,
        "rate_carbon_grams_per_kwh": regen_electric_rate.carbon_grams_per_unit,
        "gross_kwh": values.format_milli(account_gross_milli),
        "regenerated_kwh": values.format_milli(account_regen_milli),
        "regen_share_percent": round(account_regen_milli * 100 / account_gross_milli, 1)
        if account_gross_milli
        else 0.0,
        "credit_cents": (
            account_regen_milli * regen_electric_rate.price_cents_per_unit + 500
        )
        // 1000,
        "credit": values.format_money(
            (account_regen_milli * regen_electric_rate.price_cents_per_unit + 500)
            // 1000
        ),
        "carbon_saved_kg": round(
            (
                (account_regen_milli * regen_electric_rate.carbon_grams_per_unit + 500)
                // 1000
            )
            / 1000,
            3,
        ),
        "by_unit": regen_entries,
        "partial": False,
    }

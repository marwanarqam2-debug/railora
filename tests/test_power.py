"""Electrification and traction power: register to health index."""

from __future__ import annotations

import tempfile
import unittest
from typing import Any

from railora import (
    assets,
    disruptions,
    electrification,
    energy,
    incidents,
    observability,
    possessions,
    power_capacity,
    power_compatibility,
    power_events,
    power_feeders,
    power_permits,
    power_reference,
    power_reports,
    scheduling,
    stock,
    structures,
    timetable,
)
from railora.values import parse_clock
from railora_fixtures import DAY, RailoraTestCase, build_network, table_names, upgraded_store


class PowerTestCase(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)

    def feeder(self, code: str = "FDR1", **kwargs: Any) -> power_feeders.FeederStation:
        fields: dict[str, Any] = {
            "name": "Alpine feeder",
            "station_code": "ALP",
            "supply_voltage_v": 25000,
            "capacity_kw": 20000,
            "firm_capacity_kw": 12000,
        }
        return power_feeders.register_feeder(self.store, "sam", code, **{**fields, **kwargs})

    def ole(self, code: str = "OLE1", **kwargs: Any) -> electrification.ElectricalSection:
        if not kwargs.get("skip_feeder"):
            self.feeder()
        fields: dict[str, Any] = {
            "kind": "overhead",
            "name": "Alpine OLE",
            "section_from": "ALP",
            "section_to": "BRK",
            "start_chainage_m": 0,
            "end_chainage_m": 9000,
            "feeder_code": "FDR1",
            "voltage_v": 25000,
            "max_current_a": 2000,
            "contact_height_mm": 5600,
        }
        fields.update({k: v for k, v in kwargs.items() if k != "skip_feeder"})
        return electrification.register_electrical(self.store, "sam", code, **fields)

    def neutral(self, code: str = "NEU1") -> electrification.ElectricalSection:
        return electrification.register_electrical(
            self.store,
            "sam",
            code,
            kind="neutral",
            name="Neutral gap",
            section_from="ALP",
            section_to="BRK",
            start_chainage_m=9000,
            end_chainage_m=9200,
        )

    def emu(self, code: str = "EMU1", **kwargs: Any) -> stock.StockUnit:
        fields: dict[str, Any] = {
            "kind": "emu",
            "power": "electric",
            "home_station": "ALP",
            "seats": 200,
            "collector_kind": "pantograph",
            "supply_voltage_v": 25000,
            "max_current_a": 800,
            "rated_power_kw": 3000,
            "height_mm": 3900,
            "regenerative": True,
        }
        return stock.add_unit(self.store, "sam", code, **{**fields, **kwargs})

    def approved_possession(self) -> possessions.Possession:
        possession = self.propose_possession()
        return possessions.transition_possession(self.store, "pat", possession.id, "approved")

    def electric_service(
        self, code: str = "IC1", dep: str = "09:00", platform: int = 1, reverse: bool = False
    ) -> timetable.Service:
        origin, destination = ("BRK", "ALP") if reverse else ("ALP", "BRK")
        timetable.create_service(self.store, "sam", code, DAY)
        timetable.add_stop(
            self.store,
            "sam",
            code,
            DAY,
            origin,
            departure_min=parse_clock(dep),
            platform=platform,
        )
        timetable.add_stop(
            self.store,
            "sam",
            code,
            DAY,
            destination,
            arrival_min=parse_clock(dep) + 15,
            platform=platform,
        )
        return scheduling.transition_service(self.store, "sam", code, DAY, "published")


class FeederTests(PowerTestCase):
    def test_register_and_present(self) -> None:
        feeder = self.feeder(commissioned_on="2020-01-01", condition_grade="good")
        self.assertEqual(feeder.firm_percent, 60.0)
        payload = feeder.to_dict()
        self.assertEqual(payload["firm_percent"], 60.0)
        self.assertEqual(payload["electrical_sections"], 0)
        self.assertEqual(power_feeders.get_feeder(self.store, "FDR1").code, "FDR1")
        self.assertEqual(len(power_feeders.list_feeders(self.store, status="active")), 1)
        self.assertEqual(power_feeders.list_feeders(self.store, station_code="BRK"), [])

    def test_firm_above_capacity_refused(self) -> None:
        with self.assert_error("feeder_firm_capacity"):
            self.feeder(firm_capacity_kw=21000)

    def test_duplicate_feeder_refused(self) -> None:
        self.feeder()
        with self.assert_error("feeder_exists"):
            self.feeder()

    def test_unknown_station_refused(self) -> None:
        with self.assert_error("station_not_found"):
            self.feeder(station_code="ZZZ")

    def test_status_flow_needs_reason(self) -> None:
        self.feeder()
        with self.assert_error("feeder_reason"):
            power_feeders.set_feeder_status(self.store, "sam", "FDR1", "offline")
        offline = power_feeders.set_feeder_status(
            self.store, "sam", "FDR1", "offline", reason="transformer fault"
        )
        self.assertEqual(offline.status, "offline")
        restored = power_feeders.set_feeder_status(self.store, "sam", "FDR1", "active")
        self.assertEqual(restored.status, "active")

    def test_retire_in_use_refused(self) -> None:
        self.ole()
        with self.assert_error("feeder_in_use"):
            power_feeders.set_feeder_status(self.store, "sam", "FDR1", "retired")

    def test_retire_unused_feeder(self) -> None:
        self.feeder()
        retired = power_feeders.set_feeder_status(self.store, "sam", "FDR1", "retired")
        self.assertEqual(retired.status, "retired")
        with self.assert_error("illegal_transition"):
            power_feeders.set_feeder_status(self.store, "sam", "FDR1", "active")


class ElectricalSectionTests(PowerTestCase):
    def test_register_overhead_neutral_third_rail(self) -> None:
        ole = self.ole()
        self.assertEqual(ole.length_m, 9000)
        self.assertTrue(ole.live)
        neutral = self.neutral()
        self.assertFalse(neutral.live)
        self.feeder(
            "FDR2",
            station_code="BRK",
            supply_voltage_v=750,
            capacity_kw=8000,
            firm_capacity_kw=5000,
        )
        rail = electrification.register_electrical(
            self.store,
            "sam",
            "TR1",
            kind="third_rail",
            name="Brook third rail",
            section_from="ALP",
            section_to="BRK",
            start_chainage_m=9200,
            end_chainage_m=18400,
            feeder_code="FDR2",
            voltage_v=750,
            max_current_a=4000,
        )
        self.assertEqual(rail.kind, "third_rail")
        listed = electrification.list_electrical(self.store, kind="overhead")
        self.assertEqual([row.code for row in listed], ["OLE1"])
        dated = ole.dated_dict(__import__("datetime").date(2026, 12, 24))
        self.assertFalse(dated["needs_attention"])

    def test_non_electrified_section_refused(self) -> None:
        self.feeder()
        with self.assert_error("section_not_electrified"):
            electrification.register_electrical(
                self.store,
                "sam",
                "OLE9",
                kind="overhead",
                name="Carden OLE",
                section_from="BRK",
                section_to="CRD",
                start_chainage_m=0,
                end_chainage_m=1000,
                feeder_code="FDR1",
                voltage_v=25000,
                max_current_a=1000,
                contact_height_mm=5600,
            )

    def test_chainage_overrun_and_order_refused(self) -> None:
        with self.assert_error("electrical_chainage"):
            self.ole(end_chainage_m=99999)
        with self.assert_error("electrical_chainage"):
            self.ole(skip_feeder=True, start_chainage_m=9000, end_chainage_m=9000)

    def test_neutral_with_supply_refused(self) -> None:
        with self.assert_error("neutral_supply"):
            electrification.register_electrical(
                self.store,
                "sam",
                "NEU9",
                kind="neutral",
                name="Bad neutral",
                section_from="ALP",
                section_to="BRK",
                start_chainage_m=0,
                end_chainage_m=200,
                voltage_v=25000,
            )

    def test_live_section_shape_refused(self) -> None:
        self.feeder()
        base: dict[str, Any] = {
            "kind": "overhead",
            "name": "OLE",
            "section_from": "ALP",
            "section_to": "BRK",
            "start_chainage_m": 0,
            "end_chainage_m": 1000,
        }
        with self.assert_error("electrical_feeder"):
            electrification.register_electrical(self.store, "sam", "OLE2", **base)
        with self.assert_error("electrical_contact"):
            electrification.register_electrical(
                self.store,
                "sam",
                "OLE2",
                **base,
                feeder_code="FDR1",
                voltage_v=25000,
                max_current_a=1000,
            )
        with self.assert_error("feeder_voltage"):
            electrification.register_electrical(
                self.store,
                "sam",
                "OLE2",
                **base,
                feeder_code="FDR1",
                voltage_v=15000,
                max_current_a=1000,
                contact_height_mm=5600,
            )

    def test_overlap_same_kind_refused(self) -> None:
        self.ole()
        with self.assert_error("electrical_overlap"):
            self.ole("OLE2", skip_feeder=True, start_chainage_m=8000, end_chainage_m=10000)

    def test_asset_link_must_be_overhead_line_on_section(self) -> None:
        assets.register_asset(
            self.store,
            "sam",
            "OLEA1",
            kind="overhead_line",
            name="OLE asset",
            section_from="ALP",
            section_to="BRK",
            installed_on="2020-01-01",
        )
        ole = self.ole(asset_code="OLEA1")
        self.assertEqual(ole.asset_code, "OLEA1")
        assets.register_asset(
            self.store,
            "sam",
            "RAIL1",
            kind="rail",
            name="Rail asset",
            section_from="ALP",
            section_to="BRK",
            installed_on="2020-01-01",
        )
        with self.assert_error("electrical_asset"):
            self.ole(
                "OLE3",
                skip_feeder=True,
                start_chainage_m=10000,
                end_chainage_m=12000,
                asset_code="RAIL1",
            )

    def test_status_flow(self) -> None:
        self.ole()
        with self.assert_error("electrical_reason"):
            electrification.set_electrical_status(self.store, "sam", "OLE1", "isolated")
        isolated = electrification.set_electrical_status(
            self.store, "sam", "OLE1", "isolated", reason="planned work"
        )
        self.assertFalse(isolated.live)
        back = electrification.set_electrical_status(self.store, "sam", "OLE1", "energised")
        self.assertTrue(back.live)
        retired = electrification.set_electrical_status(self.store, "sam", "OLE1", "retired")
        self.assertEqual(retired.status, "retired")
        with self.assert_error("electrical_retired"):
            electrification.live_electrical(self.store, "OLE1", "isolated")


class CompatibilityTests(PowerTestCase):
    def test_compatible_unit_passes(self) -> None:
        self.ole()
        self.emu()
        answer = power_compatibility.check_unit(self.store, "OLE1", "EMU1")
        self.assertTrue(answer["ok"])
        self.assertFalse(answer["partial"])

    def test_incompatible_units_named(self) -> None:
        self.ole()
        self.neutral()
        stock.add_unit(
            self.store, "sam", "DMU1", kind="dmu", power="diesel", home_station="ALP", seats=80
        )
        answer = power_compatibility.check_unit(self.store, "OLE1", "DMU1")
        self.assertFalse(answer["ok"])
        self.assertIn("diesel", str(answer["problems"]))
        self.emu("EMU2", supply_voltage_v=15000, max_current_a=3000)
        answer = power_compatibility.check_unit(self.store, "OLE1", "EMU2")
        problems = str(answer["problems"])
        self.assertIn("15000V", problems)
        self.assertIn("3000A", problems)
        self.emu("EMU3", collector_kind="third_rail_shoe")
        answer = power_compatibility.check_unit(self.store, "OLE1", "EMU3")
        self.assertIn("third_rail_shoe", str(answer["problems"]))
        self.emu(
            "EMU4",
            collector_kind="none",
            supply_voltage_v=0,
            max_current_a=0,
            rated_power_kw=0,
            regenerative=False,
        )
        answer = power_compatibility.check_unit(self.store, "OLE1", "EMU4")
        self.assertIn("states no supply voltage", str(answer["problems"]))
        answer = power_compatibility.check_unit(self.store, "NEU1", "EMU4")
        self.assertIn("neutral", str(answer["problems"]))

    def test_dead_section_fails_unit(self) -> None:
        self.ole()
        self.emu()
        electrification.set_electrical_status(self.store, "sam", "OLE1", "isolated", reason="work")
        answer = power_compatibility.check_unit(self.store, "OLE1", "EMU1")
        self.assertFalse(answer["ok"])
        self.assertIn("isolated", str(answer["problems"]))

    def test_clearance_against_structures(self) -> None:
        self.ole()
        structures.register_structure(
            self.store,
            "sam",
            "BRG1",
            kind="bridge",
            name="Low bridge",
            section_from="ALP",
            section_to="BRK",
            chainage_m=3000,
            length_m=120,
            span_m=90,
            clearance_mm=5700,
            max_axle_tenths_t=225,
        )
        structures.register_structure(
            self.store,
            "sam",
            "BRG2",
            kind="bridge",
            name="High bridge",
            section_from="ALP",
            section_to="BRK",
            chainage_m=12000,
            length_m=120,
            span_m=90,
            clearance_mm=6500,
            max_axle_tenths_t=225,
        )
        answer = power_compatibility.clearance_check(self.store, "OLE1")
        self.assertFalse(answer["ok"])
        self.assertEqual(len(answer["structures"]), 1)  # type: ignore[arg-type]
        self.assertIn("100mm", str(answer["problems"]))

    def test_clearance_third_rail_note(self) -> None:
        self.neutral()
        answer = power_compatibility.clearance_check(self.store, "NEU1")
        self.assertTrue(answer["ok"])
        self.assertIn("no overhead", str(answer["note"]))


class PermitTests(PowerTestCase):
    def test_permit_lifecycle_second_person(self) -> None:
        self.ole()
        possession = self.approved_possession()
        permit = power_permits.request_permit(
            self.store, "sam", "OLE1", possession.id, reason="wire renewal"
        )
        self.assertEqual(permit.status, "requested")
        with self.assert_error("segregation_of_duties"):
            power_permits.transition_permit(self.store, "sam", permit.reference, "approved")
        approved = power_permits.transition_permit(self.store, "pat", permit.reference, "approved")
        self.assertEqual(approved.approved_by, "pat")
        with self.assert_error("permit_unearthed"):
            power_permits.transition_permit(
                self.store,
                "sam",
                permit.reference,
                "active",
                earth_points=0,
                on_date=DAY,
                at_min=parse_clock("22:05"),
            )
        active = power_permits.transition_permit(
            self.store,
            "sam",
            permit.reference,
            "active",
            earth_points=3,
            on_date=DAY,
            at_min=parse_clock("22:05"),
        )
        self.assertEqual(active.earth_points, 3)
        self.assertEqual(electrification.get_electrical(self.store, "OLE1").status, "isolated")
        with self.assert_error("electrical_permit_live"):
            electrification.set_electrical_status(self.store, "sam", "OLE1", "energised")
        with self.assert_error("segregation_of_duties"):
            power_permits.transition_permit(
                self.store,
                "sam",
                permit.reference,
                "surrendered",
                on_date=DAY,
                at_min=parse_clock("23:00"),
            )
        surrendered = power_permits.transition_permit(
            self.store,
            "pat",
            permit.reference,
            "surrendered",
            on_date=DAY,
            at_min=parse_clock("23:00"),
        )
        self.assertEqual(surrendered.status, "surrendered")
        self.assertEqual(electrification.get_electrical(self.store, "OLE1").status, "energised")
        listed = power_permits.list_permits(
            self.store, electrical_code="OLE1", status="surrendered"
        )
        self.assertEqual(len(listed), 1)

    def test_permit_wrong_section_and_neutral_refused(self) -> None:
        self.ole()
        self.neutral()
        other = self.propose_possession(from_code="BRK", to_code="CRD")
        with self.assert_error("permit_possession_section"):
            power_permits.request_permit(self.store, "sam", "OLE1", other.id, reason="work")
        possession = self.propose_possession()
        with self.assert_error("permit_neutral"):
            power_permits.request_permit(self.store, "sam", "NEU1", possession.id, reason="work")

    def test_permit_activation_needs_approved_possession(self) -> None:
        self.ole()
        possession = self.propose_possession()
        permit = power_permits.request_permit(
            self.store, "sam", "OLE1", possession.id, reason="work"
        )
        power_permits.transition_permit(self.store, "pat", permit.reference, "approved")
        with self.assert_error("permit_possession_state"):
            power_permits.transition_permit(
                self.store,
                "sam",
                permit.reference,
                "active",
                earth_points=2,
                on_date=DAY,
                at_min=parse_clock("22:05"),
            )
        cancelled = power_permits.transition_permit(
            self.store, "sam", permit.reference, "cancelled"
        )
        self.assertEqual(cancelled.status, "cancelled")


class EventTests(PowerTestCase):
    def test_dewirement_darkens_and_restore_reenergises(self) -> None:
        self.ole()
        self.electric_service()
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="other",
            severity="major",
            delay_min=45,
            description="Wire down at Alpine",
        )
        disruption = disruptions.declare_disruption(
            self.store,
            "sam",
            cause="power_failure",
            severity="severe",
            title="OLE dewirement",
            declared_on=DAY,
            declared_min=parse_clock("09:10"),
            section_from="ALP",
            section_to="BRK",
        )
        event = power_events.record_event(
            self.store,
            "sam",
            "OLE1",
            kind="dewirement",
            occurred_on=DAY,
            occurred_min=parse_clock("09:05"),
            severity="critical",
            delay_min=45,
            incident_id=incident.id,
            disruption_reference=disruption.reference,
            description="Contact wire down across both tracks",
        )
        self.assertEqual(event.disruption_reference, disruption.reference)
        self.assertEqual(electrification.get_electrical(self.store, "OLE1").status, "isolated")
        board = power_events.degraded_working(self.store, on_date=DAY)
        self.assertTrue(board["partial"])
        self.assertIn("no electric trains", str(board["degraded_sections"]))
        power_events.transition_event(self.store, "sam", event.reference, "investigating")
        restored = power_events.transition_event(
            self.store,
            "sam",
            event.reference,
            "restored",
            on_date=DAY,
            at_min=parse_clock("11:05"),
        )
        self.assertEqual(restored.outage_minutes, 120)
        self.assertEqual(electrification.get_electrical(self.store, "OLE1").status, "energised")
        closed = power_events.transition_event(self.store, "sam", event.reference, "closed")
        self.assertEqual(closed.status, "closed")

    def test_trip_degrades_only(self) -> None:
        self.ole()
        event = power_events.record_event(
            self.store,
            "sam",
            "OLE1",
            kind="trip",
            occurred_on=DAY,
            occurred_min=600,
            severity="minor",
        )
        self.assertEqual(electrification.get_electrical(self.store, "OLE1").status, "degraded")
        power_events.transition_event(
            self.store, "sam", event.reference, "restored", on_date=DAY, at_min=660
        )
        self.assertEqual(electrification.get_electrical(self.store, "OLE1").status, "energised")

    def test_event_kind_must_suit_section(self) -> None:
        self.neutral()
        with self.assert_error("event_kind_section"):
            power_events.record_event(
                self.store,
                "sam",
                "NEU1",
                kind="dewirement",
                occurred_on=DAY,
                occurred_min=600,
                severity="major",
                description="wire down",
            )

    def test_critical_event_needs_description(self) -> None:
        self.ole()
        with self.assert_error("event_description"):
            power_events.record_event(
                self.store,
                "sam",
                "OLE1",
                kind="outage",
                occurred_on=DAY,
                occurred_min=600,
                severity="critical",
            )

    def test_event_unknown_links_refused(self) -> None:
        self.ole()
        with self.assert_error("incident_not_found"):
            power_events.record_event(
                self.store,
                "sam",
                "OLE1",
                kind="trip",
                occurred_on=DAY,
                occurred_min=600,
                severity="minor",
                incident_id=999,
            )
        with self.assert_error("disruption_not_found"):
            power_events.record_event(
                self.store,
                "sam",
                "OLE1",
                kind="trip",
                occurred_on=DAY,
                occurred_min=600,
                severity="minor",
                disruption_reference="DZZZZZZZZ",
            )


class CapacityTests(PowerTestCase):
    def test_feeder_demand_peak_and_headroom(self) -> None:
        self.ole()
        self.emu()
        self.emu("EMU2")
        self.electric_service("IC1", "09:00")
        self.electric_service("IC2", "09:05", platform=2, reverse=True)
        stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")
        stock.assign_unit(self.store, "sam", "IC2", DAY, "EMU2")
        demand = power_capacity.feeder_demand(self.store, "FDR1", on_date=DAY)
        self.assertEqual(demand["peak_demand_kw"], 6000)
        self.assertEqual(demand["firm_headroom_kw"], 6000)
        self.assertFalse(demand["over_firm"])
        board = power_capacity.capacity_board(self.store, on_date=DAY)
        self.assertEqual(board["count"], 1)

    def test_over_firm_and_unstated_rated_flagged(self) -> None:
        self.ole()
        power_feeders.set_feeder_status(
            self.store, "sam", "FDR1", "degraded", reason="one transformer out"
        )
        self.emu(rated_power_kw=13000)
        self.electric_service()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")
        demand = power_capacity.feeder_demand(self.store, "FDR1", on_date=DAY)
        self.assertTrue(demand["over_firm"])
        self.assertTrue(demand["partial"])
        section_demand = power_capacity.electrical_demand(self.store, "OLE1", on_date=DAY)
        self.assertEqual(section_demand["peak_current_a"], 520)

    def test_neutral_demand_is_zero(self) -> None:
        self.neutral()
        demand = power_capacity.electrical_demand(self.store, "NEU1", on_date=DAY)
        self.assertEqual(demand["peak_demand_kw"], 0)
        self.assertFalse(demand["partial"])

    def test_regen_account(self) -> None:
        self.ole()
        self.emu()
        self.electric_service()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")
        energy.record_consumption(
            self.store,
            "sam",
            "IC1",
            DAY,
            "EMU1",
            quantity_milli=500_000,
            regenerated_milli=100_000,
        )
        account = power_capacity.regen_account(self.store, DAY, DAY)
        self.assertEqual(account["regenerated_kwh"], "100.000")
        self.assertEqual(account["regen_share_percent"], 20.0)
        self.assertGreater(int(account["credit_cents"]), 0)  # type: ignore[arg-type]
        self.assertEqual(len(account["by_unit"]), 1)  # type: ignore[arg-type]


class PantographTests(PowerTestCase):
    def inspect(self, **kwargs: Any) -> power_capacity.PantographInspection:
        fields: dict[str, Any] = {
            "inspected_on": DAY,
            "inspector": "Ivy Engineer",
            "carbon_tenths_mm": 85,
            "uplift_force_n": 90,
            "condition_grade": "good",
            "result": "pass",
        }
        return power_capacity.record_pantograph(self.store, "sam", "EMU1", **{**fields, **kwargs})

    def test_pass_inspection_and_due(self) -> None:
        self.emu()
        due = power_capacity.pantograph_due(self.store, DAY)
        self.assertEqual(due["count"], 1)
        inspection = self.inspect()
        self.assertEqual(inspection.carbon_mm, 8.5)
        self.assertEqual(inspection.next_due_on, "2027-03-24")
        due = power_capacity.pantograph_due(self.store, DAY)
        self.assertEqual(due["count"], 0)
        listed = power_capacity.list_pantographs(self.store, unit_code="EMU1", result="pass")
        self.assertEqual(len(listed), 1)

    def test_thin_carbon_cannot_pass(self) -> None:
        self.emu()
        with self.assert_error("pantograph_result"):
            self.inspect(carbon_tenths_mm=25)
        with self.assert_error("pantograph_result"):
            self.inspect(carbon_tenths_mm=50, result="pass")
        with self.assert_error("pantograph_findings"):
            self.inspect(carbon_tenths_mm=50, result="monitor")

    def test_fail_removes_unit_from_service(self) -> None:
        self.emu()
        inspection = self.inspect(
            carbon_tenths_mm=20,
            result="fail",
            condition_grade="critical",
            findings="Carbon strip worn through to the holder",
        )
        self.assertEqual(inspection.result, "fail")
        self.assertEqual(stock.get_unit(self.store, "EMU1").status, "maintenance")
        due = power_capacity.pantograph_due(self.store, DAY)
        self.assertEqual(due["count"], 1)

    def test_diesel_unit_has_no_pantograph(self) -> None:
        stock.add_unit(
            self.store, "sam", "DMU1", kind="dmu", power="diesel", home_station="ALP", seats=80
        )
        with self.assert_error("pantograph_unit"):
            power_capacity.record_pantograph(
                self.store,
                "sam",
                "DMU1",
                inspected_on=DAY,
                inspector="Ivy",
                carbon_tenths_mm=85,
                uplift_force_n=90,
                condition_grade="good",
                result="pass",
            )


class ReportTests(PowerTestCase):
    def test_health_snapshot_plan_report(self) -> None:
        self.ole(condition_grade="poor")
        self.neutral()
        self.emu()
        health = power_reports.health_index(self.store, "OLE1", on_date=DAY)
        self.assertLess(float(health["health_index"]), 100)
        register = power_reports.health_register(self.store, on_date=DAY)
        self.assertEqual(register["count"], 2)
        snapshot = power_reports.snapshot(self.store, on_date=DAY)
        self.assertEqual(snapshot["electrical_sections"], 2)
        self.assertEqual(snapshot["route_km_electrified"], 9.0)
        self.assertEqual(snapshot["poor_condition"], 1)
        plan = power_reports.power_plan(self.store, on_date=DAY, horizon_days=30)
        self.assertTrue(plan["partial"])
        power_events.record_event(
            self.store,
            "sam",
            "OLE1",
            kind="trip",
            occurred_on=DAY,
            occurred_min=600,
            severity="major",
            delay_min=12,
        )
        report = power_reports.power_report(self.store, DAY, DAY)
        self.assertEqual(report["events"], 1)
        self.assertEqual(report["delay_min"], 12)
        profile = power_reports.event_profile(self.store, DAY, DAY)
        self.assertEqual(profile["count"], 1)
        condition = power_reports.condition_profile(self.store, on_date=DAY)
        self.assertTrue(condition["partial"])

    def test_health_warnings_and_metrics(self) -> None:
        self.ole()
        power_events.record_event(
            self.store,
            "sam",
            "OLE1",
            kind="outage",
            occurred_on=DAY,
            occurred_min=600,
            severity="critical",
            description="Feeder breaker failed",
        )
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        self.assertEqual(warnings["open_power_events"], 1)  # type: ignore[index]
        self.assertEqual(warnings["critical_power_events"], 1)  # type: ignore[index]
        self.assertEqual(warnings["isolated_electrical_sections"], 1)  # type: ignore[index]
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_electrical_sections_by_status", metrics)
        self.assertIn("railora_power_events_by_kind", metrics)

    def test_reference_tables(self) -> None:
        self.assertIn("isolation_permits", power_reference.handbook_topics())
        entry = power_reference.handbook_entry("isolation_permits")
        self.assertIn("earth", str(entry["guidance"]).lower())
        found = power_reference.handbook_search("neutral")
        self.assertGreaterEqual(int(found["match_count"]), 1)
        self.assertIn("firm_capacity", power_reference.glossary_terms())
        glossary = power_reference.glossary()
        self.assertEqual(len(glossary["terms"]), len(power_reference.glossary_terms()))  # type: ignore[arg-type]
        self.assertGreaterEqual(int(power_reference.glossary_search("earth")["match_count"]), 1)
        standards = power_reference.standards()
        self.assertIn("pantograph_carbon", standards["standards"])  # type: ignore[operator]
        standard = power_reference.standard("pantograph_carbon")
        self.assertEqual(standard["fail_below_tenths_mm"], 30)
        self.assertGreaterEqual(int(power_reference.standard_search("carbon")["match_count"]), 1)
        self.assertIn("pantograph_carbon", power_reference.standard_names())

    def test_v55_database_upgrades_to_v56(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            upgraded = upgraded_store(directory, upto=55)
            try:
                self.assertEqual(upgraded.schema_version, 56)
                names = table_names(upgraded)
                self.assertTrue(
                    {
                        "feeder_stations",
                        "electrical_sections",
                        "isolation_permits",
                        "power_events",
                        "pantograph_inspections",
                    }
                    <= names
                )
            finally:
                upgraded.close()


if __name__ == "__main__":
    unittest.main()

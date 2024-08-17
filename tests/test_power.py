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
from railora_fixtures import (
    DAY,
    RailoraTestCase,
    build_network,
    table_names,
    upgraded_store,
)


class PowerTestCase(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)

    def feeder(self, code: str = "FDR1", **kwargs: Any) -> power_feeders.FeederStation:
        feeder_defaults: dict[str, Any] = {
            "name": "Alpine feeder",
            "station_code": "ALP",
            "supply_voltage_v": 25000,
            "capacity_kw": 20000,
            "firm_capacity_kw": 12000,
        }
        return power_feeders.register_feeder(
            self.store, "sam", code, **{**feeder_defaults, **kwargs}
        )

    def ole(
        self, code: str = "OLE1", **kwargs: Any
    ) -> electrification.ElectricalSection:
        if not kwargs.get("skip_feeder"):
            self.feeder()
        ole_defaults: dict[str, Any] = {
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
        ole_defaults.update({k: v for k, v in kwargs.items() if k != "skip_feeder"})
        return electrification.register_electrical(
            self.store, "sam", code, **ole_defaults
        )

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
        emu_defaults: dict[str, Any] = {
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
        return stock.add_unit(self.store, "sam", code, **{**emu_defaults, **kwargs})

    def approved_possession(self) -> possessions.Possession:
        possession = self.propose_possession()
        return possessions.transition_possession(
            self.store, "pat", possession.id, "approved"
        )

    def power_event(self, code: str = "OLE1", **kwargs: Any) -> power_events.PowerEvent:
        event_defaults: dict[str, Any] = {
            "kind": "trip",
            "occurred_on": DAY,
            "occurred_min": 600,
            "severity": "minor",
        }
        return power_events.record_event(
            self.store, "sam", code, **{**event_defaults, **kwargs}
        )

    def ole_status(self, code: str = "OLE1") -> str:
        return electrification.get_electrical(self.store, code).status

    def assign_emu1(self) -> None:
        stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")

    def record_regen(self, gross_milli: int, regen_milli: int) -> None:
        energy.record_consumption(
            self.store,
            "sam",
            "IC1",
            DAY,
            "EMU1",
            quantity_milli=gross_milli,
            regenerated_milli=regen_milli,
        )

    def electric_service(
        self,
        code: str = "IC1",
        dep: str = "09:00",
        platform: int = 1,
        reverse: bool = False,
    ) -> timetable.Service:
        origin, destination = ("BRK", "ALP") if reverse else ("ALP", "BRK")
        timetable.create_service(self.store, "sam", code, DAY)
        stops = (
            (origin, {"departure_min": parse_clock(dep)}),
            (destination, {"arrival_min": parse_clock(dep) + 15}),
        )
        for station_code, minute_kwargs in stops:
            timetable.add_stop(
                self.store,
                "sam",
                code,
                DAY,
                station_code,
                platform=platform,
                **minute_kwargs,
            )
        return scheduling.transition_service(self.store, "sam", code, DAY, "published")


class FeederTests(PowerTestCase):
    def test_register_and_present(self) -> None:
        register_and_feeder = self.feeder(
            commissioned_on="2020-01-01", condition_grade="good"
        )
        self.assertEqual(register_and_feeder.firm_percent, 60.0)
        payload = register_and_feeder.to_dict()
        self.assertEqual(payload["firm_percent"], 60.0)
        self.assertEqual(payload["electrical_sections"], 0)
        self.assertEqual(power_feeders.get_feeder(self.store, "FDR1").code, "FDR1")
        self.assertEqual(
            len(power_feeders.list_feeders(self.store, status="active")), 1
        )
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
        status_flow_offline = power_feeders.set_feeder_status(
            self.store, "sam", "FDR1", "offline", reason="transformer fault"
        )
        self.assertEqual(status_flow_offline.status, "offline")
        status_flow_restored = power_feeders.set_feeder_status(
            self.store, "sam", "FDR1", "active"
        )
        self.assertEqual(status_flow_restored.status, "active")

    def test_retire_in_use_refused(self) -> None:
        self.ole()
        with self.assert_error("feeder_in_use"):
            power_feeders.set_feeder_status(self.store, "sam", "FDR1", "retired")

    def test_retire_unused_feeder(self) -> None:
        self.feeder()
        retire_unused_retired = power_feeders.set_feeder_status(
            self.store, "sam", "FDR1", "retired"
        )
        self.assertEqual(retire_unused_retired.status, "retired")
        with self.assert_error("illegal_transition"):
            power_feeders.set_feeder_status(self.store, "sam", "FDR1", "active")


class ElectricalSectionTests(PowerTestCase):
    def test_register_overhead_neutral_third_rail(self) -> None:
        register_overhead_ole = self.ole()
        self.assertEqual(register_overhead_ole.length_m, 9000)
        self.assertTrue(register_overhead_ole.live)
        register_overhead_neutral = self.neutral()
        self.assertFalse(register_overhead_neutral.live)
        self.feeder(
            "FDR2",
            station_code="BRK",
            supply_voltage_v=750,
            capacity_kw=8000,
            firm_capacity_kw=5000,
        )
        register_overhead_rail = electrification.register_electrical(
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
        self.assertEqual(register_overhead_rail.kind, "third_rail")
        register_overhead_listed = electrification.list_electrical(
            self.store, kind="overhead"
        )
        self.assertEqual(
            [
                register_overhead_row.code
                for register_overhead_row in register_overhead_listed
            ],
            ["OLE1"],
        )
        register_overhead_dated = register_overhead_ole.dated_dict(
            __import__("datetime").date(2026, 12, 24)
        )
        self.assertFalse(register_overhead_dated["needs_attention"])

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

        def attempt_ole2(**extra: Any) -> electrification.ElectricalSection:
            return electrification.register_electrical(
                self.store, "sam", "OLE2", **{**base, **extra}
            )

        with self.assert_error("electrical_feeder"):
            attempt_ole2()
        with self.assert_error("electrical_contact"):
            attempt_ole2(feeder_code="FDR1", voltage_v=25000, max_current_a=1000)
        with self.assert_error("feeder_voltage"):
            attempt_ole2(
                feeder_code="FDR1",
                voltage_v=15000,
                max_current_a=1000,
                contact_height_mm=5600,
            )

    def test_overlap_same_kind_refused(self) -> None:
        self.ole()
        with self.assert_error("electrical_overlap"):
            self.ole(
                "OLE2", skip_feeder=True, start_chainage_m=8000, end_chainage_m=10000
            )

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
        asset_link_ole = self.ole(asset_code="OLEA1")
        self.assertEqual(asset_link_ole.asset_code, "OLEA1")
        assets.register_asset(
            self.store,
            "sam",
            "RAIL1",
            kind="rail",
            name="Running rail",
            section_from="ALP",
            section_to="BRK",
            installed_on="2019-06-01",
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
        status_flow_isolated = electrification.set_electrical_status(
            self.store, "sam", "OLE1", "isolated", reason="planned work"
        )
        self.assertFalse(status_flow_isolated.live)
        status_flow_back = electrification.set_electrical_status(
            self.store, "sam", "OLE1", "energised"
        )
        self.assertTrue(status_flow_back.live)
        status_flow_retired = electrification.set_electrical_status(
            self.store, "sam", "OLE1", "retired"
        )
        self.assertEqual(status_flow_retired.status, "retired")
        with self.assert_error("electrical_retired"):
            electrification.live_electrical(self.store, "OLE1", "isolated")


class CompatibilityTests(PowerTestCase):
    def test_compatible_unit_passes(self) -> None:
        self.ole()
        self.emu()
        compatible_unit_answer = power_compatibility.check_unit(
            self.store, "OLE1", "EMU1"
        )
        self.assertTrue(compatible_unit_answer["ok"])
        self.assertFalse(compatible_unit_answer["partial"])

    def test_incompatible_units_named(self) -> None:
        self.ole()
        self.neutral()
        stock.add_unit(
            self.store,
            "sam",
            "DMU1",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=80,
        )
        incompatible_units_answer = power_compatibility.check_unit(
            self.store, "OLE1", "DMU1"
        )
        self.assertFalse(incompatible_units_answer["ok"])
        self.assertIn("diesel", str(incompatible_units_answer["problems"]))
        self.emu("EMU2", supply_voltage_v=15000, max_current_a=3000)
        incompatible_units_answer = power_compatibility.check_unit(
            self.store, "OLE1", "EMU2"
        )
        incompatible_units_problems = str(incompatible_units_answer["problems"])
        self.assertIn("15000V", incompatible_units_problems)
        self.assertIn("3000A", incompatible_units_problems)
        self.emu("EMU3", collector_kind="third_rail_shoe")
        incompatible_units_answer = power_compatibility.check_unit(
            self.store, "OLE1", "EMU3"
        )
        self.assertIn("third_rail_shoe", str(incompatible_units_answer["problems"]))
        self.emu(
            "EMU4",
            collector_kind="none",
            supply_voltage_v=0,
            max_current_a=0,
            rated_power_kw=0,
            regenerative=False,
        )
        incompatible_units_answer = power_compatibility.check_unit(
            self.store, "OLE1", "EMU4"
        )
        self.assertIn(
            "states no supply voltage", str(incompatible_units_answer["problems"])
        )
        incompatible_units_answer = power_compatibility.check_unit(
            self.store, "NEU1", "EMU4"
        )
        self.assertIn("neutral", str(incompatible_units_answer["problems"]))

    def test_dead_section_fails_unit(self) -> None:
        self.ole()
        self.emu()
        electrification.set_electrical_status(
            self.store, "sam", "OLE1", "isolated", reason="work"
        )
        dead_section_answer = power_compatibility.check_unit(self.store, "OLE1", "EMU1")
        self.assertFalse(dead_section_answer["ok"])
        self.assertIn("isolated", str(dead_section_answer["problems"]))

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
        clearance_against_answer = power_compatibility.clearance_check(
            self.store, "OLE1"
        )
        self.assertFalse(clearance_against_answer["ok"])
        self.assertEqual(len(clearance_against_answer["structures"]), 1)  # type: ignore[arg-type]
        self.assertIn("100mm", str(clearance_against_answer["problems"]))

    def test_clearance_third_rail_note(self) -> None:
        self.neutral()
        clearance_third_answer = power_compatibility.clearance_check(self.store, "NEU1")
        self.assertTrue(clearance_third_answer["ok"])
        self.assertIn("no overhead", str(clearance_third_answer["note"]))


class PermitTests(PowerTestCase):
    def test_permit_lifecycle_second_person(self) -> None:
        self.ole()
        permit_lifecycle_possession = self.approved_possession()
        permit_lifecycle_permit = power_permits.request_permit(
            self.store,
            "sam",
            "OLE1",
            permit_lifecycle_possession.id,
            reason="wire renewal",
        )
        self.assertEqual(permit_lifecycle_permit.status, "requested")
        with self.assert_error("segregation_of_duties"):
            power_permits.transition_permit(
                self.store, "sam", permit_lifecycle_permit.reference, "approved"
            )
        permit_lifecycle_approved = power_permits.transition_permit(
            self.store, "pat", permit_lifecycle_permit.reference, "approved"
        )
        self.assertEqual(permit_lifecycle_approved.approved_by, "pat")
        with self.assert_error("permit_unearthed"):
            power_permits.transition_permit(
                self.store,
                "sam",
                permit_lifecycle_permit.reference,
                "active",
                earth_points=0,
                on_date=DAY,
                at_min=parse_clock("22:05"),
            )
        permit_lifecycle_active = power_permits.transition_permit(
            self.store,
            "sam",
            permit_lifecycle_permit.reference,
            "active",
            earth_points=3,
            on_date=DAY,
            at_min=parse_clock("22:05"),
        )
        self.assertEqual(permit_lifecycle_active.earth_points, 3)
        self.assertEqual(self.ole_status(), "isolated")
        with self.assert_error("electrical_permit_live"):
            electrification.set_electrical_status(
                self.store, "sam", "OLE1", "energised"
            )
        with self.assert_error("segregation_of_duties"):
            power_permits.transition_permit(
                self.store,
                "sam",
                permit_lifecycle_permit.reference,
                "surrendered",
                on_date=DAY,
                at_min=parse_clock("23:00"),
            )
        permit_lifecycle_surrendered = power_permits.transition_permit(
            self.store,
            "pat",
            permit_lifecycle_permit.reference,
            "surrendered",
            on_date=DAY,
            at_min=parse_clock("23:00"),
        )
        self.assertEqual(permit_lifecycle_surrendered.status, "surrendered")
        self.assertEqual(self.ole_status(), "energised")
        permit_lifecycle_listed = power_permits.list_permits(
            self.store, electrical_code="OLE1", status="surrendered"
        )
        self.assertEqual(len(permit_lifecycle_listed), 1)

    def test_permit_wrong_section_and_neutral_refused(self) -> None:
        self.ole()
        self.neutral()
        permit_wrong_other = self.propose_possession(from_code="BRK", to_code="CRD")
        with self.assert_error("permit_possession_section"):
            power_permits.request_permit(
                self.store, "sam", "OLE1", permit_wrong_other.id, reason="work"
            )
        permit_wrong_possession = self.propose_possession()
        with self.assert_error("permit_neutral"):
            power_permits.request_permit(
                self.store, "sam", "NEU1", permit_wrong_possession.id, reason="work"
            )

    def test_permit_activation_needs_approved_possession(self) -> None:
        self.ole()
        permit_activation_possession = self.propose_possession()
        permit_activation_permit = power_permits.request_permit(
            self.store, "sam", "OLE1", permit_activation_possession.id, reason="work"
        )
        power_permits.transition_permit(
            self.store, "pat", permit_activation_permit.reference, "approved"
        )
        with self.assert_error("permit_possession_state"):
            power_permits.transition_permit(
                self.store,
                "sam",
                permit_activation_permit.reference,
                "active",
                earth_points=2,
                on_date=DAY,
                at_min=parse_clock("22:05"),
            )
        permit_activation_cancelled = power_permits.transition_permit(
            self.store, "sam", permit_activation_permit.reference, "cancelled"
        )
        self.assertEqual(permit_activation_cancelled.status, "cancelled")


class EventTests(PowerTestCase):
    def test_dewirement_darkens_and_restore_reenergises(self) -> None:
        self.ole()
        self.electric_service()
        dewirement_darkens_incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="track",
            severity="major",
            delay_min=45,
            description="Wire down at Alpine",
        )
        dewirement_darkens_disruption = disruptions.declare_disruption(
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
        dewirement_darkens_event = power_events.record_event(
            self.store,
            "sam",
            "OLE1",
            kind="dewirement",
            occurred_on=DAY,
            occurred_min=parse_clock("09:05"),
            severity="critical",
            delay_min=45,
            incident_id=dewirement_darkens_incident.id,
            disruption_reference=dewirement_darkens_disruption.reference,
            description="Contact wire down across both tracks",
        )
        self.assertEqual(
            dewirement_darkens_event.disruption_reference,
            dewirement_darkens_disruption.reference,
        )
        self.assertEqual(self.ole_status(), "isolated")
        dewirement_darkens_board = power_events.degraded_working(
            self.store, on_date=DAY
        )
        self.assertTrue(dewirement_darkens_board["partial"])
        self.assertIn(
            "no electric trains", str(dewirement_darkens_board["degraded_sections"])
        )
        power_events.transition_event(
            self.store, "sam", dewirement_darkens_event.reference, "investigating"
        )
        dewirement_darkens_restored = power_events.transition_event(
            self.store,
            "sam",
            dewirement_darkens_event.reference,
            "restored",
            on_date=DAY,
            at_min=parse_clock("11:05"),
        )
        self.assertEqual(dewirement_darkens_restored.outage_minutes, 120)
        self.assertEqual(self.ole_status(), "energised")
        dewirement_darkens_closed = power_events.transition_event(
            self.store, "sam", dewirement_darkens_event.reference, "closed"
        )
        self.assertEqual(dewirement_darkens_closed.status, "closed")

    def test_trip_degrades_only(self) -> None:
        self.ole()
        trip_degrades_event = self.power_event()
        self.assertEqual(self.ole_status(), "degraded")
        power_events.transition_event(
            self.store,
            "sam",
            trip_degrades_event.reference,
            "restored",
            on_date=DAY,
            at_min=660,
        )
        self.assertEqual(self.ole_status(), "energised")

    def test_event_kind_must_suit_section(self) -> None:
        self.neutral()
        with self.assert_error("event_kind_section"):
            self.power_event(
                "NEU1", kind="dewirement", severity="major", description="wire down"
            )

    def test_critical_event_needs_description(self) -> None:
        self.ole()
        with self.assert_error("event_description"):
            self.power_event(kind="outage", severity="critical")

    def test_event_unknown_links_refused(self) -> None:
        self.ole()
        with self.assert_error("incident_not_found"):
            self.power_event(incident_id=999)
        with self.assert_error("disruption_not_found"):
            self.power_event(disruption_reference="DZZZZZZZZ")


class CapacityTests(PowerTestCase):
    def test_feeder_demand_peak_and_headroom(self) -> None:
        self.ole()
        self.emu()
        self.emu("EMU2")
        self.electric_service("IC1", "09:00")
        self.electric_service("IC2", "09:05", platform=2, reverse=True)
        self.assign_emu1()
        stock.assign_unit(self.store, "sam", "IC2", DAY, "EMU2")
        feeder_demand_demand = power_capacity.feeder_demand(
            self.store, "FDR1", on_date=DAY
        )
        self.assertEqual(feeder_demand_demand["peak_demand_kw"], 6000)
        self.assertEqual(feeder_demand_demand["firm_headroom_kw"], 6000)
        self.assertFalse(feeder_demand_demand["over_firm"])
        feeder_demand_board = power_capacity.capacity_board(self.store, on_date=DAY)
        self.assertEqual(feeder_demand_board["count"], 1)

    def test_over_firm_and_unstated_rated_flagged(self) -> None:
        self.ole()
        power_feeders.set_feeder_status(
            self.store, "sam", "FDR1", "degraded", reason="one transformer out"
        )
        self.emu(rated_power_kw=13000)
        self.electric_service()
        self.assign_emu1()
        over_firm_demand = power_capacity.feeder_demand(self.store, "FDR1", on_date=DAY)
        self.assertTrue(over_firm_demand["over_firm"])
        self.assertTrue(over_firm_demand["partial"])
        over_firm_section_demand = power_capacity.electrical_demand(
            self.store, "OLE1", on_date=DAY
        )
        self.assertEqual(over_firm_section_demand["peak_current_a"], 520)

    def test_neutral_demand_is_zero(self) -> None:
        self.neutral()
        neutral_demand_demand = power_capacity.electrical_demand(
            self.store, "NEU1", on_date=DAY
        )
        self.assertEqual(neutral_demand_demand["peak_demand_kw"], 0)
        self.assertFalse(neutral_demand_demand["partial"])

    def test_regen_account(self) -> None:
        self.ole()
        self.emu()
        self.electric_service()
        self.assign_emu1()
        self.record_regen(500_000, 100_000)
        regen_account_account = power_capacity.regen_account(self.store, DAY, DAY)
        self.assertEqual(regen_account_account["regenerated_kwh"], "100.000")
        self.assertEqual(regen_account_account["regen_share_percent"], 20.0)
        self.assertGreater(int(regen_account_account["credit_cents"]), 0)  # type: ignore[arg-type]
        self.assertEqual(len(regen_account_account["by_unit"]), 1)  # type: ignore[arg-type]


class PantographTests(PowerTestCase):
    def inspect(self, **kwargs: Any) -> power_capacity.PantographInspection:
        inspection_defaults: dict[str, Any] = {
            "inspected_on": DAY,
            "inspector": "Ivy Engineer",
            "carbon_tenths_mm": 85,
            "uplift_force_n": 90,
            "condition_grade": "good",
            "result": "pass",
        }
        return power_capacity.record_pantograph(
            self.store, "sam", "EMU1", **{**inspection_defaults, **kwargs}
        )

    def test_pass_inspection_and_due(self) -> None:
        self.emu()
        pass_inspection_due = power_capacity.pantograph_due(self.store, DAY)
        self.assertEqual(pass_inspection_due["count"], 1)
        pass_inspection_inspection = self.inspect()
        self.assertEqual(pass_inspection_inspection.carbon_mm, 8.5)
        self.assertEqual(pass_inspection_inspection.next_due_on, "2027-03-24")
        pass_inspection_due = power_capacity.pantograph_due(self.store, DAY)
        self.assertEqual(pass_inspection_due["count"], 0)
        pass_inspection_listed = power_capacity.list_pantographs(
            self.store, unit_code="EMU1", result="pass"
        )
        self.assertEqual(len(pass_inspection_listed), 1)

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
        fail_removes_inspection = self.inspect(
            carbon_tenths_mm=20,
            result="fail",
            condition_grade="critical",
            findings="Carbon strip worn through to the holder",
        )
        self.assertEqual(fail_removes_inspection.result, "fail")
        self.assertEqual(stock.get_unit(self.store, "EMU1").status, "maintenance")
        fail_removes_due = power_capacity.pantograph_due(self.store, DAY)
        self.assertEqual(fail_removes_due["count"], 1)

    def test_diesel_unit_has_no_pantograph(self) -> None:
        stock.add_unit(
            self.store,
            "sam",
            "DMU1",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=80,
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
        health_snapshot_health = power_reports.health_index(
            self.store, "OLE1", on_date=DAY
        )
        self.assertLess(float(health_snapshot_health["health_index"]), 100)
        health_snapshot_register = power_reports.health_register(
            self.store, on_date=DAY
        )
        self.assertEqual(health_snapshot_register["count"], 2)
        health_snapshot_snapshot = power_reports.snapshot(self.store, on_date=DAY)
        self.assertEqual(health_snapshot_snapshot["electrical_sections"], 2)
        self.assertEqual(health_snapshot_snapshot["route_km_electrified"], 9.0)
        self.assertEqual(health_snapshot_snapshot["poor_condition"], 1)
        health_snapshot_plan = power_reports.power_plan(
            self.store, on_date=DAY, horizon_days=30
        )
        self.assertTrue(health_snapshot_plan["partial"])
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
        health_snapshot_report = power_reports.power_report(self.store, DAY, DAY)
        self.assertEqual(health_snapshot_report["events"], 1)
        self.assertEqual(health_snapshot_report["delay_min"], 12)
        health_snapshot_profile = power_reports.event_profile(self.store, DAY, DAY)
        self.assertEqual(health_snapshot_profile["count"], 1)
        health_snapshot_condition = power_reports.condition_profile(
            self.store, on_date=DAY
        )
        self.assertTrue(health_snapshot_condition["partial"])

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
        health_warnings_health = observability.health(self.store, on_date=DAY)
        health_warnings_warnings = health_warnings_health["warnings"]
        self.assertEqual(health_warnings_warnings["open_power_events"], 1)  # type: ignore[index]
        self.assertEqual(health_warnings_warnings["critical_power_events"], 1)  # type: ignore[index]
        self.assertEqual(health_warnings_warnings["isolated_electrical_sections"], 1)  # type: ignore[index]
        health_warnings_metrics = observability.metrics_text(self.store)
        self.assertIn("railora_electrical_sections_by_status", health_warnings_metrics)
        self.assertIn("railora_power_events_by_kind", health_warnings_metrics)

    def test_reference_tables(self) -> None:
        self.assertIn("isolation_permits", power_reference.handbook_topics())
        reference_tables_entry = power_reference.handbook_entry("isolation_permits")
        self.assertIn("earth", str(reference_tables_entry["guidance"]).lower())
        reference_tables_found = power_reference.handbook_search("neutral")
        self.assertGreaterEqual(int(reference_tables_found["match_count"]), 1)
        self.assertIn("firm_capacity", power_reference.glossary_terms())
        reference_tables_glossary = power_reference.glossary()
        self.assertEqual(
            len(reference_tables_glossary["terms"]),
            len(power_reference.glossary_terms()),
        )  # type: ignore[arg-type]
        self.assertGreaterEqual(
            int(power_reference.glossary_search("earth")["match_count"]), 1
        )
        reference_tables_standards = power_reference.standards()
        self.assertIn("pantograph_carbon", reference_tables_standards["standards"])  # type: ignore[operator]
        reference_tables_standard = power_reference.standard("pantograph_carbon")
        self.assertEqual(reference_tables_standard["fail_below_tenths_mm"], 30)
        self.assertGreaterEqual(
            int(power_reference.standard_search("carbon")["match_count"]), 1
        )
        self.assertIn("pantograph_carbon", power_reference.standard_names())

    def test_v55_database_upgrades_through_v56(self) -> None:
        with tempfile.TemporaryDirectory() as v55_database_directory:
            v55_database_upgraded = upgraded_store(v55_database_directory, upto=55)
            try:
                self.assertEqual(v55_database_upgraded.schema_version, 64)
                v55_database_names = table_names(v55_database_upgraded)
                self.assertTrue(
                    {
                        "feeder_stations",
                        "electrical_sections",
                        "isolation_permits",
                        "power_events",
                        "pantograph_inspections",
                    }
                    <= v55_database_names
                )
            finally:
                v55_database_upgraded.close()


if __name__ == "__main__":
    unittest.main()

"""Tunnels, bridges and structures: register to health index."""

from __future__ import annotations

import unittest
from datetime import date
from typing import Any

from railora import (
    assets,
    incidents,
    observability,
    possessions,
    scheduling,
    stock,
    structure_events,
    structure_inspections,
    structure_reports,
    structure_restrictions,
    structure_systems,
    structures,
    timetable,
    weather,
)
from railora.values import parse_clock
from railora_fixtures import (
    DAY,
    RailoraTestCase,
    build_crossing,
    build_network,
    build_service,
    table_names,
    upgraded_store,
)


class StructureTestCase(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)

    def bridge(self, code: str = "BRG1", **kwargs: Any) -> structures.Structure:
        fields: dict[str, Any] = {
            "kind": "bridge",
            "name": "River Test Bridge",
            "section_from": "ALP",
            "section_to": "BRK",
            "chainage_m": 3000,
            "length_m": 120,
            "span_m": 90,
            "clearance_mm": 4800,
            "max_axle_tenths_t": 225,
            "watercourse": "River Test",
            "built_on": "1960-05-01",
        }
        return structures.register_structure(
            self.store, "sam", code, **{**fields, **kwargs}
        )

    def tunnel(self, code: str = "TUN1", **kwargs: Any) -> structures.Structure:
        fields: dict[str, Any] = {
            "kind": "tunnel",
            "name": "Hill Tunnel",
            "section_from": "ALP",
            "section_to": "BRK",
            "chainage_m": 8000,
            "length_m": 2400,
            "clearance_mm": 5200,
            "width_mm": 9000,
            "max_axle_tenths_t": 250,
        }
        return structures.register_structure(
            self.store, "sam", code, **{**fields, **kwargs}
        )

    def unit(self, code: str = "DMU1", **kwargs: Any) -> stock.StockUnit:
        fields: dict[str, Any] = {
            "kind": "dmu",
            "power": "diesel",
            "home_station": "ALP",
            "seats": 80,
            "axle_load_tenths_t": 200,
            "height_mm": 3900,
        }
        return stock.add_unit(self.store, "sam", code, **{**fields, **kwargs})

    def examine(self, code: str = "BRG1", **kwargs: Any) -> Any:
        fields: dict[str, Any] = {
            "regime": "detailed",
            "inspected_on": "2026-12-01",
            "inspector": "Ivy Engineer",
            "condition_grade": "poor",
            "severity": "major",
            "findings": "Bearing corrosion and section loss",
            "defect_category": "corrosion",
            "defect_grade": 4,
        }
        return structure_inspections.record_inspection(
            self.store, "sam", code, **{**fields, **kwargs}
        )

    def examine_clean(self, regime: str, inspected_on: str = "2026-12-01") -> Any:
        return self.examine(
            regime=regime,
            inspected_on=inspected_on,
            severity="none",
            findings="",
            defect_category=None,
            defect_grade=None,
            condition_grade="fair",
        )

    def strike(self, **kwargs: Any) -> Any:
        fields: dict[str, Any] = {
            "occurred_on": DAY,
            "occurred_min": 600,
            "vehicle_kind": "lorry",
            "vehicle_height_mm": 5100,
            "damage": "major",
            "description": "Parapet bent and deck edge spalled",
        }
        return structure_events.record_strike(
            self.store, "sam", "BRG1", **{**fields, **kwargs}
        )

    def speed_restriction(self, reason: str, **kwargs: Any) -> Any:
        fields: dict[str, Any] = {
            "kind": "speed",
            "limit_kmh": 40,
            "imposed_on": "2026-12-20",
            "expires_on": "2027-01-20",
        }
        return structure_restrictions.impose_restriction(
            self.store, "sam", "BRG1", reason=reason, **{**fields, **kwargs}
        )

    def closure(self, reason: str, **kwargs: Any) -> Any:
        return structure_restrictions.impose_restriction(
            self.store,
            "sam",
            "BRG1",
            kind="closure",
            imposed_on=DAY,
            expires_on="2026-12-31",
            reason=reason,
            **kwargs,
        )


class RegisterTests(StructureTestCase):
    def test_register_bridge_presents_limits(self) -> None:
        bridge = self.bridge()
        payload = bridge.to_dict()
        self.assertEqual(payload["section"], "ALP-BRK")
        self.assertEqual(payload["max_axle_load_t"], 22.5)
        self.assertTrue(payload["over_water"])
        self.assertEqual(payload["open_defects"], 0)
        dated = bridge.dated_dict(date(2026, 12, 24))
        self.assertGreater(dated["age_years"], 66)
        self.assertTrue(dated["inspection_stale"])

    def test_register_all_kinds(self) -> None:
        self.tunnel()
        structures.register_structure(
            self.store,
            "sam",
            "VIA1",
            kind="viaduct",
            name="Valley Viaduct",
            section_from="BRK",
            section_to="CRD",
            chainage_m=2000,
            length_m=600,
            span_m=45,
            clearance_mm=6000,
            max_axle_tenths_t=200,
        )
        structures.register_structure(
            self.store,
            "sam",
            "CUL1",
            kind="culvert",
            name="Mill Culvert",
            section_from="BRK",
            section_to="CRD",
            chainage_m=5000,
            length_m=18,
            max_axle_tenths_t=225,
            watercourse="Mill Stream",
        )
        wall = structures.register_structure(
            self.store,
            "sam",
            "WAL1",
            kind="retaining_wall",
            name="Cutting Wall",
            section_from="ALP",
            section_to="BRK",
            chainage_m=12000,
            length_m=300,
            height_m=7,
            max_axle_tenths_t=250,
        )
        self.assertEqual(wall.height_m, 7)
        kinds = {entry.kind for entry in structures.list_structures(self.store)}
        self.assertEqual(kinds, {"tunnel", "viaduct", "culvert", "retaining_wall"})
        bridges = structures.list_structures(
            self.store, section_from="BRK", section_to="CRD"
        )
        self.assertEqual([entry.code for entry in bridges], ["CUL1", "VIA1"])

    def test_shape_rules_refused(self) -> None:
        with self.assert_error("structure_span"):
            self.bridge(span_m=None)
        with self.assert_error("structure_clearance"):
            self.tunnel(clearance_mm=None)
        with self.assert_error("structure_width"):
            self.tunnel(width_mm=None)
        with self.assert_error("structure_chainage"):
            self.bridge(chainage_m=18350)
        with self.assert_error("structure_watercourse"):
            self.tunnel(watercourse="River Test")
        with self.assert_error("structure_exists"):
            self.bridge()
            self.bridge()

    def test_asset_link_rules(self) -> None:
        assets.register_asset(
            self.store,
            "sam",
            "AST-BRG",
            kind="bridge",
            name="Bridge asset",
            section_from="ALP",
            section_to="BRK",
            installed_on="1960-05-01",
        )
        linked = self.bridge(asset_code="AST-BRG")
        self.assertEqual(linked.asset_code, "AST-BRG")
        assets.register_asset(
            self.store,
            "sam",
            "AST-RAIL",
            kind="rail",
            name="Rail asset",
            section_from="ALP",
            section_to="BRK",
            installed_on="2020-01-01",
        )
        with self.assert_error("structure_asset_kind"):
            self.bridge("BRG2", asset_code="AST-RAIL")

    def test_status_transitions_and_reason(self) -> None:
        self.bridge()
        with self.assert_error("structure_reason"):
            structures.set_structure_status(self.store, "sam", "BRG1", "closed")
        closed = structures.set_structure_status(
            self.store, "sam", "BRG1", "closed", reason="Deck unsafe"
        )
        self.assertEqual(closed.status, "closed")
        with self.assert_error("illegal_transition"):
            structures.set_structure_status(self.store, "sam", "BRG1", "active")
        restricted = structures.set_structure_status(
            self.store, "sam", "BRG1", "restricted", reason="Single line working"
        )
        self.assertEqual(restricted.status, "restricted")
        back = structures.set_structure_status(self.store, "sam", "BRG1", "active")
        self.assertEqual(back.status, "active")

    def test_check_unit_fit_and_unstated(self) -> None:
        self.bridge()
        self.unit()
        verdict = structures.check_unit(self.store, "BRG1", "DMU1")
        self.assertTrue(verdict["ok"])
        self.unit("HEAVY1", axle_load_tenths_t=260, height_mm=5100)
        verdict = structures.check_unit(self.store, "BRG1", "HEAVY1")
        self.assertFalse(verdict["ok"])
        self.assertEqual(len(verdict["problems"]), 2)
        self.unit("MYSTERY1", axle_load_tenths_t=0, height_mm=0)
        verdict = structures.check_unit(self.store, "BRG1", "MYSTERY1")
        self.assertTrue(any("states no axle load" in p for p in verdict["problems"]))
        self.unit("BROAD1", gauge_mm=1520)
        verdict = structures.check_unit(self.store, "BRG1", "BROAD1")
        self.assertTrue(any("gauge" in p for p in verdict["problems"]))


class InspectionTests(StructureTestCase):
    def test_examination_restates_condition_and_raises_defect(self) -> None:
        self.bridge()
        examination = self.examine()
        self.assertEqual(examination.next_due_on, "2028-11-30")
        self.assertEqual(
            structures.get_structure(self.store, "BRG1").condition_grade, "poor"
        )
        defects = structure_inspections.list_defects(self.store, structure_code="BRG1")
        self.assertEqual(len(defects), 1)
        self.assertEqual(defects[0].grade, 4)
        self.assertEqual(defects[0].remedial_due_on, "2026-12-31")
        self.assertEqual(defects[0].to_dict()["band"], "urgent")

    def test_regime_cycles_and_due(self) -> None:
        self.bridge()
        self.examine_clean("principal")
        due = structure_inspections.inspection_due(self.store, DAY)
        regimes = {entry["regime"] for entry in due["due"]}
        self.assertEqual(regimes, {"detailed", "general"})
        self.assertTrue(due["partial"])
        self.examine_clean("general", "2026-09-01")
        due = structure_inspections.inspection_due(self.store, "2026-12-24")
        self.assertEqual({entry["regime"] for entry in due["due"]}, {"detailed"})

    def test_defect_lifecycle_and_works(self) -> None:
        self.bridge()
        self.examine()
        defect = structure_inspections.list_defects(self.store)[0]
        possession = possessions.propose_possession(
            self.store,
            "sam",
            "ALP",
            "BRK",
            "2027-01-10",
            start_min=parse_clock("01:00"),
            end_min=parse_clock("05:00"),
            reason="Bearing replacement",
        )
        work = structure_inspections.plan_work(
            self.store,
            "sam",
            "BRG1",
            kind="remedial",
            title="Replace bearings",
            planned_on="2027-01-10",
            defect_reference=defect.reference,
            possession_id=possession.id,
            estimated_cents=1250000,
            contractor="Acme Civils",
        )
        self.assertEqual(
            structure_inspections.get_defect(self.store, defect.reference).status,
            "remedial_planned",
        )
        with self.assert_error("segregation_of_duties"):
            structure_inspections.transition_work(
                self.store, "sam", work.reference, "approved"
            )
        structure_inspections.transition_work(
            self.store, "pat", work.reference, "approved"
        )
        structure_inspections.transition_work(
            self.store, "pat", work.reference, "in_progress"
        )
        done = structure_inspections.transition_work(
            self.store,
            "pat",
            work.reference,
            "completed",
            on_date="2027-01-12",
            actual_cents=1310000,
            close_defect=True,
        )
        self.assertEqual(done.to_dict()["variance_percent"], 4.8)
        closed = structure_inspections.get_defect(self.store, defect.reference)
        self.assertEqual(closed.status, "closed")
        self.assertEqual(closed.closed_on, "2027-01-12")

    def test_defect_report_and_close_rules(self) -> None:
        self.tunnel()
        defect = structure_inspections.report_defect(
            self.store,
            "sam",
            "TUN1",
            category="leakage",
            grade=3,
            description="Water ingress at ring 40",
            reported_on="2026-12-10",
        )
        self.assertEqual(defect.remedial_due_on, "2027-06-08")
        monitored = structure_inspections.transition_defect(
            self.store, "sam", defect.reference, "monitoring"
        )
        self.assertEqual(monitored.status, "monitoring")
        with self.assert_error("structure_defect_close_date"):
            structure_inspections.transition_defect(
                self.store, "sam", defect.reference, "closed"
            )
        closed = structure_inspections.transition_defect(
            self.store,
            "sam",
            defect.reference,
            "closed",
            on_date="2026-12-20",
            note="Grouted and dry",
        )
        self.assertEqual(closed.close_note, "Grouted and dry")

    def test_work_justification_rules(self) -> None:
        self.bridge()
        with self.assert_error("structure_work_unjustified"):
            structure_inspections.plan_work(
                self.store,
                "sam",
                "BRG1",
                kind="remedial",
                title="Fix it",
                planned_on="2027-01-10",
            )
        preventive = structure_inspections.plan_work(
            self.store,
            "sam",
            "BRG1",
            kind="preventive",
            title="Repaint steelwork",
            planned_on="2027-03-01",
            estimated_cents=400000,
        )
        self.assertEqual(preventive.status, "planned")


class TunnelSystemTests(StructureTestCase):
    def fit_tunnel(self, installed_on: str = "2020-01-01") -> None:
        self.tunnel()
        self.fit_systems(installed_on)

    def fit_systems(self, installed_on: str) -> None:
        for kind, name, extra in (
            ("ventilation", "Main fans", {}),
            ("lighting", "Walkway lights", {}),
            ("fire_detection", "Linear heat cable", {}),
            ("cross_passage", "Evacuation passages", {"spacing_m": 500}),
        ):
            structure_systems.register_system(
                self.store,
                "sam",
                "TUN1",
                system=kind,
                name=name,
                installed_on=installed_on,
                **extra,
            )

    def test_systems_and_tests_drive_status(self) -> None:
        self.fit_tunnel()
        test = structure_systems.record_test(
            self.store,
            "sam",
            "TUN1",
            system="ventilation",
            name="Main fans",
            tested_on="2026-12-01",
            tester="Ivy Engineer",
            result="pass",
            measured_value=42,
            measured_unit="m3/s",
        )
        self.assertEqual(test.result, "pass")
        system = structure_systems.get_system(
            self.store, "TUN1", "ventilation", "Main fans"
        )
        self.assertEqual(system.status, "operational")
        self.assertEqual(system.next_test_due_on, "2027-03-01")
        structure_systems.record_test(
            self.store,
            "sam",
            "TUN1",
            system="lighting",
            name="Walkway lights",
            tested_on="2026-12-02",
            tester="Ivy Engineer",
            result="fail",
            findings="Half the walkway is dark",
        )
        failed = structure_systems.list_systems(self.store, status="failed")
        self.assertEqual([entry.system for entry in failed], ["lighting"])

    def test_evacuation_readiness_blockers(self) -> None:
        self.tunnel()
        verdict = structure_systems.evacuation_readiness(
            self.store, "TUN1", on_date=DAY
        )
        self.assertFalse(verdict["ready"])
        self.assertIn("ventilation", verdict["required_missing"])
        self.fit_systems("2026-12-01")
        verdict = structure_systems.evacuation_readiness(
            self.store, "TUN1", on_date=DAY
        )
        self.assertTrue(verdict["ready"])
        self.assertEqual(verdict["longest_walk_m"], 250)
        self.assertTrue(verdict["warnings"])

    def test_system_rules_refused(self) -> None:
        self.bridge()
        with self.assert_error("structure_not_tunnel"):
            structure_systems.register_system(
                self.store,
                "sam",
                "BRG1",
                system="ventilation",
                name="Fans",
                installed_on="2020-01-01",
            )
        self.tunnel()
        with self.assert_error("tunnel_system_spacing"):
            structure_systems.register_system(
                self.store,
                "sam",
                "TUN1",
                system="cross_passage",
                name="Passages",
                installed_on="2020-01-01",
            )
        structure_systems.register_system(
            self.store,
            "sam",
            "TUN1",
            system="drainage",
            name="Track drains",
            installed_on="2020-01-01",
        )
        with self.assert_error("tunnel_system_asserted"):
            structure_systems.set_system_status(
                self.store,
                "sam",
                "TUN1",
                "drainage",
                "Track drains",
                "operational",
                reason="Looks fine",
            )
        offline = structure_systems.set_system_status(
            self.store,
            "sam",
            "TUN1",
            "drainage",
            "Track drains",
            "offline",
            reason="Pump isolated for repair",
        )
        self.assertEqual(offline.status, "offline")


class EventTests(StructureTestCase):
    def test_strike_raises_defect_and_links_incident(self) -> None:
        self.bridge()
        build_service(self.store, "IC1", dep="09:00", publish=True)
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="track",
            severity="major",
            delay_min=35,
            description="Bridge strike at River Test",
        )
        strike = self.strike(incident_id=incident.id, road_closed=True, delay_min=35)
        self.assertEqual(strike.over_height_mm, 300)
        self.assertEqual(strike.clearance_mm, 4800)
        defects = structure_inspections.list_defects(self.store, structure_code="BRG1")
        self.assertEqual(defects[0].grade, 4)
        with self.assert_error("strike_open_defects"):
            structure_events.transition_strike(
                self.store, "sam", strike.reference, "closed"
            )
        structure_inspections.transition_defect(
            self.store,
            "sam",
            defects[0].reference,
            "closed",
            on_date=DAY,
            note="Parapet made safe",
        )
        closed = structure_events.transition_strike(
            self.store, "sam", strike.reference, "closed"
        )
        self.assertEqual(closed.status, "closed")

    def test_strike_crossing_link(self) -> None:
        self.bridge()
        build_crossing(self.store, position_m=3200)
        strike = self.strike(
            vehicle_kind="bus",
            vehicle_height_mm=4900,
            damage="minor",
            crossing_code="LC1",
            description="Mirror clipped the parapet",
        )
        self.assertEqual(strike.crossing_code, "LC1")

    def test_scour_watch_escalates_and_stands_down(self) -> None:
        self.bridge()
        reading = weather.record_reading(
            self.store,
            "sam",
            kind="observed",
            phenomenon="flood",
            severity="major",
            valid_on=DAY,
            start_min=0,
            end_min=1440,
            section_from="ALP",
            section_to="BRK",
            precip_tenths_mm=800,
        )
        watch = structure_events.raise_watch(
            self.store,
            "sam",
            "BRG1",
            kind="scour",
            level="watch",
            starts_on=DAY,
            ends_on="2026-12-27",
            action="Inspect piers daily",
            weather_reference=reading.reference,
            river_level_mm=3200,
            threshold_mm=3000,
        )
        self.assertTrue(watch.threshold_breached)
        self.assertEqual(watch.effective_level, "alarm")
        board = structure_events.watch_board(self.store, DAY)
        self.assertEqual(board["alarms"], 1)
        self.assertTrue(board["partial"])
        with self.assert_error("watch_overlap"):
            structure_events.raise_watch(
                self.store,
                "sam",
                "BRG1",
                kind="scour",
                level="warning",
                starts_on=DAY,
                ends_on="2026-12-28",
                action="More inspections",
                river_level_mm=3300,
                threshold_mm=3000,
            )
        down = structure_events.stand_down_watch(
            self.store, "pat", watch.reference, on_date="2026-12-27"
        )
        self.assertEqual(down.status, "stood_down")

    def test_watch_requires_water(self) -> None:
        self.tunnel()
        with self.assert_error("watch_not_over_water"):
            structure_events.raise_watch(
                self.store,
                "sam",
                "TUN1",
                kind="flood",
                level="watch",
                starts_on=DAY,
                ends_on="2026-12-27",
                action="Watch portals",
                river_level_mm=1000,
                threshold_mm=900,
            )


class RestrictionTests(StructureTestCase):
    def test_speed_restriction_blocks_publication(self) -> None:
        self.bridge(condition_grade="poor")
        restriction = self.speed_restriction("Deck defect over the river span")
        self.assertEqual(
            structures.get_structure(self.store, "BRG1").status, "restricted"
        )
        limits = structure_restrictions.effective_limits(
            self.store, "ALP", "BRK", on_date=DAY
        )
        self.assertEqual(limits["effective_kmh"], 40)
        build_service(self.store, "IC1", dep="09:00")
        service = timetable.get_service(self.store, "IC1", DAY)
        verdict = scheduling.validate_service(self.store, service)
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("40 km/h" in p for p in verdict["problems"]))
        with self.assert_error("protection_insufficient"):
            scheduling.transition_service(self.store, "sam", "IC1", DAY, "published")
        lifted = structure_restrictions.lift_restriction(
            self.store, "pat", restriction.reference, on_date=DAY, note="Deck plated"
        )
        self.assertEqual(lifted.status, "lifted")
        self.assertEqual(structures.get_structure(self.store, "BRG1").status, "active")
        published = scheduling.transition_service(
            self.store, "sam", "IC1", DAY, "published"
        )
        self.assertEqual(published.status, "published")

    def test_axle_restriction_blocks_assignment(self) -> None:
        self.bridge(condition_grade="poor")
        structure_restrictions.impose_restriction(
            self.store,
            "sam",
            "BRG1",
            kind="axle_load",
            max_axle_tenths_t=180,
            imposed_on="2026-12-20",
            expires_on="2027-01-20",
            reason="Weakened cross girders",
        )
        build_service(self.store, "IC1", dep="09:00")
        self.unit()
        with self.assert_error("structure_unit_barred"):
            stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        self.unit("LIGHT1", axle_load_tenths_t=170)
        formation = stock.assign_unit(self.store, "sam", "IC1", DAY, "LIGHT1")
        self.assertEqual([unit.code for unit in formation], ["LIGHT1"])

    def test_closure_restriction_and_justification(self) -> None:
        self.bridge()
        with self.assert_error("structure_restriction_unjustified"):
            self.closure("Just in case")
        self.examine()
        defect = structure_inspections.list_defects(self.store)[0]
        closure = self.closure(
            "Bearing failure risk", defect_reference=defect.reference
        )
        self.assertEqual(closure.kind, "closure")
        self.assertEqual(structures.get_structure(self.store, "BRG1").status, "closed")
        limits = structure_restrictions.effective_limits(
            self.store, "ALP", "BRK", on_date=DAY
        )
        self.assertTrue(limits["closed"])

    def test_gauge_restriction_height_cap(self) -> None:
        self.tunnel(condition_grade="critical")
        structure_restrictions.impose_restriction(
            self.store,
            "sam",
            "TUN1",
            kind="gauge",
            max_height_mm=3800,
            imposed_on="2026-12-20",
            expires_on="2027-02-01",
            reason="Lining deformation at crown",
        )
        build_service(self.store, "IC1", dep="09:00")
        self.unit()
        with self.assert_error("structure_unit_barred"):
            stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")


class ReportTests(StructureTestCase):
    def test_health_index_components(self) -> None:
        self.bridge()
        fresh = structure_reports.health_index(self.store, "BRG1", on_date=DAY)
        self.assertEqual(fresh["judged_weight"], 70)
        self.assertTrue(fresh["partial"])
        self.assertIsNone(fresh["components"]["inspections"]["score"])
        self.examine()
        judged = structure_reports.health_index(self.store, "BRG1", on_date=DAY)
        self.assertLess(judged["health_index"], fresh["health_index"])
        self.assertEqual(judged["components"]["defects"]["worst_grade"], 4)

    def test_health_register_plan_report_snapshot(self) -> None:
        self.bridge()
        self.tunnel()
        self.examine()
        register = structure_reports.health_register(self.store, on_date=DAY)
        self.assertEqual(register["structures"][0]["structure"], "BRG1")
        plan = structure_reports.structure_plan(
            self.store, on_date=DAY, horizon_days=365
        )
        self.assertTrue(plan["examinations"])
        self.assertTrue(plan["defects"])
        report = structure_reports.structure_report(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(report["examinations"][0]["examinations"], 1)
        snapshot = structure_reports.snapshot(self.store, on_date=DAY)
        self.assertEqual(snapshot["structures"], 2)
        self.assertEqual(snapshot["open_defects"], 1)
        self.assertEqual(snapshot["grade_4_plus_defects"], 1)

    def test_health_warnings_and_metrics(self) -> None:
        self.bridge(condition_grade="poor")
        self.examine()
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        self.assertEqual(warnings["open_structure_defects"], 1)
        self.assertEqual(warnings["grade_4_plus_structure_defects"], 1)
        self.assertEqual(warnings["poor_condition_structures"], 1)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_structures_by_status", metrics)
        self.assertIn('railora_structures_by_kind{status="bridge"} 1', metrics)


class MigrationTests(StructureTestCase):
    def test_v54_database_upgrades_to_current(self) -> None:
        upgraded = upgraded_store(self.tmp.name, upto=54)
        try:
            self.assertEqual(upgraded.schema_version, 64)
            names = table_names(upgraded)
            for table in (
                "structures",
                "structure_inspections",
                "structure_defects",
                "structure_works",
                "tunnel_systems",
                "tunnel_system_tests",
                "bridge_strikes",
                "structure_watches",
                "structure_restrictions",
            ):
                self.assertIn(table, names)
            columns = {
                row["name"]
                for row in upgraded.fetchall("PRAGMA table_info(stock_units)")
            }
            self.assertTrue({"axle_load_tenths_t", "gauge_mm", "height_mm"} <= columns)
        finally:
            upgraded.close()


if __name__ == "__main__":
    unittest.main()


class HandbookTests(StructureTestCase):
    def test_handbook_topics_name_real_commands(self) -> None:
        from railora import structure_handbook

        topics = structure_handbook.handbook_topics()
        self.assertIn("bridge_strike", topics)
        self.assertIn("evacuation", topics)
        for topic in topics:
            entry = structure_handbook.handbook_entry(topic)
            self.assertTrue(entry["commands"])
            for command in entry["commands"]:  # type: ignore[union-attr]
                self.assertTrue(
                    command.startswith(("structure ", "stock ", "service ")), command
                )
        found = structure_handbook.handbook_search("scour")
        self.assertGreaterEqual(found["match_count"], 1)
        with self.assert_error("validation_error"):
            structure_handbook.handbook_entry("not_a_topic")

    def test_glossary_terms_cover_registers(self) -> None:
        from railora import structure_glossary

        terms = structure_glossary.glossary_terms()
        self.assertIn("principal_examination", terms)
        self.assertIn("health_index", terms)
        entry = structure_glossary.glossary_entry("scour")
        self.assertEqual(entry["register"], "structure_watches")
        found = structure_glossary.glossary_search("axle")
        self.assertGreaterEqual(found["match_count"], 1)

    def test_standards_read_enforced_constants(self) -> None:
        from railora import structure_standards

        examinations = structure_standards.standard("examinations")
        cycles = {
            row["regime"]: row["interval_days"] for row in examinations["regimes"]
        }
        self.assertEqual(cycles, {"principal": 2190, "detailed": 730, "general": 182})
        defects = structure_standards.standard("defects")
        clocks = {row["grade"]: row["remedial_due_days"] for row in defects["grades"]}
        self.assertEqual(clocks[5], 7)
        self.assertEqual(clocks[1], 730)
        systems = structure_standards.standard("systems")
        self.assertIn("cross_passage", systems["required_systems"])
        health = structure_standards.standard("health")
        self.assertEqual(health["total_weight"], 100)
        self.assertEqual(len(structure_standards.standards()["standards"]), 4)


class AnalyticsTests(StructureTestCase):
    def test_defect_ageing_and_compliance(self) -> None:
        from railora import structure_analytics

        self.bridge()
        self.examine()
        ageing = structure_analytics.defect_ageing(self.store, on_date="2027-02-01")
        self.assertEqual(ageing["open_defects"], 1)
        self.assertEqual(ageing["overdue_defects"], 1)
        self.assertTrue(ageing["partial"])
        compliance = structure_analytics.examination_compliance(self.store, on_date=DAY)
        regimes = {row["regime"]: row for row in compliance["regimes"]}
        self.assertEqual(regimes["detailed"]["current"], 1)
        self.assertEqual(regimes["principal"]["never_examined"], 1)
        self.assertTrue(compliance["partial"])

    def test_strike_burden_readiness_and_watch_history(self) -> None:
        from railora import structure_analytics

        self.bridge()
        self.tunnel()
        self.examine()
        defect = structure_inspections.list_defects(self.store)[0]
        self.strike()
        self.speed_restriction(
            "Bearing corrosion",
            expires_on="2026-12-31",
            defect_reference=defect.reference,
        )
        profile = structure_analytics.strike_profile(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(profile["strikes"], 1)
        self.assertEqual(profile["damaging"], 1)
        burden = structure_analytics.restriction_burden(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(burden["restriction_days"], 12)
        board = structure_analytics.readiness_board(self.store, on_date=DAY)
        self.assertEqual(board["tunnels"], 1)
        self.assertEqual(board["unready"], 1)
        history = structure_analytics.watch_history(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(history["watches"], 0)

    def test_recurrence_variance_and_findings(self) -> None:
        from railora import structure_analytics

        self.bridge()
        self.examine()
        structure_inspections.report_defect(
            self.store,
            "sam",
            "BRG1",
            category="corrosion",
            grade=3,
            description="Second corrosion patch on the same bearing shelf",
            reported_on="2026-12-20",
        )
        recurrence = structure_analytics.defect_recurrence(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(recurrence["defects"], 2)
        self.assertEqual(recurrence["repeat_pairs"], 1)
        self.assertTrue(recurrence["partial"])
        variance = structure_analytics.works_variance(
            self.store, "2026-12-01", "2027-06-30"
        )
        self.assertEqual(variance["completed"], 0)
        findings = structure_analytics.findings_trend(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(findings["inspections"], 1)
        self.assertEqual(findings["structures_examined"], 1)

    def test_reliability_age_and_restriction_audit(self) -> None:
        from railora import structure_analytics

        self.bridge()
        self.tunnel()
        self.examine()
        defect = structure_inspections.list_defects(self.store)[0]
        self.speed_restriction(
            "Bearing corrosion",
            expires_on="2026-12-31",
            defect_reference=defect.reference,
        )
        reliability = structure_analytics.system_reliability(
            self.store, "2026-12-01", "2026-12-31"
        )
        self.assertEqual(reliability["tests"], 0)
        ages = structure_analytics.age_profile(self.store, on_date=DAY)
        self.assertEqual(ages["structures"], 2)
        audit = structure_analytics.restriction_audit(self.store, on_date=DAY)
        self.assertEqual(audit["active_restrictions"], 1)
        self.assertEqual(audit["justified_by_defect"], 1)
        self.assertEqual(len(audit["expiring_within_30_days"]), 1)

    def test_export_csv_and_snapshot(self) -> None:
        from railora import structure_export

        self.bridge()
        self.examine()
        csv_text = structure_export.export_structure_csv(self.store, "structures")
        lines = csv_text.splitlines()
        self.assertTrue(lines[0].startswith("code,kind,name,section"))
        self.assertIn("BRG1", lines[1])
        defects_csv = structure_export.export_structure_csv(self.store, "defects")
        self.assertIn("corrosion", defects_csv)
        snapshot = structure_export.structure_snapshot(self.store)
        self.assertEqual(snapshot["format"], "railora-structures")
        self.assertEqual(snapshot["counts"]["structures"], 1)
        self.assertEqual(snapshot["counts"]["defects"], 1)
        with self.assert_error("validation_error"):
            structure_export.export_structure_csv(self.store, "bogus")

    def test_interchange_round_trip_carries_structures(self) -> None:
        from railora import interchange
        from railora.store import Store

        self.bridge()
        payload = interchange.export_network(self.store)
        self.assertEqual(len(payload["structures"]), 1)
        other = Store(":memory:")
        try:
            result = interchange.import_network(other, "pat", payload)
            self.assertFalse(result["partial"], result["errors"])
            self.assertEqual(result["imported"]["structures"], 1)
            imported = structures.list_structures(other)
            self.assertEqual(imported[0].code, "BRG1")
            self.assertEqual(imported[0].section, "ALP-BRK")
        finally:
            other.close()

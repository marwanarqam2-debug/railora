"""Train planning and unit diagramming: register to crew linkage."""

from __future__ import annotations

import tempfile
import unittest

from railora import (
    depots,
    diagram_feasibility,
    diagram_legs,
    diagram_reference,
    diagram_reports,
    diagram_swaps,
    diagrams,
    disruptions,
    observability,
    scheduling,
    stock,
    timetable,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store


class DiagramTestCase(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_dmu("DMU1", seats=120)
        self.add_dmu("DMU2", seats=80)
        # IC2 returns CRD -> BRK -> ALP after IC1 arrives.
        timetable.create_service(self.store, "sam", "IC2", DAY)
        for ic2_station, ic2_arrival, ic2_departure, ic2_platform in (
            ("CRD", None, "09:45", 2),
            ("BRK", "10:00", "10:02", 1),
            ("ALP", "10:17", None, 1),
        ):
            timetable.add_stop(
                self.store,
                "sam",
                "IC2",
                DAY,
                ic2_station,
                arrival_min=parse_clock(ic2_arrival) if ic2_arrival else None,
                departure_min=parse_clock(ic2_departure) if ic2_departure else None,
                platform=ic2_platform,
            )
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        depots.add_depot(
            self.store, "sam", "DEP1", station_code="ALP", name="Alpine depot"
        )
        depots.add_road(
            self.store,
            "sam",
            "DEP1",
            "R1",
            kind="stabling",
            length_m=200,
            road_electrified=True,
        )

    def diagram(self, **kwargs: object) -> diagrams.UnitDiagram:
        defaults: dict[str, object] = {
            "start_station": "ALP",
            "depot_code": "DEP1",
            "required_seats": 100,
        }
        return diagrams.create_diagram(
            self.store,
            "sam",
            "DMU1",
            DAY,
            **{**defaults, **kwargs},  # type: ignore[arg-type]
        )

    def leg(self, diagram: diagrams.UnitDiagram, kind: str, **kwargs: object) -> object:
        return diagram_legs.add_leg(
            self.store,
            "sam",
            diagram.reference,
            kind,
            **kwargs,  # type: ignore[arg-type]
        )

    def chained(self, publish: bool = True) -> diagrams.UnitDiagram:
        diagram = self.diagram()
        self.leg(diagram, "service", service_code="IC1", planned_seats=100)
        self.leg(
            diagram,
            "turnaround",
            from_station="CRD",
            starts_min=parse_clock("09:30"),
            ends_min=parse_clock("09:45"),
        )
        self.leg(diagram, "service", service_code="IC2", planned_seats=100)
        if publish:
            diagram = diagram_legs.transition_diagram(
                self.store, "sam", diagram.reference, "published"
            )
        return diagram


class DiagramRegisterTests(DiagramTestCase):
    def test_create_chain_publish_and_detail(self) -> None:
        create_chain_publish_diagram = self.chained()
        self.assertEqual(create_chain_publish_diagram.status, "published")
        create_chain_publish_detail = diagram_legs.diagram_detail(
            self.store, create_chain_publish_diagram.reference
        )
        self.assertEqual(create_chain_publish_detail["unit"], "DMU1")
        self.assertEqual(create_chain_publish_detail["problems"], [])
        create_chain_publish_summary = create_chain_publish_detail["summary"]
        assert isinstance(create_chain_publish_summary, dict)
        self.assertEqual(create_chain_publish_summary["service_legs"], 2)
        self.assertEqual(create_chain_publish_summary["distance_m"], 60800)
        self.assertEqual(create_chain_publish_summary["end_station"], "ALP")
        create_chain_publish_legs = create_chain_publish_detail["legs"]
        assert isinstance(create_chain_publish_legs, list)
        self.assertEqual(create_chain_publish_legs[0]["service"], "IC1")
        self.assertEqual(create_chain_publish_legs[0]["starts"], "09:00")

    def test_one_live_base_diagram_per_unit_day(self) -> None:
        self.diagram()
        with self.assert_error("diagram_exists"):
            self.diagram()

    def test_contingency_needs_disruption_and_base_refuses_one(self) -> None:
        with self.assert_error("diagram_contingency_disruption"):
            self.diagram(kind="contingency")
        contingency_needs_disruption_disruption = disruptions.declare_disruption(
            self.store,
            "sam",
            cause="track_defect",
            severity="major",
            title="Broken rail",
            declared_on=DAY,
            declared_min=parse_clock("08:00"),
            station="BRK",
        )
        with self.assert_error("diagram_base_disruption"):
            self.diagram(
                disruption_reference=contingency_needs_disruption_disruption.reference
            )
        contingency_needs_disruption_contingency = self.diagram(
            kind="contingency",
            disruption_reference=contingency_needs_disruption_disruption.reference,
        )
        self.assertEqual(
            contingency_needs_disruption_contingency.disruption_reference,
            contingency_needs_disruption_disruption.reference,
        )

    def test_leg_must_chain_from_previous_arrival(self) -> None:
        leg_must_chain_diagram = self.diagram()
        with self.assert_error("diagram_leg_chain"):
            self.leg(leg_must_chain_diagram, "service", service_code="IC2")
        self.leg(leg_must_chain_diagram, "service", service_code="IC1")
        with self.assert_error("diagram_leg_duplicate"):
            self.leg(leg_must_chain_diagram, "service", service_code="IC1")
        with self.assert_error("diagram_leg_overlap"):
            self.leg(
                leg_must_chain_diagram,
                "turnaround",
                from_station="CRD",
                starts_min=parse_clock("09:20"),
                ends_min=parse_clock("09:40"),
            )

    def test_empty_move_and_remove_leg_renumbers(self) -> None:
        empty_move_and_diagram = self.diagram()
        self.leg(
            empty_move_and_diagram,
            "empty",
            from_station="ALP",
            to_station="BRK",
            starts_min=parse_clock("07:00"),
            ends_min=parse_clock("07:20"),
            distance_m=18400,
        )
        self.leg(
            empty_move_and_diagram,
            "turnaround",
            from_station="BRK",
            starts_min=parse_clock("07:20"),
            ends_min=parse_clock("07:40"),
        )
        empty_move_and_detail = diagram_legs.remove_leg(
            self.store, "sam", empty_move_and_diagram.reference, 1
        )
        empty_move_and_legs = empty_move_and_detail["legs"]
        assert isinstance(empty_move_and_legs, list)
        self.assertEqual([leg["seq"] for leg in empty_move_and_legs], [1])
        with self.assert_error("diagram_leg_missing"):
            diagram_legs.remove_leg(
                self.store, "sam", empty_move_and_diagram.reference, 9
            )

    def test_publish_refuses_short_turnaround(self) -> None:
        publish_refuses_short_diagram = self.diagram(min_turnaround_min=30)
        self.leg(publish_refuses_short_diagram, "service", service_code="IC1")
        self.leg(publish_refuses_short_diagram, "service", service_code="IC2")
        with self.assert_error("diagram_chain"):
            diagram_legs.transition_diagram(
                self.store, "sam", publish_refuses_short_diagram.reference, "published"
            )

    def test_copy_to_next_day_rebinds_services(self) -> None:
        copy_to_next_diagram = self.chained()
        next_day = "2026-12-25"
        # Tomorrow's IC1/IC2 with the same stopping pattern, so the
        # copied legs rebind to services that really run that day.
        tomorrow_stops = {
            "IC1": (
                ("ALP", None, "09:00"),
                ("BRK", "09:15", "09:17"),
                ("CRD", "09:30", None),
            ),
            "IC2": (
                ("CRD", None, "09:45"),
                ("BRK", "10:00", "10:02"),
                ("ALP", "10:17", None),
            ),
        }
        for tomorrow_code, stops in tomorrow_stops.items():
            timetable.create_service(self.store, "sam", tomorrow_code, next_day)
            for station, arrives, departs in stops:
                timetable.add_stop(
                    self.store,
                    "sam",
                    tomorrow_code,
                    next_day,
                    station,
                    arrival_min=parse_clock(arrives) if arrives else None,
                    departure_min=parse_clock(departs) if departs else None,
                    platform=1,
                )
        copy_to_next_copied = diagram_legs.copy_diagram(
            self.store, "sam", copy_to_next_diagram.reference, diagram_date=next_day
        )
        self.assertEqual(copy_to_next_copied.status, "draft")
        self.assertEqual(copy_to_next_copied.leg_count, 3)
        self.assertEqual(copy_to_next_copied.diagram_date, next_day)
        copied_detail = diagram_legs.diagram_detail(
            self.store, copy_to_next_copied.reference
        )
        self.assertEqual(copied_detail["problems"], [])
        self.assertEqual(copied_detail["unit"], "DMU1")

    def test_list_filters(self) -> None:
        self.chained()
        self.assertEqual(len(diagrams.list_diagrams(self.store, on_date=DAY)), 1)
        self.assertEqual(len(diagrams.list_diagrams(self.store, unit_code="DMU2")), 0)
        self.assertEqual(len(diagrams.list_diagrams(self.store, status="published")), 1)


class FeasibilityTests(DiagramTestCase):
    def test_feasible_diagram_with_formation_warning(self) -> None:
        feasible_diagram_with_diagram = self.chained()
        feasible_diagram_with_verdict = diagram_feasibility.feasibility(
            self.store, feasible_diagram_with_diagram.reference
        )
        self.assertTrue(
            feasible_diagram_with_verdict["feasible"], feasible_diagram_with_verdict
        )
        feasible_diagram_with_warnings = feasible_diagram_with_verdict["warnings"]
        assert isinstance(feasible_diagram_with_warnings, list)
        self.assertTrue(
            any(
                "not in the formation" in warning
                for warning in feasible_diagram_with_warnings
            )
        )
        self.assign_unit("DMU1")
        stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU1")
        feasible_diagram_with_verdict = diagram_feasibility.feasibility(
            self.store, feasible_diagram_with_diagram.reference
        )
        self.assertEqual(feasible_diagram_with_verdict["warnings"], [])

    def test_electric_unit_over_unelectrified_section_infeasible(self) -> None:
        emu_kwargs = {
            "kind": "emu",
            "power": "electric",
            "home_station": "ALP",
            "seats": 184,
            "collector_kind": "pantograph",
            "supply_voltage_v": 25000,
            "max_current_a": 800,
            "rated_power_kw": 3000,
            "height_mm": 3850,
        }
        stock.add_unit(self.store, "sam", "EMU1", **emu_kwargs)  # type: ignore[arg-type]
        electric_unit_over_diagram = diagrams.create_diagram(
            self.store, "sam", "EMU1", DAY, start_station="ALP"
        )
        self.leg(electric_unit_over_diagram, "service", service_code="IC1")
        electric_unit_over_verdict = diagram_feasibility.feasibility(
            self.store, electric_unit_over_diagram.reference
        )
        self.assertFalse(electric_unit_over_verdict["feasible"])
        electric_unit_over_problems = electric_unit_over_verdict["problems"]
        assert isinstance(electric_unit_over_problems, list)
        self.assertTrue(
            any("unelectrified" in problem for problem in electric_unit_over_problems)
        )
        self.assertTrue(
            any("supply unstated" in problem for problem in electric_unit_over_problems)
        )

    def test_maintenance_window_blocks_and_transitions(self) -> None:
        maintenance_window_blocks_diagram = self.chained()
        maintenance_window_blocks_window = diagram_feasibility.book_window(
            self.store,
            "sam",
            "DMU1",
            "DEP1",
            "exam",
            starts_on=DAY,
            starts_min=parse_clock("09:15"),
            ends_on=DAY,
            ends_min=parse_clock("11:00"),
        )
        maintenance_window_blocks_verdict = diagram_feasibility.feasibility(
            self.store, maintenance_window_blocks_diagram.reference
        )
        self.assertFalse(maintenance_window_blocks_verdict["feasible"])
        with self.assert_error("window_overlap"):
            diagram_feasibility.book_window(
                self.store,
                "sam",
                "DMU1",
                "DEP1",
                "repair",
                starts_on=DAY,
                starts_min=parse_clock("10:00"),
                ends_on=DAY,
                ends_min=parse_clock("12:00"),
            )
        diagram_feasibility.transition_window(
            self.store, "sam", maintenance_window_blocks_window.reference, "booked"
        )
        diagram_feasibility.transition_window(
            self.store, "sam", maintenance_window_blocks_window.reference, "in_progress"
        )
        maintenance_window_blocks_done = diagram_feasibility.transition_window(
            self.store, "sam", maintenance_window_blocks_window.reference, "completed"
        )
        self.assertEqual(maintenance_window_blocks_done.status, "completed")
        self.assertEqual(maintenance_window_blocks_done.duration_min, 105)
        maintenance_window_blocks_verdict = diagram_feasibility.feasibility(
            self.store, maintenance_window_blocks_diagram.reference
        )
        self.assertTrue(
            maintenance_window_blocks_verdict["feasible"],
            maintenance_window_blocks_verdict,
        )

    def test_stabling_on_short_road_infeasible(self) -> None:
        depots.add_road(self.store, "sam", "DEP1", "R9", kind="stabling", length_m=10)
        stabling_on_short_diagram = self.diagram()
        self.leg(
            stabling_on_short_diagram,
            "stabling",
            from_station="ALP",
            to_station="ALP",
            starts_min=parse_clock("05:00"),
            ends_min=parse_clock("08:00"),
            depot_code="DEP1",
            road_code="R9",
        )
        stabling_on_short_verdict = diagram_feasibility.feasibility(
            self.store, stabling_on_short_diagram.reference
        )
        stabling_on_short_problems = stabling_on_short_verdict["problems"]
        assert isinstance(stabling_on_short_problems, list)
        self.assertTrue(
            any("free" in problem for problem in stabling_on_short_problems)
        )

    def test_day_board(self) -> None:
        self.chained()
        day_board_board = diagram_feasibility.day_board(self.store, DAY)
        self.assertEqual(day_board_board["count"], 1)
        self.assertEqual(day_board_board["feasible"], 1)


class SwapAndShortTests(DiagramTestCase):
    def test_swap_plan_apply_exchanges_formation(self) -> None:
        swap_plan_apply_diagram = self.chained()
        self.assign_unit("DMU1")
        swap_plan_apply_swap = diagram_swaps.plan_swap(
            self.store,
            "sam",
            "IC1",
            DAY,
            "DMU1",
            "DMU2",
            reason="failure",
            diagram_reference=swap_plan_apply_diagram.reference,
            notice_issued=True,
        )
        self.assertEqual(swap_plan_apply_swap.seats_before, 120)
        self.assertEqual(swap_plan_apply_swap.seats_after, 80)
        swap_plan_apply_applied = diagram_swaps.transition_swap(
            self.store, "sam", swap_plan_apply_swap.reference, "applied"
        )
        self.assertEqual(swap_plan_apply_applied.status, "applied")
        formation = stock.formation(
            self.store, timetable.get_service(self.store, "IC1", DAY)
        )
        self.assertEqual([unit.code for unit in formation], ["DMU2"])

    def test_swap_refuses_unformed_outgoing(self) -> None:
        with self.assert_error("swap_out_not_formed"):
            diagram_swaps.plan_swap(
                self.store, "sam", "IC1", DAY, "DMU1", "DMU2", reason="step_up"
            )

    def test_short_formation_record_mitigate_close(self) -> None:
        short_formation_record_diagram = self.chained()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU2")
        short_formation_record_detected = diagram_swaps.detect_short_formations(
            self.store, DAY
        )
        self.assertEqual(short_formation_record_detected["count"], 2)
        short_formation_record_short = diagram_swaps.record_short_formation(
            self.store,
            "sam",
            "IC1",
            DAY,
            cause="stock_failure",
            diagram_reference=short_formation_record_diagram.reference,
        )
        self.assertEqual(short_formation_record_short.planned_seats, 100)
        self.assertEqual(short_formation_record_short.actual_seats, 80)
        self.assertEqual(short_formation_record_short.shortfall_seats, 20)
        with self.assert_error("short_exists"):
            diagram_swaps.record_short_formation(
                self.store, "sam", "IC1", DAY, cause="other", planned_seats=100
            )
        short_formation_record_mitigated = diagram_swaps.transition_short_formation(
            self.store,
            "sam",
            short_formation_record_short.reference,
            "mitigated",
            mitigation="accept",
            notice_issued=True,
        )
        self.assertTrue(short_formation_record_mitigated.notice_issued)
        short_formation_record_closed = diagram_swaps.transition_short_formation(
            self.store,
            "sam",
            short_formation_record_short.reference,
            "closed",
        )
        self.assertEqual(short_formation_record_closed.status, "closed")

    def test_full_formation_is_not_short(self) -> None:
        self.assign_unit("DMU1")
        with self.assert_error("short_not_short"):
            diagram_swaps.record_short_formation(
                self.store, "sam", "IC1", DAY, cause="other", planned_seats=100
            )


class ReportTests(DiagramTestCase):
    def test_efficiency_and_day_board(self) -> None:
        efficiency_and_day_diagram = self.chained()
        efficiency_and_day_efficiency = diagram_reports.efficiency(
            self.store, efficiency_and_day_diagram.reference
        )
        self.assertEqual(efficiency_and_day_efficiency["revenue_min"], 62)
        self.assertEqual(efficiency_and_day_efficiency["span_min"], 77)
        self.assertEqual(efficiency_and_day_efficiency["utilisation_percent"], 80.5)
        day = diagram_reports.day_efficiency(self.store, DAY)
        self.assertEqual(day["fleet_utilisation_percent"], 80.5)

    def test_crew_linkage_gaps_then_linked(self) -> None:
        crew_linkage_gaps_diagram = self.chained()
        crew_linkage_gaps_linkage = diagram_reports.crew_linkage(
            self.store, crew_linkage_gaps_diagram.reference
        )
        self.assertFalse(crew_linkage_gaps_linkage["linked"])
        self.add_driver("DRV1")
        self.add_driver("DRV2")
        self.assign_crew("DRV1")
        from railora import crew_roster

        crew_roster.assign_crew(self.store, "sam", "IC2", DAY, "DRV2")
        link_kwargs = {"role": "driver", "from_seq": 1, "to_seq": 1}
        diagram_reports.link_crew(
            self.store,
            "sam",
            crew_linkage_gaps_diagram.reference,
            "DRV1",
            **link_kwargs,
        )
        diagram_reports.link_crew(
            self.store,
            "sam",
            crew_linkage_gaps_diagram.reference,
            "DRV2",
            role="driver",
            from_seq=3,
            to_seq=3,
        )
        crew_linkage_gaps_linkage = diagram_reports.crew_linkage(
            self.store, crew_linkage_gaps_diagram.reference
        )
        self.assertTrue(crew_linkage_gaps_linkage["linked"], crew_linkage_gaps_linkage)
        with self.assert_error("crew_link_exists"):
            diagram_reports.link_crew(
                self.store,
                "sam",
                crew_linkage_gaps_diagram.reference,
                "DRV1",
                **link_kwargs,
            )

    def test_snapshot_plan_report_contingency(self) -> None:
        self.chained()
        snapshot_plan_report_disruption = disruptions.declare_disruption(
            self.store,
            "sam",
            cause="weather",
            severity="severe",
            title="Storm",
            declared_on=DAY,
            declared_min=parse_clock("06:00"),
            station="ALP",
        )
        snapshot_plan_report_contingency = diagrams.create_diagram(
            self.store,
            "sam",
            "DMU2",
            DAY,
            start_station="ALP",
            kind="contingency",
            disruption_reference=snapshot_plan_report_disruption.reference,
        )
        self.leg(snapshot_plan_report_contingency, "service", service_code="IC1")
        snapshot_plan_report_board = diagram_reports.contingency_board(self.store, DAY)
        self.assertEqual(snapshot_plan_report_board["count"], 1)
        snapshot_plan_report_snapshot = diagram_reports.snapshot(
            self.store, on_date=DAY
        )
        self.assertEqual(snapshot_plan_report_snapshot["diagrams"], 2)
        self.assertEqual(snapshot_plan_report_snapshot["contingency"], 1)
        snapshot_plan_report_plan = diagram_reports.diagram_plan(
            self.store, on_date=DAY, horizon_days=7
        )
        self.assertEqual(len(snapshot_plan_report_plan["draft_diagrams"]), 1)  # type: ignore[arg-type]
        snapshot_plan_report_report = diagram_reports.diagram_report(
            self.store, DAY, DAY
        )
        self.assertEqual(snapshot_plan_report_report["diagrams"], 2)
        self.assertEqual(snapshot_plan_report_report["service_legs"], 3)

    def test_reference_handbook_glossary_standards(self) -> None:
        self.assertIn("building_a_diagram", diagram_reference.handbook_topics())
        self.assertIn("overnight_stabling", diagram_reference.handbook_topics())
        self.assertIn("disruption_recovery", diagram_reference.handbook_topics())
        self.assertIn("step_up", diagram_reference.glossary_terms())
        self.assertIn("seat_kilometres", diagram_reference.glossary_terms())
        overnight = diagram_reference.handbook_entry("overnight_stabling")
        self.assertIn("tomorrow", str(overnight["title"]).lower())
        self.assertIn("unit_diagram", diagram_reference.glossary_terms())
        reference_handbook_glossary_standard = diagram_reference.standard("turnaround")
        self.assertEqual(reference_handbook_glossary_standard["default_min"], 8)
        self.assertTrue(diagram_reference.standard_search("turnaround"))
        self.assertIn("swap_reasons", diagram_reference.standard_names())
        self.assertIn("short_causes", diagram_reference.standard_names())
        swap_standard = diagram_reference.standard("swap_reasons")
        self.assertIn("step_up", swap_standard["reasons"])  # type: ignore[operator]
        leg_clock = diagram_reference.standard("leg_clock")
        self.assertEqual(leg_clock["max_min"], 2879)
        self.assertIn("leg_clock", diagram_reference.standard_names())
        crew_standard = diagram_reference.standard("crew_linkage")
        self.assertIn("qualified", str(crew_standard["note"]))
        short_standard = diagram_reference.standard("short_causes")
        self.assertIn("stock_failure", short_standard["causes"])  # type: ignore[operator]

    def test_health_warnings_and_metrics(self) -> None:
        self.chained()
        health_warnings_and_health = observability.health(self.store, on_date=DAY)
        health_warnings_and_warnings = health_warnings_and_health["warnings"]
        assert isinstance(health_warnings_and_warnings, dict)
        self.assertEqual(health_warnings_and_warnings["draft_diagrams_on_day"], 0)
        self.assertEqual(health_warnings_and_warnings["open_short_formations"], 0)
        health_warnings_and_text = observability.metrics_text(self.store)
        self.assertIn(
            'railora_diagrams_by_status{status="published"} 1', health_warnings_and_text
        )
        self.assertIn(
            'railora_diagram_legs_by_kind{status="service"} 2', health_warnings_and_text
        )

    def test_v56_database_upgrades_to_v57(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            upgraded = upgraded_store(directory, upto=56)
            try:
                self.assertEqual(upgraded.schema_version, 64)
                v56_database_upgrades_names = table_names(upgraded)
                self.assertTrue(
                    {
                        "unit_diagrams",
                        "diagram_legs",
                        "maintenance_windows",
                        "diagram_swaps",
                        "short_formations",
                        "diagram_crew_links",
                    }
                    <= v56_database_upgrades_names
                )
            finally:
                upgraded.close()


if __name__ == "__main__":
    unittest.main()

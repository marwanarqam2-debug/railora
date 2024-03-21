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
        timetable.add_stop(
            self.store, "sam", "IC2", DAY, "CRD", departure_min=parse_clock("09:45"), platform=2
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "BRK",
            arrival_min=parse_clock("10:00"),
            departure_min=parse_clock("10:02"),
            platform=1,
        )
        timetable.add_stop(
            self.store, "sam", "IC2", DAY, "ALP", arrival_min=parse_clock("10:17"), platform=1
        )
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        depots.add_depot(self.store, "sam", "DEP1", station_code="ALP", name="Alpine depot")
        depots.add_road(
            self.store, "sam", "DEP1", "R1", kind="stabling", length_m=200, road_electrified=True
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

    def chained(self, publish: bool = True) -> diagrams.UnitDiagram:
        diagram = self.diagram()
        diagram_legs.add_leg(
            self.store, "sam", diagram.reference, "service", service_code="IC1", planned_seats=100
        )
        diagram_legs.add_leg(
            self.store,
            "sam",
            diagram.reference,
            "turnaround",
            from_station="CRD",
            starts_min=parse_clock("09:30"),
            ends_min=parse_clock("09:45"),
        )
        diagram_legs.add_leg(
            self.store, "sam", diagram.reference, "service", service_code="IC2", planned_seats=100
        )
        if publish:
            diagram = diagram_legs.transition_diagram(
                self.store, "sam", diagram.reference, "published"
            )
        return diagram


class DiagramRegisterTests(DiagramTestCase):
    def test_create_chain_publish_and_detail(self) -> None:
        diagram = self.chained()
        self.assertEqual(diagram.status, "published")
        detail = diagram_legs.diagram_detail(self.store, diagram.reference)
        self.assertEqual(detail["unit"], "DMU1")
        self.assertEqual(detail["problems"], [])
        summary = detail["summary"]
        assert isinstance(summary, dict)
        self.assertEqual(summary["service_legs"], 2)
        self.assertEqual(summary["distance_m"], 60800)
        self.assertEqual(summary["end_station"], "ALP")
        legs = detail["legs"]
        assert isinstance(legs, list)
        self.assertEqual(legs[0]["service"], "IC1")
        self.assertEqual(legs[0]["starts"], "09:00")

    def test_one_live_base_diagram_per_unit_day(self) -> None:
        self.diagram()
        with self.assert_error("diagram_exists"):
            self.diagram()

    def test_contingency_needs_disruption_and_base_refuses_one(self) -> None:
        with self.assert_error("diagram_contingency_disruption"):
            self.diagram(kind="contingency")
        disruption = disruptions.declare_disruption(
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
            self.diagram(disruption_reference=disruption.reference)
        contingency = self.diagram(kind="contingency", disruption_reference=disruption.reference)
        self.assertEqual(contingency.disruption_reference, disruption.reference)

    def test_leg_must_chain_from_previous_arrival(self) -> None:
        diagram = self.diagram()
        with self.assert_error("diagram_leg_chain"):
            diagram_legs.add_leg(
                self.store, "sam", diagram.reference, "service", service_code="IC2"
            )
        diagram_legs.add_leg(self.store, "sam", diagram.reference, "service", service_code="IC1")
        with self.assert_error("diagram_leg_duplicate"):
            diagram_legs.add_leg(
                self.store, "sam", diagram.reference, "service", service_code="IC1"
            )
        with self.assert_error("diagram_leg_overlap"):
            diagram_legs.add_leg(
                self.store,
                "sam",
                diagram.reference,
                "turnaround",
                from_station="CRD",
                starts_min=parse_clock("09:20"),
                ends_min=parse_clock("09:40"),
            )

    def test_empty_move_and_remove_leg_renumbers(self) -> None:
        diagram = self.diagram()
        diagram_legs.add_leg(
            self.store,
            "sam",
            diagram.reference,
            "empty",
            from_station="ALP",
            to_station="BRK",
            starts_min=parse_clock("07:00"),
            ends_min=parse_clock("07:20"),
            distance_m=18400,
        )
        diagram_legs.add_leg(
            self.store,
            "sam",
            diagram.reference,
            "turnaround",
            from_station="BRK",
            starts_min=parse_clock("07:20"),
            ends_min=parse_clock("07:40"),
        )
        detail = diagram_legs.remove_leg(self.store, "sam", diagram.reference, 1)
        legs = detail["legs"]
        assert isinstance(legs, list)
        self.assertEqual([leg["seq"] for leg in legs], [1])
        with self.assert_error("diagram_leg_missing"):
            diagram_legs.remove_leg(self.store, "sam", diagram.reference, 9)

    def test_publish_refuses_short_turnaround(self) -> None:
        diagram = self.diagram(min_turnaround_min=30)
        diagram_legs.add_leg(self.store, "sam", diagram.reference, "service", service_code="IC1")
        diagram_legs.add_leg(self.store, "sam", diagram.reference, "service", service_code="IC2")
        with self.assert_error("diagram_chain"):
            diagram_legs.transition_diagram(self.store, "sam", diagram.reference, "published")

    def test_copy_to_next_day_rebinds_services(self) -> None:
        diagram = self.chained()
        next_day = "2026-12-25"
        for code, dep, arr in (("IC1", "09:00", "09:30"), ("IC2", "09:45", "10:17")):
            timetable.create_service(self.store, "sam", code, next_day)
            origin, destination = ("ALP", "CRD") if code == "IC1" else ("CRD", "ALP")
            timetable.add_stop(
                self.store,
                "sam",
                code,
                next_day,
                origin,
                departure_min=parse_clock(dep),
                platform=1,
            )
            timetable.add_stop(
                self.store,
                "sam",
                code,
                next_day,
                destination,
                arrival_min=parse_clock(arr),
                platform=1,
            )
        copied = diagram_legs.copy_diagram(
            self.store, "sam", diagram.reference, diagram_date=next_day
        )
        self.assertEqual(copied.status, "draft")
        self.assertEqual(copied.leg_count, 3)

    def test_list_filters(self) -> None:
        self.chained()
        self.assertEqual(len(diagrams.list_diagrams(self.store, on_date=DAY)), 1)
        self.assertEqual(len(diagrams.list_diagrams(self.store, unit_code="DMU2")), 0)
        self.assertEqual(len(diagrams.list_diagrams(self.store, status="published")), 1)


class FeasibilityTests(DiagramTestCase):
    def test_feasible_diagram_with_formation_warning(self) -> None:
        diagram = self.chained()
        verdict = diagram_feasibility.feasibility(self.store, diagram.reference)
        self.assertTrue(verdict["feasible"], verdict)
        warnings = verdict["warnings"]
        assert isinstance(warnings, list)
        self.assertTrue(any("not in the formation" in warning for warning in warnings))
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU1")
        verdict = diagram_feasibility.feasibility(self.store, diagram.reference)
        self.assertEqual(verdict["warnings"], [])

    def test_electric_unit_over_unelectrified_section_infeasible(self) -> None:
        stock.add_unit(
            self.store,
            "sam",
            "EMU1",
            kind="emu",
            power="electric",
            home_station="ALP",
            seats=200,
            collector_kind="pantograph",
            supply_voltage_v=25000,
            max_current_a=800,
            rated_power_kw=3000,
            height_mm=3900,
        )
        diagram = diagrams.create_diagram(self.store, "sam", "EMU1", DAY, start_station="ALP")
        diagram_legs.add_leg(self.store, "sam", diagram.reference, "service", service_code="IC1")
        verdict = diagram_feasibility.feasibility(self.store, diagram.reference)
        self.assertFalse(verdict["feasible"])
        problems = verdict["problems"]
        assert isinstance(problems, list)
        self.assertTrue(any("unelectrified" in problem for problem in problems))
        self.assertTrue(any("supply unstated" in problem for problem in problems))

    def test_maintenance_window_blocks_and_transitions(self) -> None:
        diagram = self.chained()
        window = diagram_feasibility.book_window(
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
        verdict = diagram_feasibility.feasibility(self.store, diagram.reference)
        self.assertFalse(verdict["feasible"])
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
        diagram_feasibility.transition_window(self.store, "sam", window.reference, "booked")
        diagram_feasibility.transition_window(self.store, "sam", window.reference, "in_progress")
        done = diagram_feasibility.transition_window(
            self.store, "sam", window.reference, "completed"
        )
        self.assertEqual(done.status, "completed")
        self.assertEqual(done.duration_min, 105)
        verdict = diagram_feasibility.feasibility(self.store, diagram.reference)
        self.assertTrue(verdict["feasible"], verdict)

    def test_stabling_on_short_road_infeasible(self) -> None:
        depots.add_road(self.store, "sam", "DEP1", "R9", kind="stabling", length_m=10)
        diagram = self.diagram()
        diagram_legs.add_leg(
            self.store,
            "sam",
            diagram.reference,
            "stabling",
            from_station="ALP",
            to_station="ALP",
            starts_min=parse_clock("05:00"),
            ends_min=parse_clock("08:00"),
            depot_code="DEP1",
            road_code="R9",
        )
        verdict = diagram_feasibility.feasibility(self.store, diagram.reference)
        problems = verdict["problems"]
        assert isinstance(problems, list)
        self.assertTrue(any("free" in problem for problem in problems))

    def test_day_board(self) -> None:
        self.chained()
        board = diagram_feasibility.day_board(self.store, DAY)
        self.assertEqual(board["count"], 1)
        self.assertEqual(board["feasible"], 1)


class SwapAndShortTests(DiagramTestCase):
    def test_swap_plan_apply_exchanges_formation(self) -> None:
        diagram = self.chained()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        swap = diagram_swaps.plan_swap(
            self.store,
            "sam",
            "IC1",
            DAY,
            "DMU1",
            "DMU2",
            reason="failure",
            diagram_reference=diagram.reference,
            notice_issued=True,
        )
        self.assertEqual(swap.seats_before, 120)
        self.assertEqual(swap.seats_after, 80)
        applied = diagram_swaps.transition_swap(self.store, "sam", swap.reference, "applied")
        self.assertEqual(applied.status, "applied")
        formation = stock.formation(self.store, timetable.get_service(self.store, "IC1", DAY))
        self.assertEqual([unit.code for unit in formation], ["DMU2"])

    def test_swap_refuses_unformed_outgoing(self) -> None:
        with self.assert_error("swap_out_not_formed"):
            diagram_swaps.plan_swap(self.store, "sam", "IC1", DAY, "DMU1", "DMU2", reason="step_up")

    def test_short_formation_record_mitigate_close(self) -> None:
        diagram = self.chained()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU2")
        detected = diagram_swaps.detect_short_formations(self.store, DAY)
        self.assertEqual(detected["count"], 2)
        short = diagram_swaps.record_short_formation(
            self.store,
            "sam",
            "IC1",
            DAY,
            cause="stock_failure",
            diagram_reference=diagram.reference,
        )
        self.assertEqual(short.planned_seats, 100)
        self.assertEqual(short.actual_seats, 80)
        self.assertEqual(short.shortfall_seats, 20)
        with self.assert_error("short_exists"):
            diagram_swaps.record_short_formation(
                self.store, "sam", "IC1", DAY, cause="other", planned_seats=100
            )
        mitigated = diagram_swaps.transition_short_formation(
            self.store, "sam", short.reference, "mitigated", mitigation="accept", notice_issued=True
        )
        self.assertTrue(mitigated.notice_issued)
        closed = diagram_swaps.transition_short_formation(
            self.store, "sam", short.reference, "closed"
        )
        self.assertEqual(closed.status, "closed")

    def test_full_formation_is_not_short(self) -> None:
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        with self.assert_error("short_not_short"):
            diagram_swaps.record_short_formation(
                self.store, "sam", "IC1", DAY, cause="other", planned_seats=100
            )


class ReportTests(DiagramTestCase):
    def test_efficiency_and_day_board(self) -> None:
        diagram = self.chained()
        efficiency = diagram_reports.efficiency(self.store, diagram.reference)
        self.assertEqual(efficiency["revenue_min"], 62)
        self.assertEqual(efficiency["span_min"], 77)
        self.assertEqual(efficiency["utilisation_percent"], 80.5)
        day = diagram_reports.day_efficiency(self.store, DAY)
        self.assertEqual(day["fleet_utilisation_percent"], 80.5)

    def test_crew_linkage_gaps_then_linked(self) -> None:
        diagram = self.chained()
        linkage = diagram_reports.crew_linkage(self.store, diagram.reference)
        self.assertFalse(linkage["linked"])
        self.add_driver("DRV1")
        self.assign_crew("DRV1")
        from railora import crew_roster

        crew_roster.assign_crew(self.store, "sam", "IC2", DAY, "DRV1")
        diagram_reports.link_crew(
            self.store, "sam", diagram.reference, "DRV1", role="driver", from_seq=1, to_seq=3
        )
        linkage = diagram_reports.crew_linkage(self.store, diagram.reference)
        self.assertTrue(linkage["linked"], linkage)
        with self.assert_error("crew_link_exists"):
            diagram_reports.link_crew(
                self.store, "sam", diagram.reference, "DRV1", role="driver", from_seq=1, to_seq=3
            )

    def test_snapshot_plan_report_contingency(self) -> None:
        self.chained()
        disruption = disruptions.declare_disruption(
            self.store,
            "sam",
            cause="weather",
            severity="severe",
            title="Storm",
            declared_on=DAY,
            declared_min=parse_clock("06:00"),
            station="ALP",
        )
        contingency = diagrams.create_diagram(
            self.store,
            "sam",
            "DMU2",
            DAY,
            start_station="ALP",
            kind="contingency",
            disruption_reference=disruption.reference,
        )
        diagram_legs.add_leg(
            self.store, "sam", contingency.reference, "service", service_code="IC1"
        )
        board = diagram_reports.contingency_board(self.store, DAY)
        self.assertEqual(board["count"], 1)
        snapshot = diagram_reports.snapshot(self.store, on_date=DAY)
        self.assertEqual(snapshot["diagrams"], 2)
        self.assertEqual(snapshot["contingency"], 1)
        plan = diagram_reports.diagram_plan(self.store, on_date=DAY, horizon_days=7)
        self.assertEqual(len(plan["draft_diagrams"]), 1)  # type: ignore[arg-type]
        report = diagram_reports.diagram_report(self.store, DAY, DAY)
        self.assertEqual(report["diagrams"], 2)
        self.assertEqual(report["service_legs"], 3)

    def test_reference_handbook_glossary_standards(self) -> None:
        self.assertIn("building_a_diagram", diagram_reference.handbook_topics())
        self.assertIn("unit_diagram", diagram_reference.glossary_terms())
        standard = diagram_reference.standard("turnaround")
        self.assertEqual(standard["default_min"], 8)
        self.assertTrue(diagram_reference.standard_search("turnaround"))

    def test_health_warnings_and_metrics(self) -> None:
        self.chained()
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertEqual(warnings["draft_diagrams_on_day"], 0)
        self.assertEqual(warnings["open_short_formations"], 0)
        text = observability.metrics_text(self.store)
        self.assertIn('railora_diagrams_by_status{status="published"} 1', text)
        self.assertIn('railora_diagram_legs_by_kind{status="service"} 2', text)

    def test_v56_database_upgrades_to_v57(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            upgraded = upgraded_store(directory, upto=56)
            try:
                self.assertEqual(upgraded.schema_version, 57)
                names = table_names(upgraded)
                self.assertTrue(
                    {
                        "unit_diagrams",
                        "diagram_legs",
                        "maintenance_windows",
                        "diagram_swaps",
                        "short_formations",
                        "diagram_crew_links",
                    }
                    <= names
                )
            finally:
                upgraded.close()


if __name__ == "__main__":
    unittest.main()

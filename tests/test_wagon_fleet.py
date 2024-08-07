"""Wagon register, compatibility, inspections, defects, detentions."""

from __future__ import annotations

from datetime import date

from railora import stock, wagon_inspections, wagons
from railora_fixtures import WagonTestCase


class RegisterTest(WagonTestCase):
    def test_profiles_present_joined_identity(self) -> None:
        profile = wagons.get_profile(self.store, "WAG1")
        self.assertEqual(profile.wagon_type, "tank")
        self.assertEqual(profile.capacity_kg, 60000)
        self.assertEqual(profile.gross_kg, 80000)
        self.assertEqual(profile.hazards, ("none", "flammable", "corrosive"))
        presented = profile.to_dict()
        self.assertEqual(presented["permitted_hazards"], ["none", "flammable", "corrosive"])
        self.assertEqual(presented["volume_m3"], 60.0)
        self.assertNotIn("unit_id", presented)

    def test_list_filters_and_summary(self) -> None:
        self.assertEqual(
            [p.unit_code for p in wagons.list_profiles(self.store, wagon_type="tank")],
            ["WAG1"],
        )
        self.assertEqual(len(wagons.list_profiles(self.store, owner_code="ACME")), 1)
        summary = wagons.fleet_summary(self.store)
        self.assertEqual(summary["wagons"], 3)
        self.assertEqual(summary["capacity_kg"], 150000)
        self.assertEqual(summary["unprofiled"], 0)
        self.assertFalse(summary["partial"])

    def test_unprofiled_wagon_named(self) -> None:
        stock.add_unit(
            self.store,
            "sam",
            "WAG9",
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=30000,
        )
        self.assertEqual([unit.code for unit in wagons.unprofiled_wagons(self.store)], ["WAG9"])
        summary = wagons.fleet_summary(self.store)
        self.assertTrue(summary["partial"])
        with self.assert_error("wagon_profile_not_found"):
            wagons.get_profile(self.store, "WAG9")

    def test_register_refusals(self) -> None:
        with self.assert_error("wagon_profile_exists"):
            wagons.register_wagon(
                self.store,
                "sam",
                "WAG1",
                wagons.ProfileDraft(wagon_type="tank", volume_litres=1000),
            )
        stock.add_unit(
            self.store,
            "sam",
            "DMU1",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=50,
        )
        with self.assert_error("not_a_wagon"):
            wagons.register_wagon(
                self.store,
                "sam",
                "DMU1",
                wagons.ProfileDraft(wagon_type="covered", volume_litres=1),
            )
        stock.add_unit(self.store, "sam", "WAG8", kind="wagon", power="none", home_station="ALP")
        with self.assert_error("wagon_no_capacity"):
            wagons.register_wagon(self.store, "sam", "WAG8", wagons.ProfileDraft(wagon_type="open"))

    def test_type_bounds_hazard_permit(self) -> None:
        with self.assert_error("hazard_type_unsuitable"):
            wagons.parse_hazards("none,explosive", "tank")
        with self.assert_error("hazard_type_unsuitable"):
            wagons.parse_hazards("flammable", "open")
        self.assertEqual(wagons.parse_hazards("toxic", "tank"), "none,toxic")

    def test_volume_type_must_state_volume(self) -> None:
        stock.add_unit(
            self.store,
            "sam",
            "WAG7",
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=30000,
        )
        with self.assert_error("wagon_volume_required"):
            wagons.register_wagon(self.store, "sam", "WAG7", wagons.ProfileDraft(wagon_type="tank"))

    def test_update_profile_restates_whole(self) -> None:
        updated = wagons.update_profile(
            self.store,
            "pat",
            "WAG3",
            wagons.ProfileDraft(
                wagon_type="timber",
                tare_kg=18000,
                brake_system="dual",
                coupler_kind="buckeye",
                inspection_interval_days=90,
            ),
        )
        self.assertEqual(updated.wagon_type, "timber")
        self.assertEqual(updated.brake_system, "dual")
        self.assertEqual(updated.inspection_interval_days, 90)


class CompatibilityTest(WagonTestCase):
    def test_compatible_load(self) -> None:
        verdict = wagons.compatibility(
            self.store,
            "WAG1",
            hazard_class="flammable",
            weight_kg=40000,
            brake_system="air",
            coupler_kind="screw",
            gauge_mm=1435,
        )
        self.assertTrue(verdict["compatible"])
        self.assertEqual(verdict["problems"], [])

    def test_every_problem_named(self) -> None:
        verdict = wagons.compatibility(
            self.store,
            "WAG3",
            hazard_class="toxic",
            weight_kg=99000,
            brake_system="vacuum",
            coupler_kind="bar",
            gauge_mm=1520,
            loading_gauge="wide",
        )
        codes = [row["code"] for row in verdict["problems"]]  # type: ignore[union-attr]
        self.assertEqual(
            codes,
            [
                "wagon_overloaded",
                "hazard_type_unsuitable",
                "brake_incompatible",
                "coupler_incompatible",
                "gauge_mismatch",
                "loading_gauge_mismatch",
            ],
        )
        self.assertTrue(verdict["partial"])

    def test_permit_narrows_type(self) -> None:
        verdict = wagons.compatibility(self.store, "WAG2", hazard_class="toxic", weight_kg=1000)
        self.assertEqual(verdict["problems"][0]["code"], "hazard_not_permitted")  # type: ignore[index]

    def test_brake_and_coupler_mating(self) -> None:
        self.assertTrue(wagons.brake_compatible("dual", "vacuum"))
        self.assertFalse(wagons.brake_compatible("none", "air"))
        self.assertFalse(wagons.brake_compatible("air", "vacuum"))
        self.assertTrue(wagons.coupler_compatible("buckeye", "automatic"))
        self.assertFalse(wagons.coupler_compatible("bar", "screw"))

    def test_unavailable_wagon_incompatible(self) -> None:
        stock.set_unit_status(self.store, "sam", "WAG1", "maintenance")
        verdict = wagons.compatibility(self.store, "WAG1", weight_kg=1000)
        self.assertEqual(verdict["problems"][0]["code"], "wagon_not_available")  # type: ignore[index]
        with self.assert_error("wagon_not_available"):
            wagons.require_compatible(self.store, "WAG1", weight_kg=1000)


class FitnessTest(WagonTestCase):
    def test_inspection_next_due_from_interval(self) -> None:
        latest = wagon_inspections.latest_inspection(
            self.store, wagons.get_profile(self.store, "WAG1").unit_id
        )
        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual(latest.next_due_on, "2027-05-30")
        state = wagon_inspections.inspection_state(
            self.store, wagons.get_profile(self.store, "WAG1"), date(2026, 12, 24)
        )
        self.assertEqual(state["state"], "current")

    def test_brake_test_needs_force(self) -> None:
        with self.assert_error("brake_force_required"):
            wagon_inspections.record_inspection(
                self.store,
                "sam",
                "WAG1",
                wagon_inspections.InspectionDraft(
                    kind="brake_test",
                    inspected_on="2026-12-20",
                    inspector="pat",
                    result="pass",
                ),
            )
        recorded = wagon_inspections.record_inspection(
            self.store,
            "sam",
            "WAG1",
            wagon_inspections.InspectionDraft(
                kind="brake_test",
                inspected_on="2026-12-20",
                inspector="pat",
                result="conditional",
                brake_force_kn=420,
            ),
        )
        self.assertEqual(recorded.brake_force_kn, 420)

    def test_failed_inspection_makes_unfit(self) -> None:
        wagon_inspections.record_inspection(
            self.store,
            "sam",
            "WAG2",
            wagon_inspections.InspectionDraft(
                kind="damage",
                inspected_on="2026-12-23",
                inspector="pat",
                result="fail",
            ),
        )
        problems = wagon_inspections.fitness_problems(
            self.store, wagons.get_profile(self.store, "WAG2"), date(2026, 12, 24)
        )
        self.assertEqual([row["code"] for row in problems], ["wagon_inspection_lapsed"])

    def test_overdue_and_never_inspected(self) -> None:
        state = wagon_inspections.inspection_state(
            self.store, wagons.get_profile(self.store, "WAG1"), date(2027, 6, 1)
        )
        self.assertEqual(state["state"], "overdue")
        stock.add_unit(
            self.store,
            "sam",
            "WAG6",
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=30000,
        )
        wagons.register_wagon(self.store, "sam", "WAG6", wagons.ProfileDraft(wagon_type="open"))
        state = wagon_inspections.inspection_state(
            self.store, wagons.get_profile(self.store, "WAG6"), date(2026, 12, 24)
        )
        self.assertEqual(state["state"], "never_inspected")

    def test_defect_clock_and_lifecycle(self) -> None:
        defect = wagon_inspections.report_defect(
            self.store,
            "sam",
            "WAG1",
            wagon_inspections.DefectDraft(
                category="brake",
                severity="critical",
                description="brake cylinder leaking",
                reported_on="2026-12-24",
            ),
        )
        self.assertEqual(defect.due_on, "2026-12-25")
        with self.assert_error("defect_evidence_required"):
            wagon_inspections.transition_defect(self.store, "sam", defect.reference, "rectified")
        wagon_inspections.transition_defect(self.store, "sam", defect.reference, "repairing")
        closed = wagon_inspections.transition_defect(
            self.store,
            "pat",
            defect.reference,
            "rectified",
            evidence="cylinder replaced, brake test passed",
        )
        self.assertEqual(closed.status, "rectified")
        self.assertEqual(closed.closed_by, "pat")

    def test_defect_due_may_only_tighten(self) -> None:
        with self.assert_error("defect_due_clock"):
            wagon_inspections.report_defect(
                self.store,
                "sam",
                "WAG1",
                wagon_inspections.DefectDraft(
                    category="wheel",
                    severity="major",
                    description="flange wear",
                    reported_on="2026-12-24",
                    due_on="2027-02-01",
                ),
            )

    def test_duplicate_open_defect_refused(self) -> None:
        draft = wagon_inspections.DefectDraft(
            category="door",
            severity="minor",
            description="door seal torn",
            reported_on="2026-12-24",
        )
        wagon_inspections.report_defect(self.store, "sam", "WAG2", draft)
        with self.assert_error("defect_already_open"):
            wagon_inspections.report_defect(self.store, "sam", "WAG2", draft)

    def test_critical_defect_blocks_fitness(self) -> None:
        wagon_inspections.report_defect(
            self.store,
            "sam",
            "WAG3",
            wagon_inspections.DefectDraft(
                category="wheel",
                severity="critical",
                description="cracked tyre",
                reported_on="2026-12-24",
            ),
        )
        board = wagon_inspections.fitness_board(self.store, "2026-12-24")
        self.assertEqual(board["unfit"], 1)
        self.assertTrue(board["partial"])

    def test_detention_lifecycle(self) -> None:
        detention = wagon_inspections.detain_wagon(
            self.store,
            "sam",
            "WAG1",
            wagon_inspections.DetentionDraft(
                reason="customs",
                authority="border agency",
                detained_on="2026-12-24",
                terminal_code="ALPT",
            ),
        )
        with self.assert_error("wagon_already_detained"):
            wagon_inspections.detain_wagon(
                self.store,
                "sam",
                "WAG1",
                wagon_inspections.DetentionDraft(
                    reason="customs",
                    authority="border agency",
                    detained_on="2026-12-24",
                ),
            )
        problems = wagon_inspections.fitness_problems(
            self.store, wagons.get_profile(self.store, "WAG1"), date(2026, 12, 24)
        )
        self.assertEqual(problems[0]["code"], "wagon_detained")
        released = wagon_inspections.release_detention(
            self.store, "pat", detention.reference, released_on="2026-12-26"
        )
        self.assertEqual(released.status, "released")
        with self.assert_error("detention_released"):
            wagon_inspections.release_detention(
                self.store, "pat", detention.reference, released_on="2026-12-27"
            )

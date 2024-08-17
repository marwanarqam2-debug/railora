"""Crossing standards and the operator handbook.

The ladder cases pin both ceilings: exposure alone and speed
alone each climb it, because a quiet crossing on a fast line and
a busy crossing on a slow line are dangerous for different
reasons. The fencing cases pin the land uses whose failure modes
differ most, and the handbook cases pin that every entry ends in
commands an operator can actually run.
"""

from __future__ import annotations

import unittest

from railora import crossing_handbook as handbook_module
from railora import crossing_standards as standards
from railora_fixtures import RailoraTestCase


class ProtectionStandardTests(unittest.TestCase):
    def test_quiet_slow_crossing_is_honestly_passive(self) -> None:
        answer = standards.recommended_protection(400, 50)
        self.assertEqual(answer["recommended_protection"], "passive")

    def test_busy_crossing_climbs_to_barriers(self) -> None:
        answer = standards.recommended_protection(80000, 120)
        self.assertEqual(answer["recommended_protection"], "barriers")

    def test_speed_alone_climbs_the_ladder(self) -> None:
        answer = standards.recommended_protection(300, 160)
        self.assertEqual(answer["recommended_protection"], "barriers")

    def test_gap_names_steps_below_standard(self) -> None:
        gap = standards.protection_gap("lights_and_bells", 80000, 120)
        self.assertFalse(gap["meets_standard"])
        self.assertEqual(gap["gap_steps"], 1)
        self.assertIn("upgrade or close", str(gap["verdict"]))

    def test_fitted_barriers_meet_standard(self) -> None:
        gap = standards.protection_gap("barriers", 80000, 120)
        self.assertTrue(gap["meets_standard"])
        self.assertEqual(gap["gap_steps"], 0)


class FencingAndClearanceTests(unittest.TestCase):
    def test_school_fencing_is_tallest_and_tightest(self) -> None:
        school = standards.fencing_standard("school")
        self.assertEqual(school["height_m"], 2.0)
        self.assertEqual(school["inspection_interval_days"], 30)
        self.assertEqual(school["remedial_days"], 3)

    def test_livestock_failure_mode_is_stock(self) -> None:
        livestock = standards.fencing_standard("livestock")
        self.assertIn("stock", str(livestock["failure_mode"]))

    def test_unknown_land_use_refused(self) -> None:
        with self.assertRaises(Exception) as caught:
            standards.fencing_standard("airport")
        self.assertEqual(getattr(caught.exception, "code", ""), "validation_error")

    def test_clearance_triangle_grows_with_speed(self) -> None:
        slow = standards.vegetation_clearance(40)
        fast = standards.vegetation_clearance(125)
        self.assertLess(int(str(slow["rail_leg_m"])), int(str(fast["rail_leg_m"])))
        self.assertEqual(fast["rail_leg_m"], 315)
        self.assertEqual(fast["max_vegetation_height_cm"], 60)

    def test_standards_summary_lists_everything(self) -> None:
        summary = standards.standards_summary()
        ladder = summary["protection_ladder"]
        self.assertIsInstance(ladder, list)
        self.assertEqual(len(ladder), 5)
        self.assertIn("school", summary["fencing_land_uses"])  # type: ignore[operator]


class HandbookTests(RailoraTestCase):
    def test_every_entry_ends_in_commands(self) -> None:
        whole = handbook_module.handbook()
        entries = whole["entries"]
        self.assertIsInstance(entries, list)
        self.assertGreaterEqual(len(entries), 8)
        for entry in entries:
            self.assertTrue(entry["commands"], entry["topic"])  # type: ignore[index]
            self.assertTrue(entry["guidance"], entry["topic"])  # type: ignore[index]

    def test_entry_by_topic_and_search(self) -> None:
        fog = handbook_module.handbook_entry("fog")
        self.assertIn("blind", str(fog["guidance"]))
        found = handbook_module.handbook_search("attendant")
        self.assertGreaterEqual(int(str(found["match_count"])), 2)

    def test_unknown_topic_and_empty_search_refused(self) -> None:
        with self.assert_error("validation_error"):
            handbook_module.handbook_entry("earthquake")
        with self.assert_error("handbook_search"):
            handbook_module.handbook_search("submarine")

    def test_cli_reference_leaves(self) -> None:
        code, answer = self.run_cli(
            "crossing-reference",
            "protection-standard",
            "--traffic-moment",
            "80000",
            "--line-speed-kmh",
            "120",
            "--fitted",
            "lights_and_bells",
        )
        self.assertEqual((code, answer["gap_steps"]), (0, 1))  # type: ignore[index]
        code, entry = self.run_cli(
            "crossing-reference", "handbook", "--topic", "barrier_failure"
        )
        self.assertEqual(code, 0)
        self.assertIn("attendant", str(entry["guidance"]))  # type: ignore[index]
        code, fencing = self.run_cli(
            "crossing-reference", "fencing-standard", "--land-use", "housing"
        )
        self.assertEqual((code, fencing["height_m"]), (0, 1.8))  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()


class SurfaceSignagePedestrianTests(RailoraTestCase):
    def test_surface_standards_state_failure_modes(self) -> None:
        concrete = standards.surface_standard("concrete")
        self.assertEqual(concrete["renewal_years"], 25)
        asphalt = standards.surface_standard("asphalt")
        self.assertIn("flangeway", str(asphalt["failure_mode"]))
        with self.assert_error("validation_error"):
            standards.surface_standard("gravel")

    def test_signage_follows_protection(self) -> None:
        barriers = standards.signage_standard("barriers")
        self.assertIn("skirts", str(barriers["signs"]))
        passive = standards.signage_standard("passive")
        self.assertEqual(passive["signage_check_days"], 90)

    def test_pedestrian_routes_differ(self) -> None:
        cycleway = standards.pedestrian_standard("cycleway")
        self.assertIn("bicycle", str(cycleway["decision_point"]))
        bridleway = standards.pedestrian_standard("bridleway")
        self.assertIn("horseback", str(bridleway["gates"]))

    def test_renewal_due_by_age(self) -> None:
        due = standards.renewal_due(2010, "timber", 2022)
        self.assertTrue(due["renewal_due"])
        self.assertEqual(due["age_years"], 16)
        fresh = standards.renewal_due(2020, "concrete", 2022)
        self.assertFalse(fresh["renewal_due"])
        self.assertEqual(fresh["years_remaining"], 19)

    def test_cli_new_standard_leaves(self) -> None:
        code, surface = self.run_cli(
            "crossing-reference", "surface-standard", "--surface", "rubber"
        )
        self.assertEqual((code, surface["surface_kind"]), (0, "rubber"))  # type: ignore[index]
        code, signage = self.run_cli(
            "crossing-reference", "signage-standard", "--protection", "lights"
        )
        self.assertEqual((code, signage["protection"]), (0, "lights"))  # type: ignore[index]
        code, pedestrian = self.run_cli(
            "crossing-reference", "pedestrian-standard", "--route-kind", "footpath"
        )
        self.assertEqual((code, pedestrian["route_kind"]), (0, "footpath"))  # type: ignore[index]


class GlossaryAndChecklistTests(RailoraTestCase):
    def test_glossary_defines_register_terms(self) -> None:
        from railora import crossing_glossary as glossary_module

        entry = glossary_module.glossary_entry("traffic moment")
        self.assertEqual(entry["term"], "traffic moment")
        self.assertIn("exposure", str(entry["definition"]))
        whole = glossary_module.glossary()
        self.assertEqual(whole["count"], len(glossary_module.glossary_terms()))  # type: ignore[arg-type]
        with self.assert_error("glossary_term"):
            glossary_module.glossary_entry("earthquake")

    def test_glossary_search_finds_sighting_terms(self) -> None:
        from railora import crossing_glossary as glossary_module

        found = glossary_module.glossary_search("sighting")
        self.assertGreater(int(str(found["count"])), 2)
        with self.assert_error("glossary_search"):
            glossary_module.glossary_search("  ")

    def test_checklists_name_critical_items(self) -> None:
        from railora import crossing_checklists as checklists_module

        active = checklists_module.checklist("active")
        self.assertEqual(active["item_count"], 10)
        critical = active["critical_items"]
        self.assertIsInstance(critical, list)
        self.assertTrue(any("battery" in str(item) for item in critical))
        summary = checklists_module.checklist_summary()
        self.assertEqual(summary["total_items"], 46)
        with self.assert_error("validation_error"):
            checklists_module.checklist("airport")

    def test_cli_glossary_and_checklist_leaves(self) -> None:
        code, entry = self.run_cli(
            "crossing-reference", "glossary", "--term", "hotspot"
        )
        self.assertEqual((code, entry["key"]), (0, "hotspot"))  # type: ignore[index]
        code, checklist = self.run_cli(
            "crossing-reference", "checklist", "--kind", "vegetation"
        )
        self.assertEqual((code, checklist["kind"]), (0, "vegetation"))  # type: ignore[index]


class TrainingStandardTests(RailoraTestCase):
    def test_roles_state_refresher_and_duties(self) -> None:
        from railora import crossing_training as training_module

        attendant = training_module.role_standard("attendant")
        self.assertEqual(attendant["refresher_months"], 12)
        self.assertIn("degraded", str(attendant["duties"]))
        summary = training_module.training_summary()
        self.assertEqual(summary["role_count"], 8)
        self.assertEqual(summary["exercise_count"], 12)

    def test_refresher_due_by_interval(self) -> None:
        from railora import crossing_training as training_module

        due = training_module.refresher_due("attendant", "2025-01-15", "2026-12-24")
        self.assertTrue(due["due"])
        self.assertEqual(due["due_on"], "2026-01-15")
        fresh = training_module.refresher_due("inspector", "2026-06-01", "2026-12-24")
        self.assertFalse(fresh["due"])

    def test_exercises_state_pass_standard(self) -> None:
        from railora import crossing_training as training_module

        fog = training_module.exercise_standard("fog_passive_crossing")
        self.assertIn("blind", str(fog["pass_standard"]))
        with self.assert_error("validation_error"):
            training_module.exercise_standard("earthquake")

    def test_cli_training_leaves(self) -> None:
        code, role = self.run_cli(
            "crossing-reference", "training", "--role", "assessor"
        )
        self.assertEqual((code, role["role"]), (0, "assessor"))  # type: ignore[index]
        code, exercise = self.run_cli(
            "crossing-reference", "training", "--exercise", "power_failure"
        )
        self.assertEqual((code, exercise["exercise"]), (0, "power_failure"))  # type: ignore[index]


class WinterAndNewReferenceTests(RailoraTestCase):
    def test_winter_checklist_names_ice_items(self) -> None:
        from railora import crossing_checklists as checklists_module

        winter = checklists_module.checklist("winter")
        self.assertEqual(winter["item_count"], 6)
        critical = winter["critical_items"]
        self.assertIsInstance(critical, list)
        self.assertTrue(any("flangeways" in str(item) for item in critical))
        self.assertTrue(any("battery" in str(item) for item in critical))

    def test_new_glossary_terms_defined(self) -> None:
        from railora import crossing_glossary as glossary_module

        for term in (
            "desire_line",
            "cess",
            "fouling_point",
            "treadle",
            "track_circuit",
            "refuge",
            "cabinet",
            "possession",
            "value_of_time",
            "freezing_fog",
        ):
            entry = glossary_module.glossary_entry(term)
            self.assertEqual(entry["key"], term)
            self.assertTrue(str(entry["definition"]))

    def test_new_training_exercises(self) -> None:
        from railora import crossing_training as training_module

        for name in (
            "school_run_hotspot",
            "harvest_machinery",
            "ice_flangeway",
            "road_diversion",
        ):
            exercise = training_module.exercise_standard(name)
            self.assertEqual(exercise["exercise"], name)
            self.assertTrue(str(exercise["pass_standard"]))

    def test_cli_winter_checklist_leaf(self) -> None:
        code, checklist = self.run_cli(
            "crossing-reference", "checklist", "--kind", "winter"
        )
        self.assertEqual((code, checklist["kind"]), (0, "winter"))  # type: ignore[index]
        self.assertEqual(checklist["item_count"], 6)  # type: ignore[index]

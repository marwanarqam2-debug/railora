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
        code, entry = self.run_cli("crossing-reference", "handbook", "--topic", "barrier_failure")
        self.assertEqual(code, 0)
        self.assertIn("attendant", str(entry["guidance"]))  # type: ignore[index]
        code, fencing = self.run_cli(
            "crossing-reference", "fencing-standard", "--land-use", "housing"
        )
        self.assertEqual((code, fencing["height_m"]), (0, 1.8))  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()

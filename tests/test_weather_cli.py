"""Weather dispatch through the CLI: readings to seasonal plans.

The weather group had domain coverage but no suite driving its
own dispatch table. These tests walk it on the service stage: a
leaf-fall observation on ALP-BRK, the speed questions control
asks of it, and a seasonal plan drafted and approved over it.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase


class WeatherCliTests(ServiceTestCase):
    def observe_argv(self, phenomenon: str = "leaf_fall") -> tuple[str, ...]:
        words = (
            f"weather observe --phenomenon {phenomenon} --severity minor "
            f"--on {DAY} --start 05:30 --end 17:30 --section-from ALP "
            "--section-to BRK --adhesion-risk 75"
        )
        return tuple(words.split())

    def observe_leaf_fall(self) -> dict[str, object]:
        return self.cli_ok(*self.observe_argv())

    def test_observe_readings_and_withdraw(self) -> None:
        reading = self.observe_leaf_fall()
        self.assert_fields(reading, phenomenon="leaf_fall", place="ALP-BRK")
        reference = str(reading["reference"])
        readings = self.cli_list("weather", "readings", "--on", DAY)
        self.assertEqual([row["reference"] for row in readings], [reference])
        # Withdrawing a reading is a second person's act.
        status, withdrawn = self.run_cli(
            "weather",
            "reading-withdraw",
            reference,
            "--note",
            "gauge misread",
            actor="pat",
        )
        self.assertEqual(status, 0, withdrawn)
        self.assertEqual(withdrawn["status"], "withdrawn")

    def test_effective_speed_without_restriction(self) -> None:
        self.observe_leaf_fall()
        effective = self.cli_ok(
            "weather", "effective", "ALP", "BRK", "--on", DAY, "--at", "09:00"
        )
        self.assert_fields(
            effective, section="ALP-BRK", effective_kmh=120, closed=False
        )
        self.assertEqual(effective["weather_restrictions"], [])

    def test_impact_prices_a_limit_against_the_timetable(self) -> None:
        impact = self.cli_ok(
            "weather",
            "impact",
            "ALP",
            "BRK",
            "--on",
            DAY,
            "--start",
            "08:00",
            "--end",
            "10:00",
            "--limit-kmh",
            "100",
        )
        self.assert_fields(impact, affected=1, conflicts=0, limit_kmh=100)
        self.assertGreater(int(impact["extra_minutes_total"]), 0)  # type: ignore[arg-type]

    def test_coverage_names_the_uncovered_section(self) -> None:
        self.observe_leaf_fall()
        coverage = self.cli_partial("weather", "coverage", "--on", DAY)
        self.assert_fields(coverage, sections_covered=1, sections_total=2)
        self.assertEqual(coverage["uncovered_sections"], ["BRK-CRD"])

    def test_season_draft_approve_and_list(self) -> None:
        plan = self.cli_ok(
            "weather",
            "season-add",
            "LEAF26",
            "--kind",
            "leaf_fall",
            "--name",
            "Leaf-fall 2022",
            "--valid-from",
            "2026-10-01",
            "--valid-to",
            "2026-12-31",
            "--trigger",
            "leaf_fall",
            "--adhesion-risk-at-least",
            "70",
            "--speed-cap-kmh",
            "65",
            "--extra-minutes-per-leg",
            "3",
            "--treatment-interval-days",
            "2",
        )
        self.assert_fields(plan, code="LEAF26", kind="leaf_fall", speed_cap_kmh=65)
        status, approved = self.run_cli(
            "weather", "season-approve", "LEAF26", actor="pat"
        )
        self.assertEqual(status, 0, approved)
        self.assertEqual(approved["approved_by"], "pat")
        seasons = self.cli_list("weather", "seasons", "--on", DAY)
        self.assertEqual([row["code"] for row in seasons], ["LEAF26"])

    def test_pareto_ranks_the_observed_phenomenon(self) -> None:
        self.observe_leaf_fall()
        pareto = self.cli_ok("weather", "pareto", "--from", "2026-12-01", "--to", DAY)
        self.assert_fields(pareto, dominant_phenomenon="leaf_fall", readings=1)

    def test_unknown_phenomenon_is_refused(self) -> None:
        status, _payload = self.run_cli(*self.observe_argv("meteors"))
        self.assertIn(status, (1, 2))


if __name__ == "__main__":
    unittest.main()

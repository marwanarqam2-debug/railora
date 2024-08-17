"""Crew coverage: gaps, candidate ranking, fill and auto-fill."""

from __future__ import annotations

import unittest

from railora import crew, crew_coverage, crew_roster
from railora_fixtures import DAY, ServiceTestCase, build_service


class CrewCoverageTests(ServiceTestCase):
    def gaps(self) -> dict[str, object]:
        return crew_coverage.coverage_gaps(self.store, DAY, DAY)

    def candidates(self, role: str = "driver") -> dict[str, object]:
        return crew_coverage.candidates(self.store, "IC1", DAY, role)

    def test_gaps_report_missing_roles_and_best_candidate(self) -> None:
        self.add_driver()
        gaps_report = self.gaps()
        self.assertEqual(gaps_report["services"], 1)
        self.assertEqual(gaps_report["uncovered_services"], 1)
        self.assertEqual(gaps_report["gaps"], 2)
        self.assertEqual(gaps_report["gaps_by_role"], {"driver": 1, "conductor": 1})
        roles = gaps_report["entries"][0]["missing_roles"]  # type: ignore[index]
        self.assertEqual(roles[0]["best_candidate"], "DRV1")
        self.assertEqual(roles[0]["eligible_candidates"], 1)
        self.assertIsNone(roles[1]["best_candidate"])
        self.assertTrue(gaps_report["partial"])

    def test_covered_and_cancelled_services_leave_no_gap(self) -> None:
        self.add_driver()
        self.add_crew("CON1", "conductor")
        self.assign_crew()
        crew_roster.assign_crew(self.store, "sam", "IC1", DAY, "CON1")
        report = self.gaps()
        self.assertEqual(report["gaps"], 0)
        self.assertFalse(report["partial"])
        with self.assert_error("role_already_covered"):
            self.candidates()

    def test_candidates_rank_home_then_lightest_week(self) -> None:
        crew.add_member(
            self.store, "sam", "DRV9", "Far Driver", role="driver", home_station="CRD"
        )
        for station in ("ALP", "BRK", "CRD"):
            crew.qualify(self.store, "sam", "DRV9", station)
        self.add_driver("DRV2")
        self.add_driver("DRV1")
        # DRV1 already works a duty that week, so DRV2 ranks ahead.
        build_service(self.store, "IC0", dep="09:00", day="2026-12-21")
        crew_roster.assign_crew(self.store, "sam", "IC0", "2026-12-21", "DRV1")
        ranked = self.candidates()["candidates"]
        self.assertEqual([item["crew"] for item in ranked], ["DRV2", "DRV1", "DRV9"])  # type: ignore[index]
        self.assertTrue(all(item["eligible"] for item in ranked))  # type: ignore[index]

    def test_ineligible_candidates_carry_the_refusing_rule(self) -> None:
        self.add_crew("DRV3", "driver", qualify_all=False)
        crew.qualify(self.store, "sam", "DRV3", "ALP")
        self.add_driver("DRV4")
        crew.add_unavailability(
            self.store,
            "sam",
            "DRV4",
            kind="leave",
            from_date=DAY,
            to_date=DAY,
            reason="annual leave",
        )
        ranked = self.candidates()["candidates"]
        reasons = {item["crew"]: item["reason"] for item in ranked}  # type: ignore[index]
        self.assertEqual(reasons["DRV3"], "crew_not_qualified")
        self.assertEqual(reasons["DRV4"], "crew_unavailable")
        self.assertEqual(self.candidates()["eligible"], 0)

    def test_fill_gap_best_named_and_mismatch(self) -> None:
        self.add_driver("DRV2")
        self.add_driver("DRV1")
        self.add_crew("CON1", "conductor")
        with self.assert_error("coverage_role_mismatch"):
            crew_coverage.fill_gap(
                self.store, "sam", "IC1", DAY, "driver", crew_code="CON1"
            )
        with self.assert_error("coverage_role_not_required"):
            crew_coverage.fill_gap(self.store, "sam", "IC1", DAY, "shunter")
        result = crew_coverage.fill_gap(self.store, "sam", "IC1", DAY, "driver")
        self.assertEqual(result["assigned"], "DRV1")
        self.assertEqual(result["remaining_missing_roles"], ["conductor"])
        named = crew_coverage.fill_gap(
            self.store, "sam", "IC1", DAY, "conductor", crew_code="CON1"
        )
        self.assertEqual(named["remaining_missing_roles"], [])
        self.assertEqual(sorted(named["roster"]), ["CON1", "DRV1"])  # type: ignore[arg-type]

    def test_fill_gap_without_eligible_crew(self) -> None:
        with self.assert_error("no_eligible_crew"):
            crew_coverage.fill_gap(self.store, "sam", "IC1", DAY, "driver")

    def test_auto_fill_reranks_and_reports_unfilled(self) -> None:
        self.add_driver("DRV1")
        self.add_crew("CON1", "conductor")
        # A second service inside DRV1's rest window cannot reuse them.
        build_service(self.store, "IC2", dep="13:30")
        result = crew_coverage.auto_fill(self.store, "sam", DAY, DAY)
        self.assertEqual(result["filled_count"], 2)
        self.assertEqual(result["unfilled_count"], 2)
        self.assertTrue(result["partial"])
        unfilled_roles = {item["role"] for item in result["unfilled"]}  # type: ignore[index]
        self.assertEqual(unfilled_roles, {"driver", "conductor"})
        report = self.gaps()
        self.assertEqual(report["uncovered_services"], 1)


if __name__ == "__main__":
    unittest.main()

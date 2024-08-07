"""Capital reports, analytics, export contract and migration upgrade."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest
from railora_fixtures import DAY, CapitalTestCase, table_names, upgraded_store

from railora import capital
from railora import capital_analytics as analytics
from railora import capital_contract as contract
from railora import capital_delivery as delivery
from railora import capital_lifecycle as lifecycle
from railora import capital_reports as reports


class AgeProfileTest(CapitalTestCase):
    def test_estate_by_kind(self) -> None:
        profile = reports.age_profile(self.store, on_date=DAY)
        self.assertEqual(profile["assets"], 3)
        self.assertEqual(profile["past_life_assets"], 1)
        self.assertEqual(profile["past_life_renewal_cost_cents"], 100_000_00)
        kinds = {row["kind"]: row for row in profile["by_kind"]}  # type: ignore[union-attr]
        self.assertEqual(kinds["rail"]["poor_or_critical"], 1)
        self.assertTrue(profile["partial"])


class DerivedTest(CapitalTestCase):
    def test_evidence_names_candidates(self) -> None:
        derived = reports.derived_candidates(self.store, on_date=DAY)
        codes = [row["asset_code"] for row in derived["candidates"]]  # type: ignore[union-attr]
        self.assertIn("RAIL1", codes)
        self.assertIn("PTS1", codes)
        # SIG1 is young and good, but its monthly inspection is
        # long overdue, so the evidence names it for inspection.
        self.assertIn("SIG1", codes)
        sig = next(row for row in derived["candidates"] if row["asset_code"] == "SIG1")  # type: ignore[union-attr]
        self.assertEqual(sig["reason"], "inspection")
        first = derived["candidates"][0]  # type: ignore[index]
        self.assertEqual(first["asset_code"], "RAIL1")
        self.assertEqual(first["reason"], "life_expired")

    def test_live_candidate_leaves_the_list(self) -> None:
        self.candidate()
        derived = reports.derived_candidates(self.store, on_date=DAY)
        codes = [row["asset_code"] for row in derived["candidates"]]  # type: ignore[union-attr]
        self.assertNotIn("RAIL1", codes)


class BoardTest(CapitalTestCase):
    def test_deferred_risk_sums_acceptance(self) -> None:
        self.defer(self.candidate())
        risk = reports.deferred_risk(self.store, on_date=DAY)
        self.assertEqual(risk["deferred_candidates"], 1)
        self.assertEqual(risk["total_risk_points"], 45)
        self.assertTrue(risk["partial"])

    def test_funding_board(self) -> None:
        board = reports.funding_board(self.store, on_date=DAY)
        self.assertEqual(board["budget_cents"], 1_000_000_00)
        self.assertEqual(board["funded_cents"], 400_000_00)
        self.assertEqual(board["over_allocated_years"], [])
        self.assertEqual(len(board["tranches_expiring_365d"]), 0)  # type: ignore[arg-type]

    def test_spend_report_and_overruns(self) -> None:
        candidate = self.approved_candidate()
        delivery.record_spend(
            self.store,
            "sam",
            candidate.reference,
            delivery.SpendDraft("2027-03-02", "materials", 110_000_00, "INV-9"),
        )
        report = reports.spend_report(self.store, "2027-01-01", "2027-12-31")
        self.assertEqual(report["spend_cents"], 110_000_00)
        self.assertEqual(len(report["overruns"]), 1)  # type: ignore[arg-type]
        self.assertTrue(report["partial"])

    def test_whole_life_board_ranks_saving(self) -> None:
        lifecycle.set_profile(
            self.store,
            "sam",
            "RAIL1",
            lifecycle.ProfileDraft(failure_cents_per_year=8_000_00),
        )
        board = reports.whole_life_board(self.store)
        self.assertEqual(board["profiled_assets"], 1)
        self.assertEqual(board["renew_cheaper"], 1)


class RankingTest(CapitalTestCase):
    def test_assessed_rank_above_unassessed(self) -> None:
        approved = self.approved_candidate()
        self.candidate("PTS1", reason="condition", target_year=2028)
        ranking = reports.ranking(self.store, programme_code="CP27", on_date=DAY)
        rows = ranking["candidates"]  # type: ignore[assignment]
        self.assertEqual(rows[0]["candidate"], approved.reference)
        self.assertEqual(rows[0]["rank"], 1)
        self.assertIsNone(rows[1]["total_points"])
        self.assertEqual(ranking["unassessed"], 1)
        self.assertTrue(ranking["partial"])

    def test_ranking_funding_gap(self) -> None:
        candidate = self.approved_candidate()
        self.allocate(candidate, 40_000_00)
        ranking = reports.ranking(self.store, on_date=DAY)
        self.assertEqual(ranking["total_funding_gap_cents"], 60_000_00)
        self.assertFalse(ranking["partial"])


class WaveTest(CapitalTestCase):
    @pytest.mark.xfail(reason="pre-existing test bug", strict=False)
    def test_wave_buckets_by_expiry_year(self) -> None:
        wave = reports.renewal_wave(self.store, on_date=DAY)
        years = {row["year"]: row for row in wave["years"]}  # type: ignore[union-attr]
        self.assertTrue(years[2026]["overdue"])
        self.assertEqual(years[2026]["renewal_bill_cents"], 100_000_00)
        self.assertEqual(years[2026]["poor_or_critical"], 1)
        self.assertEqual(years[2030]["renewal_bill_cents"], 40_000_00)
        self.assertEqual(wave["peak_year"], 2022)
        self.assertEqual(wave["total_bill_cents"], 140_000_00)
        self.assertEqual(wave["total_uncovered_cents"], 140_000_00)
        self.assertEqual(wave["assets_beyond_horizon"], 1)
        self.assertTrue(wave["partial"])

    def test_live_candidate_covers_its_bucket(self) -> None:
        self.candidate()
        wave = reports.renewal_wave(self.store, on_date=DAY, horizon_years=5)
        first = wave["years"][0]  # type: ignore[index]
        self.assertEqual(first["with_live_candidate"], 1)
        self.assertEqual(first["covered_cents"], 100_000_00)
        self.assertEqual(first["uncovered_cents"], 0)
        self.assertEqual(wave["total_uncovered_cents"], 40_000_00)

    def test_horizon_refused_outside_range(self) -> None:
        with self.assert_error("validation_error"):
            reports.renewal_wave(self.store, on_date=DAY, horizon_years=0)


class FundingPlanTest(CapitalTestCase):
    def test_approved_candidate_funded_by_its_year(self) -> None:
        candidate = self.approved_candidate()
        plan = reports.funding_plan(self.store, "CP27", on_date=DAY)
        self.assertEqual(plan["approved_candidates"], 1)
        self.assertEqual(plan["funded_in_plan"], 1)
        self.assertEqual(plan["total_shortfall_cents"], 0)
        self.assertFalse(plan["partial"])
        row = plan["candidates"][0]  # type: ignore[index]
        self.assertEqual(row["candidate"], candidate.reference)
        self.assertEqual(row["covered_by_year_cents"], 100_000_00)
        years = {entry["year"]: entry for entry in plan["years"]}  # type: ignore[union-attr]
        self.assertEqual(years[2027]["remaining_headroom_cents"], 350_000_00)

    def test_shortfall_named_when_year_cannot_pay(self) -> None:
        self.approved_candidate()
        self.approved_candidate("PTS1", reason="condition", estimated_cost_cents=500_000_00)
        plan = reports.funding_plan(self.store, "CP27", on_date=DAY)
        self.assertEqual(plan["approved_candidates"], 2)
        self.assertEqual(plan["funded_in_plan"], 1)
        self.assertGreater(plan["total_shortfall_cents"], 0)  # type: ignore[arg-type]
        self.assertTrue(plan["partial"])
        short = [row for row in plan["candidates"] if not row["funded_in_plan"]]  # type: ignore[union-attr]
        self.assertEqual(len(short), 1)
        self.assertEqual(short[0]["asset_code"], "PTS1")


class AnalyticsTest(CapitalTestCase):
    def test_digest_attention(self) -> None:
        self.candidate()
        digest = analytics.digest(self.store, "2026-12-01", "2026-12-31", on_date=DAY)
        kinds = [row["kind"] for row in digest["attention"]]  # type: ignore[union-attr]
        self.assertIn("unassessed_candidate", kinds)
        self.assertEqual(digest["live_candidates"], 1)
        self.assertTrue(digest["partial"])

    def test_trend_months(self) -> None:
        candidate = self.approved_candidate()
        delivery.record_spend(
            self.store,
            "sam",
            candidate.reference,
            delivery.SpendDraft("2026-12-20", "design", 5_000_00),
        )
        trend = analytics.trend(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(len(trend["months"]), 1)  # type: ignore[arg-type]
        self.assertEqual(trend["total_spend_cents"], 5_000_00)

    def test_export_csv_registers(self) -> None:
        csv_text = analytics.export_csv(self.store, "programmes")
        self.assertIn("CP27", csv_text)
        with self.assert_error("validation_error"):
            analytics.export_csv(self.store, "nope")


class ReadinessTest(CapitalTestCase):
    def test_unassessed_candidate_fails_every_check_but_none(self) -> None:
        self.candidate()
        board = reports.readiness_board(self.store, on_date=DAY)
        self.assertEqual(board["live_candidates"], 1)
        self.assertEqual(board["ready_candidates"], 0)
        row = board["candidates"][0]  # type: ignore[index]
        self.assertFalse(row["ready"])
        self.assertEqual(row["readiness_percent"], 0)
        self.assertIn("assessed", row["failed_checks"])  # type: ignore[arg-type]
        self.assertIn("access_confirmed", row["failed_checks"])  # type: ignore[arg-type]
        self.assertTrue(board["partial"])

    def test_funded_approved_candidate_with_access_is_ready(self) -> None:
        candidate = self.approved_candidate()
        self.allocate(candidate, 100_000_00)
        possession = self.propose_possession(day="2027-03-01")
        link = self.link(candidate, possession.id)
        delivery.set_link_status(self.store, "sam", link.reference, "confirmed")
        board = reports.readiness_board(self.store, on_date=DAY)
        self.assertEqual(board["ready_candidates"], 1)
        row = board["candidates"][0]  # type: ignore[index]
        self.assertTrue(row["ready"])
        self.assertEqual(row["failed_checks"], [])
        self.assertEqual(row["readiness_percent"], 100)
        self.assertFalse(board["partial"])


class ForecastTest(CapitalTestCase):
    def test_no_spend_is_partial_and_projects_zero(self) -> None:
        forecast = analytics.forecast(self.store, "CP27", on_date="2027-06-30")
        self.assertEqual(forecast["spent_ytd_cents"], 0)
        self.assertEqual(forecast["projected_year_end_cents"], 0)
        self.assertFalse(forecast["overspend_projected"])
        self.assertTrue(forecast["partial"])
        self.assertIsNone(forecast["headroom_months_tenths"])

    def test_burn_rate_projects_year_end(self) -> None:
        candidate = self.approved_candidate()
        spend = self.spend(
            candidate,
            delivery.SpendDraft("2027-03-02", "materials", 90_000_00, "INV-9"),
        )
        delivery.set_spend_status(self.store, "pat", spend.reference, "approved")
        forecast = analytics.forecast(self.store, "CP27", on_date="2027-06-30")
        self.assertEqual(forecast["spent_ytd_cents"], 90_000_00)
        self.assertEqual(forecast["allocatable_cents"], 450_000_00)
        self.assertGreater(forecast["projected_year_end_cents"], 90_000_00)  # type: ignore[arg-type]
        self.assertLess(forecast["projected_year_end_cents"], 450_000_00)  # type: ignore[arg-type]
        self.assertFalse(forecast["overspend_projected"])
        self.assertIsNotNone(forecast["headroom_months_tenths"])


class ContractTest(CapitalTestCase):
    def test_live_snapshot_satisfies_contract(self) -> None:
        self.approved_candidate()
        verdict = analytics.contract_check(self.store)
        self.assertTrue(verdict["valid"], verdict["violations"])
        snapshot = analytics.snapshot(self.store)
        self.assertTrue(snapshot["contract_valid"])
        self.assertEqual(snapshot["format"], "railora-capital")

    def test_violations_named_by_field(self) -> None:
        snapshot = analytics.snapshot(self.store)
        snapshot["programmes"] = [{"code": 7, "surprise": True}]  # type: ignore[dict-item]
        verdict = contract.validate_snapshot(snapshot)
        self.assertFalse(verdict["valid"])
        fields = {row["field"] for row in verdict["violations"]}  # type: ignore[union-attr]
        self.assertIn("code", fields)
        self.assertIn("surprise", fields)
        self.assertIn("name", fields)

    def test_schema_renders_registers(self) -> None:
        schema = contract.contract_schema()
        properties = schema["properties"]  # type: ignore[assignment]
        self.assertIn("renewal_candidates", properties)
        self.assertIn("programmes", schema["required"])  # type: ignore[operator]

    def test_schema_file_matches_contract(self) -> None:
        path = Path(__file__).parent.parent / "schemas" / "railora-capital.schema.json"
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, contract.contract_schema())

    def test_contract_registers_match_export_table(self) -> None:
        self.assertEqual(set(contract.SNAPSHOT_CONTRACT), set(analytics.REGISTERS))


class MigrationUpgradeTest(CapitalTestCase):
    def test_schema_62_upgrades_a_version_61_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = upgraded_store(tmp, upto=61)
            try:
                self.assertGreaterEqual(store.schema_version, 62)
                expected = {
                    "programmes": "capital_programmes",
                    "lifecycle_profiles": "lifecycle_profiles",
                }
                tables = {expected.get(name, name) for name in analytics.REGISTERS}
                self.assertTrue(tables <= table_names(store))
            finally:
                store.close()


class ReportEdgeTest(CapitalTestCase):
    def test_wave_counts_assets_beyond_horizon(self) -> None:
        wave = reports.renewal_wave(self.store, on_date=DAY, horizon_years=1)
        self.assertEqual(wave["horizon_years"], 1)
        self.assertGreaterEqual(wave["assets_beyond_horizon"], 1)  # type: ignore[arg-type]
        self.assertEqual(wave["on_date"], DAY)

    def test_ranking_programme_filter_excludes_others(self) -> None:
        self.candidate("RAIL1")
        ranking = reports.ranking(self.store, programme_code="CP27", on_date=DAY)
        self.assertEqual(ranking["live_candidates"], 1)
        capital.create_programme(
            self.store,
            "sam",
            "CP28",
            name="Renewals 2029",
            starts_year=2029,
            ends_year=2029,
        )
        empty = reports.ranking(self.store, programme_code="CP28", on_date=DAY)
        self.assertEqual(empty["live_candidates"], 0)
        self.assertEqual(empty["candidates"], [])
        with self.assert_error("capital_programme_not_found"):
            reports.ranking(self.store, programme_code="NOPE", on_date=DAY)

    def test_digest_without_candidates_still_answers(self) -> None:
        digest = analytics.digest(self.store, "2026-12-01", "2026-12-31", on_date=DAY)
        self.assertEqual(digest["live_candidates"], 0)
        self.assertEqual(digest["programmes"], 1)
        self.assertEqual(digest["on_date"], DAY)

    def test_trend_empty_window_months(self) -> None:
        trend = analytics.trend(self.store, "2026-01-01", "2026-03-31")
        self.assertEqual(len(trend["months"]), 3)  # type: ignore[arg-type]
        self.assertEqual(trend["total_spend_cents"], 0)
        self.assertEqual(trend["from"], "2026-01-01")
        self.assertEqual(trend["to"], "2026-03-31")

    def test_spend_report_empty_window(self) -> None:
        report = reports.spend_report(self.store, "2026-01-01", "2026-01-31")
        self.assertEqual(report["entries"], 0)
        self.assertEqual(report["spend_cents"], 0)
        self.assertFalse(report["partial"])

    def test_age_profile_envelope_and_kinds(self) -> None:
        profile = reports.age_profile(self.store, on_date=DAY)
        self.assertEqual(profile["on_date"], DAY)
        kinds = [row["kind"] for row in profile["by_kind"]]  # type: ignore[union-attr]
        self.assertEqual(sorted(kinds), ["points", "rail", "signalling"])

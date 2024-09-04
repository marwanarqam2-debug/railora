"""Capital reports, analytics, export contract and migration upgrade."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path

from railora import capital_analytics as analytics
from railora import capital_contract as contract
from railora import capital_delivery as delivery
from railora import capital_lifecycle as lifecycle
from railora import capital_reports as reports
from railora.migrations import MIGRATIONS
from railora.store import Store
from railora_fixtures import DAY, CapitalTestCase, table_names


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
        self.assertNotIn("SIG1", codes)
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
        from railora import capital_candidates as candidates

        candidate = self.candidate()
        candidates.defer_candidate(
            self.store,
            "pat",
            candidate.reference,
            to_year=2028,
            on_date=DAY,
            reason="grant reprofiled",
            risk_points=45,
        )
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
            path = Path(tmp) / "old.db"
            conn = sqlite3.connect(path)
            for version, statements in MIGRATIONS:
                if version > 61:
                    break
                for statement in statements:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {version}")
            conn.commit()
            conn.close()
            store = Store(path)
            try:
                self.assertGreaterEqual(store.schema_version, 62)
                self.assertTrue(
                    {
                        "capital_programmes",
                        "programme_years",
                        "funding_tranches",
                        "renewal_candidates",
                        "candidate_assessments",
                        "capital_allocations",
                        "renewal_possession_links",
                        "renewal_deferrals",
                        "lifecycle_profiles",
                        "capital_spend",
                    }
                    <= table_names(store)
                )
            finally:
                store.close()

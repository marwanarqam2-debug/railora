"""Revenue CLI, analytics, export contract and migration upgrade."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from railora import (
    observability,
    revenue_analytics,
    revenue_contract,
    revenue_reference,
)
from railora_fixtures import DAY, RevenueTestCase, table_names, upgraded_store


class RevenueCliTest(RevenueTestCase):
    def test_policy_and_catalogue_round_trip(self) -> None:
        created = self.cli_ok(
            "revenue", "policy-create", "NEW1", "--name", "New policy"
        )
        self.assert_fields(created, code="NEW1", status="draft")
        self.cli_ok(
            "revenue",
            "tier-add",
            "NEW1",
            "--min-hours",
            "24",
            "--refund-bp",
            "5000",
            "--exchange-fee",
            "2.50",
        )
        code, payload = self.run_cli("revenue", "policy-activate", "NEW1", actor="pat")
        self.assertEqual(code, 0, payload)
        quote = self.cli_ok(
            "revenue", "refund-quote", "NEW1", "--amount", "10.00", "--hours", "30"
        )
        self.assertEqual(quote["refund_cents"], 500)
        tiers = self.cli_ok("revenue", "tiers", "--policy", "NEW1")
        self.assertEqual(len(tiers), 1)  # type: ignore[arg-type]

    def test_quote_and_ladder(self) -> None:
        quote = self.cli_ok(
            "revenue",
            "quote",
            "ADV21",
            "ALP",
            "CRD",
            "--travel",
            "2027-01-24",
            "--purchase",
            "2027-01-01",
            "--load-bp",
            "8000",
        )
        self.assertEqual(quote["price_cents"], 880)
        ladder = self.cli_ok(
            "revenue", "ladder", "ADV21", "ALP", "CRD", "--travel", "2027-01-24"
        )
        self.assertTrue(ladder["monotonic"])

    def test_rule_quota_and_charge_flow(self) -> None:
        rule = self.cli_ok(
            "revenue",
            "rule-create",
            "ADV21",
            "--name",
            "Filling",
            "--kind",
            "demand",
            "--threshold-bp",
            "5000",
            "--adjustment-bp",
            "1000",
            "--priority",
            "10",
        )
        code, payload = self.run_cli(
            "revenue", "rule-activate", str(rule["reference"]), actor="pat"
        )
        self.assertEqual(code, 0, payload)
        quota = self.cli_ok(
            "revenue", "quota-create", "ADV21", "IC1", DAY, "--seats", "1"
        )
        self.assertEqual(quota["remaining"], 1)
        ticket = self.sell()
        check = self.cli_partial("revenue", "quota-check", "ADV21", "IC1", DAY)
        self.assertFalse(check["allowed"])
        charge = self.cli_ok(
            "revenue",
            "charge-raise",
            "ACME",
            "--ticket",
            ticket.reference,
            "--on",
            DAY,
        )
        self.assertEqual(charge["amount_cents"], 990)
        statement = self.cli_ok("revenue", "statement", "ACME", "--on", DAY)
        self.assertEqual(statement["exposure_cents"], 990)

    def test_allocation_forecast_survey_flow(self) -> None:
        self.add_operators()
        self.sell()
        run = self.cli_ok(
            "revenue", "run-build", "--from", "2026-12-01", "--to", "2026-12-31"
        )
        self.assertEqual(run["total_cents"], 1100)
        code, payload = self.run_cli(
            "revenue", "run-approve", str(run["reference"]), actor="pat"
        )
        self.assertEqual(code, 0, payload)
        detail = self.cli_ok("revenue", "run", str(run["reference"]))
        self.assertEqual(len(detail["lines"]), 2)  # type: ignore[arg-type]
        forecast = self.cli_ok(
            "revenue",
            "forecast-create",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--basis",
            "trend",
            "--tickets",
            "1",
            "--amount",
            "10.00",
        )
        self.cli_ok("revenue", "forecast-publish", str(forecast["reference"]))
        view = self.cli_ok("revenue", "forecast", str(forecast["reference"]))
        self.assertEqual(view["actual_cents"], 1100)
        survey = self.cli_ok(
            "revenue",
            "survey-record",
            "--on",
            DAY,
            "--checked",
            "100",
            "--invalid",
            "5",
            "--average-fare",
            "8.00",
            "--station",
            "ALP",
        )
        self.cli_ok("revenue", "survey-accept", str(survey["reference"]))
        board = self.cli_partial(
            "revenue", "evasion", "--from", "2026-12-01", "--to", "2026-12-31"
        )
        self.assertEqual(board["invalid_rate_bp"], 500)

    def test_boards_and_reference_leaves(self) -> None:
        board = self.cli_ok("revenue", "catalogue-board", "--on", DAY)
        self.assertEqual(board["entries"], 1)
        handbook = self.cli_ok(
            "revenue", "handbook", "--topic", "capping_advance_seats"
        )
        self.assertIn("quota", str(handbook["guidance"]).lower())
        glossary = self.cli_ok("revenue", "glossary", "--search", "leakage")
        self.assertGreaterEqual(int(str(glossary["match_count"])), 1)
        standards = self.cli_ok("revenue", "standards", "--standard", "price_floor")
        self.assertEqual(standards["value"], 500)

    def test_digest_trend_export_snapshot(self) -> None:
        self.sell()
        digest = self.run_cli(
            "revenue",
            "digest",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--on",
            DAY,
        )[1]
        self.assertEqual(digest["total_revenue_cents"], 1100)
        trend = self.cli_ok(
            "revenue", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
        )
        self.assertEqual(trend["total_retained_cents"], 1100)
        code, text, _err = self.run_cli_text("revenue", "export", "fare_catalogue")
        self.assertEqual(code, 0)
        self.assertIn("ADV21", text)
        snapshot = self.cli_ok("revenue", "snapshot")
        self.assertTrue(snapshot["contract_valid"])
        check = self.cli_ok("revenue", "contract-check")
        self.assertTrue(check["valid"])
        schema = self.cli_ok("revenue", "contract")
        self.assertEqual(schema["title"], "Railora revenue snapshot")


class RevenueContractTest(RevenueTestCase):
    def test_snapshot_registers_match_contract(self) -> None:
        self.assertEqual(
            set(revenue_analytics.REGISTERS), set(revenue_contract.SNAPSHOT_CONTRACT)
        )
        snapshot = revenue_analytics.snapshot(self.store)
        self.assertTrue(snapshot["contract_valid"], snapshot["contract_violations"])

    def test_contract_names_violations(self) -> None:
        snapshot = revenue_analytics.snapshot(self.store)
        rows = snapshot["fare_catalogue"]
        assert isinstance(rows, list)
        rows[0]["surprise"] = 1
        rows[0]["discount_bp"] = "lots"
        verdict = revenue_contract.validate_snapshot(snapshot)
        self.assertFalse(verdict["valid"])
        problems = {str(v["problem"]) for v in verdict["violations"]}  # type: ignore[union-attr]
        self.assertIn("unknown field", problems)

    def test_schema_file_matches_contract(self) -> None:
        path = Path(__file__).parent.parent / "schemas" / "railora-revenue.schema.json"
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, revenue_contract.contract_schema())

    def test_reference_tables_served(self) -> None:
        self.assertIn("stating_a_refund_policy", revenue_reference.handbook_topics())
        self.assertIn("retained_revenue", revenue_reference.glossary_terms())
        self.assertIn("share_total", revenue_reference.standard_names())
        entry = revenue_reference.glossary_entry("load_factor")
        self.assertIn("capacity", str(entry["definition"]))

    def test_health_and_metrics_carry_revenue(self) -> None:
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertIn("corporate_charges_pending", warnings)
        self.assertIn("catalogue_entries_expiring_30d", warnings)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_fare_catalogue_by_status", metrics)
        self.assertIn("railora_corporate_accounts_by_status", metrics)

    def test_schema_63_upgrades_a_version_62_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = upgraded_store(tmp, upto=62)
            try:
                self.assertGreaterEqual(store.schema_version, 64)
                self.assertTrue(set(revenue_analytics.REGISTERS) <= table_names(store))
            finally:
                store.close()

"""Performance CLI: the whole group, upgrade, health signals."""

from __future__ import annotations

import tempfile
import unittest

from railora import observability
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store


class PerformanceCliTests(ServiceTestCase):
    def _seed_late_train(self) -> str:
        record = self.record_actual(3, "arrival", "09:42", reason="signal")
        return record.reference

    def _attribute_cli(self, reference: str) -> dict[str, object]:
        return self.cli_ok(
            "performance",
            "attribute",
            reference,
            "--cause",
            "signal",
            "--responsibility",
            "infrastructure",
            "--minutes",
            "12",
        )

    def _regime_cli(self, *extra: str) -> dict[str, object]:
        return self.cli_ok(
            "performance",
            "regime-create",
            "--name",
            "December",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--right-time",
            "50.0",
            "--ppm",
            "90.0",
            "--max-cancellations",
            "5.0",
            "--max-mean-delay",
            "3.0",
            *extra,
        )

    def _digest_cli(self) -> dict[str, object]:
        return self.cli_ok(
            "performance",
            "digest",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--scope-kind",
            "route",
            "--scope-code",
            "ALP-CRD",
        )

    def _pack_cli(self) -> dict[str, object]:
        return self.cli_ok(
            "performance",
            "pack-create",
            "--title",
            "December return",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )

    def test_measure_and_attribution_flow(self) -> None:
        reference = self._seed_late_train()
        measure = self.cli_ok(
            "performance",
            "measure",
            "--from",
            DAY,
            "--to",
            DAY,
            "--scope-kind",
            "route",
            "--scope-code",
            "ALP-CRD",
        )
        self.assert_fields(measure, services=1, cancelled=0, coverage_percent=100.0)
        proposed = self._attribute_cli(reference)
        self.assertEqual(proposed["status"], "proposed")
        code, _payload = self.run_cli(
            "performance", "attribution-agree", str(proposed["reference"])
        )
        self.assertEqual(code, 1)
        code, agreed = self.run_cli(
            "performance", "attribution-agree", str(proposed["reference"]), actor="pat"
        )
        self.assertEqual(code, 0, agreed)
        self.assertEqual(agreed["status"], "agreed")
        coverage = self.cli_ok(
            "performance", "attribution-coverage", "--from", DAY, "--to", DAY
        )
        self.assert_fields(coverage, attributed_minutes=12, unattributed_minutes=0)
        unattributed = self.cli_ok(
            "performance", "unattributed", "--from", DAY, "--to", DAY
        )
        self.assertEqual(unattributed, [])

    def test_regime_plan_pack_flow(self) -> None:
        self.record_actual(3, "arrival", "09:29")
        regime = self._regime_cli(
            "--scope-kind",
            "route",
            "--scope-code",
            "ALP-CRD",
            "--bonus-per-point",
            "100.00",
            "--penalty-per-point",
            "150.00",
        )
        self.assertEqual(regime["target_ppm_percent"], 90.0)
        self.cli_ok("performance", "regime-activate", str(regime["reference"]))
        evaluation = self.cli_ok(
            "performance", "regime-evaluate", str(regime["reference"])
        )
        self.assertEqual(evaluation["overall"], "met")
        board = self.cli_ok("performance", "regime-board", "--on", DAY)
        self.assertEqual(board["active"], 1)

        plan = self.cli_ok(
            "performance",
            "plan-create",
            "--title",
            "Hold the gain",
            "--scope-kind",
            "route",
            "--scope-code",
            "ALP-CRD",
            "--owner",
            "pat",
            "--from",
            DAY,
            "--to",
            "2026-12-31",
            "--measure",
            "ppm",
            "--target",
            "90.0",
            "--regime",
            str(regime["reference"]),
        )
        self.cli_ok("performance", "plan-activate", str(plan["reference"]))
        action = self.cli_ok(
            "performance",
            "action-add",
            str(plan["reference"]),
            "--title",
            "Keep platform staff",
            "--owner",
            "pat",
            "--due",
            "2026-12-28",
        )
        self.cli_ok("performance", "action-start", str(action["reference"]))
        self.cli_ok(
            "performance",
            "action-done",
            str(action["reference"]),
            "--evidence",
            "roster held",
        )
        progress = self.cli_ok("performance", "plan-show", str(plan["reference"]))
        self.assertTrue(progress["target_reached"])
        completed = self.cli_ok("performance", "plan-complete", str(plan["reference"]))
        self.assertEqual(completed["status"], "completed")

        pack = self._pack_cli()
        self.cli_ok("performance", "pack-ready", str(pack["reference"]))
        submitted = self.cli_ok("performance", "pack-submit", str(pack["reference"]))
        self.assertEqual(submitted["status"], "submitted")
        drift = self.cli_ok("performance", "pack-drift", str(pack["reference"]))
        self.assertFalse(drift["drifted"])

    def test_compensation_trend_and_reference_leaves(self) -> None:
        self.record_actual(3, "arrival", "09:27")
        compensation = self.cli_ok(
            "performance", "compensation", "--from", DAY, "--to", DAY
        )
        self.assert_fields(compensation, claims_checked=0, eligible_tickets=0)
        trend = self.cli_ok(
            "performance",
            "trend",
            "--from",
            DAY,
            "--to",
            "2026-12-27",
            "--measure",
            "ppm",
        )
        self.assertEqual(trend["measured_days"], 1)
        code, _payload = self.run_cli(
            "performance", "forecast", "--from", DAY, "--to", "2026-12-31"
        )
        self.assertEqual(code, 1)
        handbook = self.cli_ok("performance", "handbook", "--topic", "holding_a_regime")
        self.assertEqual(handbook["topic"], "holding_a_regime")
        glossary = self.cli_ok("performance", "glossary", "--term", "ppm")
        self.assertEqual(glossary["term"], "PPM")
        standards = self.cli_ok(
            "performance", "standards", "--standard", "ppm_threshold"
        )
        self.assertEqual(standards["value"], 5)
        searched = self.cli_ok("performance", "handbook", "--search", "delay")
        self.assertGreaterEqual(searched["match_count"], 1)

    def test_percent_parsing_refuses_extra_decimals(self) -> None:
        code, _payload = self.run_cli(
            "performance",
            "regime-create",
            "--name",
            "Sloppy",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--ppm",
            "90.0",
            "--right-time",
            "50.05",
            "--max-cancellations",
            "5.0",
            "--max-mean-delay",
            "3.0",
        )
        self.assertEqual(code, 2)

    def test_lists_and_overdue(self) -> None:
        self._seed_late_train()
        for leaf in ("regimes", "plans", "packs", "attributions"):
            code, payload = self.run_cli("performance", leaf)
            self.assertEqual(code, 0, leaf)
            self.assertEqual(payload, [])
        overdue = self.cli_ok("performance", "overdue", "--on", DAY)
        self.assertEqual(overdue["overdue_plan_count"], 0)

    def test_schema_v59_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            upgraded = upgraded_store(tmp, upto=58)
            try:
                self.assertEqual(upgraded.schema_version, 64)
                names = table_names(upgraded)
                for table in (
                    "performance_regimes",
                    "delay_attributions",
                    "improvement_plans",
                    "improvement_actions",
                    "regulatory_packs",
                ):
                    self.assertIn(table, names)
            finally:
                upgraded.close()

    def test_health_and_metrics_carry_performance_signals(self) -> None:
        reference = self._seed_late_train()
        self._attribute_cli(reference)
        self._regime_cli()
        self._pack_cli()
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertEqual(warnings["unattributed_late_records_on_day"], 0)
        self.assertEqual(warnings["proposed_attributions"], 1)
        self.assertIn("disputed_attributions", warnings)
        self.assertIn("returned_regulatory_packs", warnings)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_regimes_by_status", metrics)
        self.assertIn("railora_attributions_by_responsibility", metrics)
        self.assertIn("railora_regulatory_packs_by_status", metrics)

    def test_digest_page_and_attention_list(self) -> None:
        reference = self._seed_late_train()
        self._regime_cli(
            "--scope-kind",
            "route",
            "--scope-code",
            "ALP-CRD",
        )
        regime = self.cli_ok("performance", "regimes")
        assert isinstance(regime, list)
        self.cli_ok("performance", "regime-activate", str(regime[0]["reference"]))
        digest = self._digest_cli()
        headline = digest["headline"]
        assert isinstance(headline, dict)
        self.assertEqual(headline["ppm_percent"], 0.0)
        attention = digest["attention"]
        assert isinstance(attention, list)
        kinds = [entry["kind"] for entry in attention]
        self.assertEqual(kinds[0], "regime_breached")
        self.assertIn("delay_unattributed", kinds)
        self._attribute_cli(reference)
        settled = self._digest_cli()
        settled_attention = settled["attention"]
        assert isinstance(settled_attention, list)
        self.assertNotIn(
            "delay_unattributed", [entry["kind"] for entry in settled_attention]
        )


if __name__ == "__main__":
    unittest.main()

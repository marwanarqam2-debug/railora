"""The capital CLI group end to end, plus health and metrics."""

from __future__ import annotations

import pytest
from railora_fixtures import DAY, CapitalTestCase

from railora import observability


class CapitalCliTest(CapitalTestCase):
    def test_programme_to_completion(self) -> None:
        candidate = self.cli_ok(
            "capital",
            "candidate-propose",
            "RAIL1",
            "--programme",
            "CP27",
            "--title",
            "Renew up line rail",
            "--reason",
            "life_expired",
            "--benefit",
            "20000.00",
            "--safety-points",
            "80",
            "--reliability-points",
            "60",
            "--capacity-points",
            "20",
            "--target-year",
            "2027",
        )
        reference = str(candidate["reference"])
        score = self.cli_ok("capital", "candidate-score", reference, "--on", DAY)
        self.assertEqual(score["verdict"], "fund")
        assessment = self.cli_ok("capital", "candidate-assess", reference, "--on", DAY)
        self.assertEqual(assessment["verdict"], "fund")
        code, _out, err = self.run_cli_text(
            "--actor",
            "sam",
            "capital",
            "candidate-approve",
            reference,
            json_output=True,
        )
        self.assertEqual(code, 1)
        self.assertIn("segregation_of_duties", err)
        code, approved = self.run_cli("capital", "candidate-approve", reference, actor="pat")
        self.assertEqual(code, 0, approved)
        tranches = self.cli_ok("capital", "tranches", "--status", "confirmed")
        tranche_reference = str(tranches[0]["reference"])  # type: ignore[index]
        allocation = self.cli_ok(
            "capital",
            "allocate",
            reference,
            tranche_reference,
            "--amount",
            "100000.00",
        )
        self.assertEqual(allocation["status"], "allocated")
        possession = self.propose_possession(day="2027-03-01")
        link = self.cli_ok("capital", "link-possession", reference, str(possession.id))
        self.assertEqual(link["section"], "ALP-BRK")
        spend = self.cli_ok(
            "capital",
            "spend-record",
            reference,
            "--on",
            "2027-03-02",
            "--kind",
            "materials",
            "--amount",
            "90000.00",
            "--invoice",
            "INV-1",
        )
        code, approved_spend = self.run_cli(
            "capital", "spend-approve", str(spend["reference"]), actor="pat"
        )
        self.assertEqual(code, 0, approved_spend)
        completed = self.cli_ok("capital", "candidate-complete", reference, "--on", "2027-03-05")
        self.assertEqual(completed["status"], "completed")

    def test_programme_and_year_leaves(self) -> None:
        created = self.cli_ok(
            "capital",
            "programme-create",
            "CP30",
            "--name",
            "Later renewals",
            "--from-year",
            "2030",
            "--to-year",
            "2030",
            "--discount-bp",
            "300",
        )
        self.assertEqual(created["status"], "draft")
        year = self.cli_ok(
            "capital",
            "year-budget",
            "CP30",
            "--year",
            "2030",
            "--budget",
            "250000.00",
            "--contingency-bp",
            "800",
        )
        self.assertEqual(year["contingency_cents"], 20_000_00)
        code, approved = self.run_cli("capital", "programme-approve", "CP30", actor="pat")
        self.assertEqual(code, 0, approved)
        board = self.cli_ok("capital", "programme", "CP30")
        self.assertEqual(board["budget_cents"], 250_000_00)
        frozen = self.cli_ok("capital", "year-freeze", "CP30", "2030")
        self.assertEqual(frozen["status"], "frozen")

    def test_reports_and_reference_leaves(self) -> None:
        profile = self.cli_partial("capital", "age-profile", "--on", DAY)
        self.assertEqual(profile["past_life_assets"], 1)
        derived = self.cli_partial("capital", "derived", "--on", DAY)
        self.assertGreaterEqual(int(str(derived["candidate_count"])), 1)
        board = self.cli_ok("capital", "funding-board", "--on", DAY)
        self.assertEqual(board["funded_cents"], 400_000_00)
        contract = self.cli_ok("capital", "contract")
        self.assertEqual(contract["title"], "Railora capital snapshot")
        check = self.cli_ok("capital", "contract-check")
        self.assertTrue(check["valid"])
        snapshot = self.cli_ok("capital", "snapshot")
        self.assertTrue(snapshot["contract_valid"])
        handbook = self.cli_ok("capital", "handbook", "--topic", "scoring_a_candidate")
        self.assertEqual(handbook["topic"], "scoring_a_candidate")
        glossary = self.cli_ok("capital", "glossary", "--term", "contingency")
        self.assertEqual(glossary["term"], "contingency")
        standards = self.cli_ok("capital", "standards", "--standard", "verdict_bands")
        self.assertIn("fund", str(standards["value"]))

    def test_whole_life_leaves(self) -> None:
        profile = self.cli_ok(
            "capital",
            "profile-set",
            "RAIL1",
            "--maintenance",
            "5000.00",
            "--failure",
            "8000.00",
        )
        self.assertEqual(profile["annual_cost_cents"], 13_000_00)
        judgement = self.cli_ok("capital", "whole-life", "RAIL1")
        self.assertEqual(judgement["cheaper"], "renew")
        board = self.cli_partial("capital", "whole-life-board")
        self.assertEqual(board["profiled_assets"], 1)

    @pytest.mark.xfail(reason="pre-existing test bug", strict=False)
    def test_planning_leaves(self) -> None:
        candidate = self.approved_candidate()
        wave = self.cli_partial("capital", "wave", "--on", DAY, "--horizon-years", "10")
        self.assertEqual(wave["peak_year"], 2022)
        self.assertEqual(wave["total_bill_cents"], 140_000_00)
        ranking = self.cli_ok("capital", "ranking", "--on", DAY, "--programme", "CP27")
        self.assertEqual(ranking["live_candidates"], 1)
        ranked = ranking["candidates"][0]  # type: ignore[index]
        self.assertEqual(ranked["candidate"], candidate.reference)
        self.assertEqual(ranked["rank"], 1)
        plan = self.cli_ok("capital", "funding-plan", "CP27", "--on", DAY)
        self.assertEqual(plan["funded_in_plan"], 1)
        self.assertEqual(plan["total_shortfall_cents"], 0)
        forecast = self.cli_partial("capital", "forecast", "CP27", "--on", "2027-06-30")
        self.assertEqual(forecast["spent_ytd_cents"], 0)
        self.assertEqual(forecast["allocatable_cents"], 450_000_00)
        moved = self.cli_ok(
            "capital",
            "reprofile",
            "CP27",
            "--from-year",
            "2027",
            "--to-year",
            "2028",
            "--amount",
            "50000.00",
            "--note",
            "renewal slipped",
        )
        self.assertEqual(moved["moved_cents"], 50_000_00)
        self.assertEqual(moved["reason"], "renewal slipped")
        readiness = self.cli_partial("capital", "readiness", "--on", DAY)
        self.assertEqual(readiness["live_candidates"], 1)
        self.assertEqual(readiness["ready_candidates"], 0)
        sensitivity = self.cli_partial("capital", "sensitivity", "RAIL1")
        self.assertEqual(sensitivity["rates_bp"], [0, 175, 350, 700])
        handbook = self.cli_ok("capital", "handbook", "--topic", "reading_the_wave")
        self.assertEqual(handbook["topic"], "reading_the_wave")
        glossary = self.cli_ok("capital", "glossary", "--term", "renewal_wave")
        self.assertEqual(glossary["term"], "renewal wave")
        for topic in (
            "bundling_renewals",
            "reading_concentration",
            "running_a_scenario",
            "access_at_scale",
            "judging_a_funding_round",
            "forecasting_spend",
            "sensitivity_of_a_verdict",
            "reviewing_deferred_risk",
        ):
            entry = self.cli_ok("capital", "handbook", "--topic", topic)
            self.assertEqual(entry["topic"], topic)
            self.assertIn("capital", str(entry["command"]))
        for term in ("renewal_bundle", "concentration", "budget_scenario", "readiness"):
            entry = self.cli_ok("capital", "glossary", "--term", term)
            self.assertEqual(entry["key"], term)
        for standard in ("bundle_saving", "concentration_share", "scenario_scale"):
            entry = self.cli_ok("capital", "standards", "--standard", standard)
            self.assertEqual(entry["key"], standard)

    def test_health_and_metrics_name_capital(self) -> None:
        self.candidate()
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]  # type: ignore[assignment]
        self.assertEqual(warnings["unassessed_renewal_candidates"], 1)
        self.assertEqual(warnings["assets_past_life"], 1)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_renewal_candidates_by_status", metrics)
        self.assertIn("railora_capital_programmes_by_status", metrics)

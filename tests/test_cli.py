"""CLI behaviour through the real entry point: text, JSON, exit codes."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from railora.cli import main


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "network.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", self.db, *argv], out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def seed(self) -> None:
        for argv in (
            (
                "--actor",
                "sam",
                "station",
                "add",
                "ALP",
                "Alpine Central",
                "--platforms",
                "4",
            ),
            (
                "--actor",
                "sam",
                "station",
                "add",
                "BRK",
                "Brookfield",
                "--platforms",
                "2",
            ),
            (
                "--actor",
                "sam",
                "section",
                "add",
                "ALP",
                "BRK",
                "--length-m",
                "18400",
                "--max-speed-kmh",
                "120",
            ),
        ):
            code, _, err = self.run_cli(*argv)
            self.assertEqual(code, 0, err)

    def test_init_reports_schema_version(self) -> None:
        code, out, _ = self.run_cli("--json", "init")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "ready")
        self.assertGreaterEqual(payload["schema_version"], 1)

    def test_station_and_section_flow_text_and_json(self) -> None:
        self.seed()
        code, out, _ = self.run_cli("station", "list")
        self.assertEqual(code, 0)
        self.assertIn("code=ALP", out)
        code, out, _ = self.run_cli("--json", "route", "ALP", "BRK")
        self.assertEqual(code, 0)
        route = json.loads(out)
        self.assertEqual(route["stations"], ["ALP", "BRK"])
        self.assertEqual(route["distance_m"], 18400)

    def test_missing_actor_is_exit_2_with_stable_code(self) -> None:
        code, _, err = self.run_cli(
            "--json", "station", "add", "ALP", "Alpine", "--platforms", "4"
        )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err)["error"], "actor_required")

    def test_not_found_is_exit_1(self) -> None:
        code, _, err = self.run_cli("station", "show", "ZZZ")
        self.assertEqual(code, 1)
        self.assertIn("station_not_found", err)

    def test_duplicate_is_exit_1_and_bad_value_exit_2(self) -> None:
        self.seed()
        code, _, _ = self.run_cli(
            "--actor", "sam", "station", "add", "ALP", "Again", "--platforms", "1"
        )
        self.assertEqual(code, 1)
        code, _, _ = self.run_cli(
            "--actor", "sam", "station", "add", "EAST", "East", "--platforms", "0"
        )
        self.assertEqual(code, 2)

    def test_audit_list_shows_actor(self) -> None:
        self.seed()
        code, out, _ = self.run_cli("--json", "audit", "list", "--entity", "station")
        self.assertEqual(code, 0)
        entries = json.loads(out)
        self.assertEqual({entry["actor"] for entry in entries}, {"sam"})


if __name__ == "__main__":
    unittest.main()

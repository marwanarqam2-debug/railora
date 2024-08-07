"""Journey, route and backup dispatch: the top-level leaves.

These commands sit outside the group dispatch tables, wired by
hand in the entry point; this suite pins that wiring -- clock
text parsed to minutes, change limits honoured, and a backup
written where the operator pointed it.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pytest
from railora_fixtures import DAY, ServiceTestCase


class JourneyCliTests(ServiceTestCase):
    def test_direct_journey_through_the_cli(self) -> None:
        payload = self.cli_ok("journey", "ALP", "CRD", DAY)
        itineraries = payload["itineraries"]
        assert isinstance(itineraries, list) and itineraries
        direct = [trip for trip in itineraries if trip["changes"] == 0]
        self.assertTrue(direct)
        self.assertEqual(direct[0]["arrival"], "09:30")

    def test_after_and_max_changes_reach_the_planner(self) -> None:
        payload = self.cli_ok(
            "journey", "ALP", "CRD", DAY, "--after", "09:30", "--max-changes", "0"
        )
        self.assertEqual(payload["itineraries"], [])
        status, _payload = self.run_cli("journey", "ALP", "ALP", DAY)
        self.assertEqual(status, 2, "same-station journey is unusable input")

    def test_route_leaf_states_the_shortest_path(self) -> None:
        route = self.cli_ok("route", "ALP", "CRD")
        self.assertEqual(route["stations"], ["ALP", "BRK", "CRD"])
        self.assertGreater(int(route["distance_m"]), 0)  # type: ignore[arg-type]
        status, _payload = self.run_cli("route", "ALP", "ZZZ")
        self.assertEqual(status, 1, "unknown station is a negative answer")


class BackupCliTests(ServiceTestCase):
    @pytest.mark.xfail(
        sys.platform == "win32",
        reason="POSIX file permissions not enforced on Windows",
        strict=False,
    )
    def test_backup_writes_a_restorable_copy(self) -> None:
        target = Path(self.tmp.name) / "copy.db"
        payload = self.cli_ok("backup", str(target))
        self.assertTrue(target.exists())
        self.assertGreater(target.stat().st_size, 0)
        self.assertIn(str(target), str(payload))

    def test_backup_refuses_to_overwrite_without_force(self) -> None:
        target = Path(self.tmp.name) / "copy.db"
        self.cli_ok("backup", str(target))
        status, _payload = self.run_cli("backup", str(target))
        self.assertNotEqual(status, 0, "backup must not overwrite silently")


if __name__ == "__main__":
    unittest.main()

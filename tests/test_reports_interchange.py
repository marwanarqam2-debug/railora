"""Reports, import/export round trips, partial imports, backup/restore."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from railora import interchange, network, reports, stock, tickets
from railora.errors import StorageError, ValidationError
from railora.store import Store
from railora_fixtures import DAY, RailoraTestCase, build_network, build_service


class ReportInterchangeTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)
        stock.add_unit(self.store, "sam", "DMU1", kind="dmu", power="diesel",
                       home_station="ALP", seats=10)
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        tickets.add_fare(self.store, "sam", "STD", "Standard",
                         base_cents=500, per_zone_cents=300)
        tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD")
        tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "BRK")

    def test_daily_summary_aggregates(self) -> None:
        summary = reports.daily_summary(self.store, DAY)
        self.assertEqual(summary["services_by_status"], {"published": 1})
        self.assertEqual(summary["tickets"], 2)
        # ALP->CRD 1100 + ALP->BRK 800 = 1900 cents.
        self.assertEqual(summary["ticket_revenue_cents"], 1900)

    def test_departure_board_and_load(self) -> None:
        board = reports.departure_board(self.store, "ALP", DAY)
        self.assertEqual(board[0]["service"], "IC1")
        self.assertEqual(board[0]["destination"], "CRD")
        load = reports.service_load(self.store, "IC1", DAY)
        self.assertEqual(load["sold"], 2)
        self.assertEqual(load["remaining"], 8)
        self.assertEqual(load["load_percent"], 20.0)

    def test_revenue_by_fare_and_overview(self) -> None:
        rows = reports.revenue_by_fare(self.store, service_date=DAY)
        self.assertEqual(rows[0]["net_cents"], 1900)
        overview = reports.network_overview(self.store)
        self.assertEqual(overview["stations"], 3)
        self.assertEqual(overview["route_length_km"], 30.4)

    def test_export_import_round_trip(self) -> None:
        payload = interchange.export_network(self.store)
        with tempfile.TemporaryDirectory() as tmp:
            other = Store(Path(tmp) / "copy.db")
            try:
                result = interchange.import_network(other, "pat", payload)
                self.assertFalse(result["partial"])
                self.assertEqual(result["imported"], {"stations": 3, "sections": 2})
                self.assertEqual(
                    [s.code for s in network.list_stations(other)], ["ALP", "BRK", "CRD"]
                )
            finally:
                other.close()

    def test_partial_import_reports_rows_and_commits_good_ones(self) -> None:
        payload = {
            "format": "railora-export",
            "version": 1,
            "stations": [
                {"code": "EAST", "name": "Eastfield", "platforms": 2},
                {"code": "BAD!", "name": "Broken", "platforms": 2},
                {"code": "WEST", "name": "Westfield", "platforms": 1, "surprise": True},
            ],
            "sections": [
                {"from": "EAST", "to": "ALP", "length_m": 5000},
                {"from": "EAST", "to": "ZZZ", "length_m": 5000},
            ],
        }
        result = interchange.import_network(self.store, "pat", payload)
        self.assertTrue(result["partial"])
        self.assertEqual(result["imported"], {"stations": 1, "sections": 1})
        self.assertEqual(len(result["errors"]), 3)
        self.assertEqual(network.get_station(self.store, "EAST").name, "Eastfield")

    def test_import_rejects_wrong_format(self) -> None:
        with self.assertRaises(ValidationError):
            interchange.import_network(self.store, "pat", {"format": "other", "version": 1})

    def test_csv_export_escapes_formulas(self) -> None:
        network.add_station(self.store, "sam", "EVL", "=2+2", platforms=1)
        text = interchange.export_stations_csv(self.store)
        self.assertIn("'=2+2", text)

    def test_backup_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = Path(tmp) / "backup.db"
            result = interchange.backup(self.store, backup_path)
            self.assertGreater(result["bytes"], 0)
            self.assertEqual(stat.S_IMODE(os.stat(backup_path).st_mode), 0o600)
            with self.assertRaises(StorageError):
                interchange.backup(self.store, backup_path)
            target = Path(tmp) / "restored.db"
            restored = interchange.restore(backup_path, target)
            self.assertEqual(restored["integrity"], "ok")
            with Store(target) as copy:
                self.assertEqual(len(network.list_stations(copy)), 3)
            with self.assertRaises(StorageError):
                interchange.restore(backup_path, target)


if __name__ == "__main__":
    unittest.main()

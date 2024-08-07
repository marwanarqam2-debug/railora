"""Reports, import/export round trips, partial imports, backup/restore."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

import pytest
from railora_fixtures import DAY, TicketingTestCase, build_service

from railora import interchange, network, reports, timetable, weather, weather_seasons
from railora.errors import StorageError, ValidationError
from railora.store import Store


class ReportInterchangeTests(TicketingTestCase):
    seats = 10

    def setUp(self) -> None:
        super().setUp()
        self.sell()
        self.sell(destination="BRK")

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
        load = reports.service_load(self.store, timetable.get_service(self.store, "IC1", DAY))
        self.assertEqual(load["sold"], 2)
        self.assertEqual(load["remaining"], 8)
        self.assertEqual(load["load_percent"], 20.0)

    def test_departure_board_filters_orders_and_caps_loudly(self) -> None:
        build_service(self.store, "IC2", dep="10:00", publish=True)
        build_service(self.store, "IC0", dep="08:00", publish=True)
        board = reports.departure_board(self.store, "ALP", DAY, after_min=8 * 60 + 30)
        self.assertEqual([row["service"] for row in board], ["IC1", "IC2"])
        capped = reports.departure_board(self.store, "ALP", DAY, limit=2)
        self.assertEqual([row["service"] for row in capped[:2]], ["IC0", "IC1"])
        self.assertEqual(capped[2], {"truncated": True, "shown": 2})
        with self.assertRaises(ValidationError):
            reports.departure_board(self.store, "ALP", DAY, limit=0)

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
                expected_counts = {"stations": 3, "sections": 2, "weather_readings": 0}
                expected_counts |= {"seasonal_plans": 0, "structures": 0}
                expected_counts |= {"feeder_stations": 0, "electrical_sections": 0}
                expected_counts |= {"unit_diagrams": 0, "diagram_legs": 0}
                expected_counts |= {"running_records": 0, "passenger_notices": 0}
                self.assertEqual(result["imported"], expected_counts)
                self.assertEqual(
                    [s.code for s in network.list_stations(other)],
                    ["ALP", "BRK", "CRD"],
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
        partial_counts = {"stations": 1, "sections": 1, "weather_readings": 0}
        partial_counts |= {"seasonal_plans": 0, "structures": 0}
        partial_counts |= {"feeder_stations": 0, "electrical_sections": 0}
        partial_counts |= {"unit_diagrams": 0, "diagram_legs": 0}
        partial_counts |= {"running_records": 0, "passenger_notices": 0}
        self.assertEqual(result["imported"], partial_counts)
        self.assertEqual(len(result["errors"]), 3)
        self.assertEqual(network.get_station(self.store, "EAST").name, "Eastfield")

    def test_weather_export_import_round_trip(self) -> None:
        weather.record_reading(
            self.store,
            "sam",
            kind="observed",
            phenomenon="leaf_fall",
            severity="major",
            valid_on=DAY,
            start_min=360,
            end_min=1080,
            section_from="ALP",
            section_to="BRK",
            adhesion_risk=80,
            source="lineside sensor",
        )
        plan = weather_seasons.create_plan(
            self.store,
            "sam",
            "LEAF26",
            kind="leaf_fall",
            name="Leaf-fall export season",
            valid_from="2026-10-05",
            valid_to="2026-12-20",
            trigger_phenomenon="leaf_fall",
            adhesion_risk_at_least=70,
            speed_cap_kmh=60,
            extra_minutes_per_leg=4,
            treatment_interval_days=3,
        )
        weather_seasons.transition_plan(self.store, "pat", plan.code, "active")
        payload = interchange.export_network(self.store)
        self.assertEqual(len(payload["weather_readings"]), 1)  # type: ignore[arg-type]
        self.assertEqual(payload["seasonal_plans"][0]["code"], "LEAF26")  # type: ignore[index]
        with tempfile.TemporaryDirectory() as tmp:
            other = Store(Path(tmp) / "weather-copy.db")
            try:
                result = interchange.import_network(other, "pat", payload)
                self.assertFalse(result["partial"])
                self.assertEqual(result["imported"]["weather_readings"], 1)  # type: ignore[index]
                self.assertEqual(result["imported"]["seasonal_plans"], 1)  # type: ignore[index]
                imported = weather.list_readings(other, status="active")
                self.assertEqual(imported[0].phenomenon, "leaf_fall")
                self.assertEqual(imported[0].adhesion_risk, 80)
                self.assertEqual(imported[0].section, "ALP-BRK")
                plans = weather_seasons.list_plans(other)
                self.assertEqual(plans[0].code, "LEAF26")
                self.assertEqual(plans[0].status, "draft")
                self.assertEqual(plans[0].speed_cap_kmh, 60)
            finally:
                other.close()

    def test_import_rejects_wrong_format(self) -> None:
        with self.assertRaises(ValidationError):
            interchange.import_network(self.store, "pat", {"format": "other", "version": 1})

    def test_csv_export_escapes_formulas(self) -> None:
        network.add_station(self.store, "sam", "EVL", "=2+2", platforms=1)
        text = interchange.export_stations_csv(self.store)
        self.assertIn("'=2+2", text)

    @pytest.mark.xfail(
        sys.platform == "win32",
        reason="POSIX file permissions not enforced on Windows",
        strict=False,
    )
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

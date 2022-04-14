"""Range reports: punctuality, possession calendar, revenue by day."""

from __future__ import annotations

import unittest

from railora import (
    freight,
    incidents,
    passes,
    possessions,
    reports,
    stock,
    tickets,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, build_freight_service


class RangeReportTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        stock.add_unit(
            self.store,
            "sam",
            "DMU1",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=10,
        )
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        tickets.add_fare(self.store, "sam", "STD", "Standard", base_cents=500, per_zone_cents=300)

    def test_punctuality_groups_delay_by_service(self) -> None:
        self.report("signal", "major", 20, "signal failure", at_station="ALP")
        second = self.report("weather", "minor", 5, "leaf fall")
        incidents.transition_incident(self.store, "sam", second.id, "resolved")
        report = reports.punctuality(self.store, DAY, DAY)
        self.assertEqual(report["incidents"], 2)
        self.assertEqual(report["total_delay_min"], 25)
        row = report["services"][0]
        self.assertEqual(row["mean_delay_min"], 12.5)
        self.assertEqual(row["worst_delay_min"], 20)
        self.assertEqual(row["unresolved"], 1)
        empty = reports.punctuality(self.store, "2027-01-01", "2027-01-31")
        self.assertEqual(empty["services"], [])

    def test_possession_calendar_groups_by_day(self) -> None:
        proposed = possessions.propose_possession(
            self.store,
            "sam",
            "ALP",
            "BRK",
            DAY,
            start_min=parse_clock("22:00"),
            end_min=parse_clock("23:30"),
            reason="rail grinding",
        )
        possessions.transition_possession(self.store, "pat", proposed.id, "approved")
        calendar = reports.possession_calendar(self.store, DAY, "2026-12-31")
        self.assertEqual(calendar["possessions"], 1)
        self.assertEqual(calendar["minutes_by_status"], {"approved": 90})
        entry = calendar["days"][0]["possessions"][0]
        self.assertEqual(entry["section"], "ALP-BRK")
        self.assertEqual(entry["duration_min"], 90)

    def test_revenue_range_attributes_each_stream(self) -> None:
        tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD")
        passes.sell_pass(self.store, "sam", "STD", "ALP", "BRK", valid_from=DAY, duration_days=7)
        build_freight_service(self.store)
        freight.book_consignment(
            self.store,
            "sam",
            "FR1",
            DAY,
            "ALP",
            "BRK",
            commodity="timber",
            weight_kg=1000,
            rate_cents_per_kg=12,
        )
        report = reports.revenue_range(self.store, DAY, DAY)
        # Ticket 1100 + pass 6400 + freight 12000 = 19500.
        self.assertEqual(report["net_cents"], 19500)
        self.assertEqual(report["totals_cents"]["freight"], 12000)
        self.assertEqual(report["days"][0]["tickets_cents"], 1100)

    def test_range_validation(self) -> None:
        with self.assertRaises(Exception) as caught:
            reports.punctuality(self.store, "2026-12-31", DAY)
        self.assertEqual(getattr(caught.exception, "code", ""), "validation_error")


if __name__ == "__main__":
    unittest.main()

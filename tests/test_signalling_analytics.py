"""Signalling analytics: reliability, coverage, forecasts, utilisation."""

from __future__ import annotations

import unittest
from typing import cast

from railora import signalling, signalling_analytics, stock
from railora import signalling_coverage as coverage
from railora import signalling_degraded as degraded
from railora import signalling_failures as failures
from railora import signalling_protection as protection
from railora import signalling_reliability as reliability
from railora import signalling_routes as routes
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase

analytics = signalling_analytics
DECEMBER = ("2026-12-01", "2026-12-31")


class AnalyticsTestCase(ServiceTestCase):
    """A small signalling estate with failures, routes and fitments."""

    def add_signal(
        self, code: str, position: int, **overrides: object
    ) -> signalling.Signal:
        options: dict[str, object] = {
            "kind": "colour_light",
            "name": f"Analytics signal {code}",
            "section_from": "ALP",
            "section_to": "BRK",
            "position_m": position,
            "sighting_m": 320,
            "installed_on": "2019-06-01",
            **overrides,
        }
        return signalling.register_signal(self.store, "sam", code, **options)  # type: ignore[arg-type]

    def add_first(self, level: int = 0) -> signalling.Signal:
        return self.add_signal("SIG1", 1000, protection_level=level)

    def add_second(self, level: int = 0) -> signalling.Signal:
        return self.add_signal("SIG2", 9000, protection_level=level)

    def add_station_signal(self, code: str, station: str) -> signalling.Signal:
        return signalling.register_signal(
            self.store,
            "sam",
            code,
            kind="semaphore",
            name=f"Station signal {code}",
            station_code=station,
            sighting_m=180,
            installed_on="2018-03-01",
        )

    def fail(
        self,
        code: str,
        mode: str,
        severity: str,
        reported: str,
        at: str,
        restored: tuple[str, str] | None = None,
        note: str = "",
    ) -> failures.SignalFailure:
        failure = failures.report_failure(
            self.store,
            "sam",
            code,
            mode=mode,
            severity=severity,
            description=f"{mode} observed at {code} {note}".strip(),
            reported_on=reported,
            reported_min=parse_clock(at),
        )
        if restored is not None:
            failure = failures.restore_failure(
                self.store,
                "sam",
                failure.reference,
                restored_on=restored[0],
                restored_min=parse_clock(restored[1]),
                note="repaired and tested",
            )
        return failure

    def seed_failures(self, tag: str = "") -> None:
        """SIG1 dark twice, SIG2 wrong-side once, SIG3 intermittent open."""
        self.add_first(level=1)
        self.add_second(level=2)
        self.add_station_signal("SIG3", "BRK")
        self.fail(
            "SIG1",
            "dark",
            "major",
            "2026-12-02",
            "08:00",
            ("2026-12-02", "10:00"),
            note=tag,
        )
        self.fail(
            "SIG1",
            "dark",
            "critical",
            "2026-12-10",
            "07:30",
            ("2026-12-10", "09:00"),
            note=tag,
        )
        self.fail(
            "SIG2",
            "wrong_side",
            "critical",
            "2026-12-12",
            "06:00",
            ("2026-12-12", "12:00"),
        )
        self.fail("SIG3", "intermittent", "minor", "2026-12-20", "18:00", note=tag)

    def record_spad(
        self,
        signal_code: str,
        at: str,
        description: str,
        overshoot: int,
        driver: str | None = None,
    ) -> protection.SpadEvent:
        return protection.record_spad(
            self.store,
            "sam",
            signal_code,
            "IC1",
            DAY,
            occurred_min=parse_clock(at),
            description=description,
            overshoot_m=overshoot,
            driver_code=driver,
        )

    def buckets_by_name(
        self, forecast: dict[str, object]
    ) -> dict[str, dict[str, object]]:
        buckets = cast(list[dict[str, object]], forecast["buckets"])
        return {str(bucket["bucket"]): bucket for bucket in buckets}

    def inspect_sig1(self) -> None:
        signalling.inspect_signal(
            self.store, "sam", "SIG1", inspected_on=DAY, inspector="ivy"
        )

    def fit_unit(self, unit: str, system: str, fitted: str, expires: str) -> None:
        protection.fit_unit(
            self.store, "sam", unit, system=system, fitted_on=fitted, expires_on=expires
        )

    def seed_degraded(self) -> None:
        """One completed single-line authorisation against SIG1's failure."""
        open_failure = self.fail("SIG1", "power", "major", DAY, "07:00")
        authorisation = degraded.authorise_degraded(
            self.store,
            "sam",
            "ALP",
            "BRK",
            kind="single_line",
            auth_date=DAY,
            start_min=parse_clock("08:00"),
            end_min=parse_clock("10:00"),
            pilotman="pat",
            requested_by="rue",
            reason="power failure at SIG1",
            failure_reference=open_failure.reference,
        )
        degraded.transition_degraded(
            self.store,
            "sam",
            authorisation.reference,
            "completed",
            completed_end_min=parse_clock("09:30"),
        )

    def seed_fleet(self) -> None:
        """Three powered units: TPWS, AWS expiring soon, and unfitted."""
        self.add_dmu("DMU1")
        self.add_dmu("DMU2")
        stock.add_unit(
            self.store,
            "sam",
            "LOC1",
            kind="locomotive",
            power="electric",
            home_station="ALP",
            seats=0,
        )
        self.fit_unit("DMU1", "tpws", "2026-01-01", "2028-06-01")
        self.fit_unit("DMU2", "aws", "2025-01-01", "2027-01-20")


class ReliabilityTests(AnalyticsTestCase):
    def test_per_signal_reliability_ranks_weighted_score_first(self) -> None:
        self.seed_failures("ranking")
        report = reliability.reliability_report(self.store, *DECEMBER)
        self.assertEqual(report["days"], 31)
        self.assertEqual(report["signals_affected"], 3)
        self.assertEqual(report["failures"], 4)
        entries = cast(list[dict[str, object]], report["signals"])
        self.assertEqual(
            [entry["signal"] for entry in entries], ["SIG1", "SIG2", "SIG3"]
        )
        sig1 = entries[0]
        self.assertEqual(sig1["failures"], 2)
        self.assertEqual(sig1["critical"], 1)
        self.assertEqual(sig1["outage_minutes"], 210)
        self.assertEqual(sig1["mean_outage_minutes"], 105.0)
        self.assertEqual(sig1["weighted_score"], 12)
        self.assertEqual(sig1["repeat_modes"], ["dark"])
        self.assertEqual(sig1["worst_mode"], "dark")
        self.assertEqual(sig1["place"], "ALP-BRK")
        sig2 = entries[1]
        self.assertEqual(sig2["outage_minutes"], 360)
        self.assertEqual(sig2["weighted_score"], 9)
        sig3 = entries[2]
        self.assertEqual(sig3["place"], "BRK")
        self.assertEqual(sig3["open"], 1)
        self.assertEqual(report["worst_signal"], "SIG1")
        self.assertEqual(report["repeat_offenders"], ["SIG1"])
        self.assertFalse(report["partial"])

    def test_open_critical_failure_marks_reliability_partial(self) -> None:
        self.add_first()
        self.fail("SIG1", "wrong_side", "critical", "2026-12-05", "05:00")
        open_report = reliability.reliability_report(self.store, *DECEMBER)
        self.assertTrue(open_report["partial"])
        entries = cast(list[dict[str, object]], open_report["signals"])
        self.assertEqual(entries[0]["availability_percent"], 13.58)

    def test_empty_range_reliability_is_quiet(self) -> None:
        quiet_report = reliability.reliability_report(
            self.store, "2026-01-01", "2026-01-31"
        )
        self.assertEqual(quiet_report["failures"], 0)
        self.assertIsNone(quiet_report["worst_signal"])
        self.assertIsNone(quiet_report["mean_outage_minutes"])
        self.assertEqual(quiet_report["signals"], [])

    def test_mode_pareto_shares_and_vital_few(self) -> None:
        self.seed_failures("pareto")
        pareto = reliability.mode_pareto(self.store, *DECEMBER)
        self.assertEqual(pareto["failures"], 4)
        self.assertEqual(pareto["dominant_mode"], "dark")
        modes = cast(list[dict[str, object]], pareto["modes"])
        self.assertEqual(modes[0]["mode"], "dark")
        dark = modes[0]
        self.assertEqual(dark["failures"], 2)
        self.assertEqual(dark["share_percent"], 50.0)
        self.assertEqual(dark["cumulative_percent"], 50.0)
        self.assertEqual(dark["signals_affected"], 1)
        self.assertEqual(modes[-1]["cumulative_percent"], 100.0)
        self.assertIn("dark", cast(list[str], pareto["vital_few"]))

    def test_place_reliability_collects_three_stories(self) -> None:
        self.seed_failures("places")
        self.seed_degraded()
        self.record_spad("SIG1", "09:02", "passed SIG1 at danger", 14)
        places = reliability.place_reliability(self.store, *DECEMBER)
        rows = cast(list[dict[str, object]], places["places"])
        section_row = next(row for row in rows if row["place"] == "ALP-BRK")
        self.assertEqual(section_row["failures"], 4)
        self.assertEqual(section_row["degraded_minutes"], 90)
        self.assertEqual(section_row["degraded_authorisations"], 1)
        self.assertEqual(section_row["spads"], 1)
        station_row = next(row for row in rows if row["place"] == "BRK")
        self.assertEqual(station_row["failures"], 1)
        self.assertEqual(places["worst_place"], "ALP-BRK")

    def test_degraded_summary_planned_against_actual(self) -> None:
        self.add_first()
        self.seed_degraded()
        summary = reliability.degraded_summary(self.store, *DECEMBER)
        self.assertEqual(summary["authorisations"], 1)
        self.assertEqual(summary["planned_minutes"], 120)
        self.assertEqual(summary["actual_minutes"], 90)
        self.assertEqual(summary["overrun_minutes"], -30)
        self.assertEqual(summary["completion_percent"], 100.0)
        self.assertEqual(summary["failure_justified"], 1)
        longest = cast(dict[str, object], summary["longest"])
        self.assertEqual(longest["pilotman"], "pat")
        self.assertEqual(longest["minutes"], 90)
        by_kind = cast(list[dict[str, object]], summary["by_kind"])
        self.assertEqual(by_kind[0]["kind"], "single_line")
        by_pilotman = cast(list[dict[str, object]], summary["by_pilotman"])
        self.assertEqual(by_pilotman[0], {"name": "pat", "count": 90})

    def test_spad_summary_bands_and_repeats(self) -> None:
        self.add_first()
        self.add_second()
        self.add_driver("DRV1")
        self.record_spad("SIG1", "09:02", "short overshoot", 6, driver="DRV1")
        self.record_spad("SIG2", "09:10", "long overshoot", 80, driver="DRV1")
        summary = reliability.spad_summary(self.store, *DECEMBER)
        self.assertEqual(summary["events"], 2)
        bands = cast(dict[str, int], summary["overshoot_bands"])
        self.assertEqual(bands["short"], 1)
        self.assertEqual(bands["long"], 1)
        self.assertEqual(bands["medium"], 0)
        self.assertEqual(summary["mean_overshoot_m"], 43.0)
        self.assertEqual(summary["worst_overshoot_m"], 80)
        worst = cast(dict[str, object], summary["worst_event"])
        self.assertEqual(worst["signal"], "SIG2")
        self.assertEqual(summary["repeat_drivers"], ["DRV1"])
        self.assertEqual(summary["repeat_signals"], [])
        self.assertEqual(summary["without_driver"], 0)

    def test_monthly_trend_keeps_quiet_months(self) -> None:
        self.seed_failures("inventory")
        trend = reliability.monthly_trend(self.store, "2026-10-01", "2026-12-31")
        months = cast(list[dict[str, object]], trend["months"])
        self.assertEqual(
            [month["month"] for month in months], ["2026-10", "2026-11", "2026-12"]
        )
        self.assertEqual(months[0]["failures"], 0)
        self.assertEqual(months[2]["failures"], 4)
        self.assertEqual(months[2]["restored"], 3)
        self.assertEqual(trend["busiest_month"], "2026-12")
        self.assertEqual(trend["direction"], "worsening")
        self.assertEqual(trend["total_failures"], 4)

    def test_monthly_trend_flat_when_nothing_happened(self) -> None:
        trend = reliability.monthly_trend(self.store, "2026-01-01", "2026-03-31")
        self.assertEqual(trend["direction"], "flat")
        self.assertIsNone(trend["busiest_month"])
        self.assertEqual(trend["total_spads"], 0)


class CoverageTests(AnalyticsTestCase):
    def test_signal_inventory_counts_the_register(self) -> None:
        self.seed_failures("headline")
        self.inspect_sig1()
        inventory = coverage.signal_inventory(self.store, on_date=DAY)
        self.assertEqual(inventory["signals"], 3)
        self.assertEqual(inventory["active"], 3)
        self.assertEqual(inventory["section_signals"], 2)
        self.assertEqual(inventory["station_signals"], 1)
        self.assertEqual(inventory["highest_protection_level"], 2)
        self.assertEqual(inventory["open_failures"], 1)
        by_kind = cast(list[dict[str, object]], inventory["by_kind"])
        self.assertEqual(by_kind[0], {"kind": "colour_light", "count": 2})
        self.assertIn("SIG2", cast(list[str], inventory["inspection_overdue"]))
        self.assertTrue(inventory["partial"])
        longest = cast(dict[str, object], inventory["longest_overdue"])
        self.assertGreater(cast(int, longest["overdue_days"]), 0)

    def test_inspection_forecast_buckets(self) -> None:
        self.add_first()
        self.add_second()
        self.inspect_sig1()
        forecast = coverage.inspection_forecast(
            self.store, on_date=DAY, horizon_days=90
        )
        by_name = self.buckets_by_name(forecast)
        self.assertEqual(by_name["overdue"]["signals"], 1)
        self.assertEqual(by_name["due_within_30_days"]["signals"], 1)
        self.assertEqual(forecast["overdue"], 1)
        self.assertTrue(forecast["partial"])

    def test_protection_coverage_names_shortfalls(self) -> None:
        self.add_first(level=2)
        self.seed_fleet()
        shortfall_report = coverage.protection_coverage(self.store, on_date=DAY)
        self.assertEqual(shortfall_report["powered_units"], 3)
        self.assertEqual(shortfall_report["highest_required_level"], 2)
        self.assertEqual(shortfall_report["covered_units"], 1)
        self.assertEqual(shortfall_report["coverage_percent"], 33.3)
        self.assertEqual(shortfall_report["unfitted_units"], ["LOC1"])
        shortfalls = cast(list[dict[str, object]], shortfall_report["shortfalls"])
        self.assertEqual([entry["unit"] for entry in shortfalls], ["DMU2", "LOC1"])
        self.assertIn("below", cast(list[str], shortfalls[0]["reasons"])[0])
        by_kind = cast(list[dict[str, object]], shortfall_report["by_kind"])
        dmu_row = next(row for row in by_kind if row["kind"] == "dmu")
        self.assertEqual(dmu_row["coverage_percent"], 50.0)
        self.assertTrue(shortfall_report["partial"])

    def test_protection_coverage_expired_certification(self) -> None:
        self.add_first(level=1)
        self.add_dmu("DMU1")
        self.fit_unit("DMU1", "aws", "2024-01-01", "2025-01-01")
        expired_report = coverage.protection_coverage(self.store, on_date=DAY)
        self.assertEqual(expired_report["expired_units"], ["DMU1"])
        self.assertEqual(expired_report["covered_units"], 0)
        shortfalls = cast(list[dict[str, object]], expired_report["shortfalls"])
        self.assertEqual(shortfalls[0]["state"], "expired")

    def test_expiry_forecast_buckets_the_fleet(self) -> None:
        self.seed_fleet()
        forecast = coverage.expiry_forecast(self.store, on_date=DAY)
        by_name = self.buckets_by_name(forecast)
        self.assertEqual(by_name["within_30_days"]["units"], 1)
        self.assertEqual(by_name["beyond_365_days"]["units"], 1)
        self.assertEqual(forecast["no_expiry_units"], ["LOC1"])
        self.assertEqual(forecast["expiring_within_90_days"], 1)
        self.assertEqual(forecast["expired"], 0)
        self.assertFalse(forecast["partial"])

    def test_service_coverage_judges_the_formation(self) -> None:
        self.add_first(level=1)
        self.seed_fleet()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        formed_report = coverage.service_coverage(self.store, on_date=DAY)
        self.assertEqual(formed_report["services"], 1)
        self.assertEqual(formed_report["covered_services"], 1)
        self.assertEqual(formed_report["uncovered_services"], 0)
        self.assertEqual(formed_report["coverage_percent"], 100.0)
        entries = cast(list[dict[str, object]], formed_report["entries"])
        self.assertEqual(entries[0]["standing"], "covered")
        self.assertEqual(entries[0]["required_level"], 1)
        self.assertFalse(formed_report["partial"])

    def test_service_coverage_unformed_is_named(self) -> None:
        self.add_first(level=2)
        unformed_report = coverage.service_coverage(self.store, on_date=DAY)
        self.assertEqual(unformed_report["unformed_services"], 1)
        self.assertIsNone(unformed_report["coverage_percent"])
        entries = cast(list[dict[str, object]], unformed_report["entries"])
        self.assertEqual(entries[0]["standing"], "unformed")

    def test_route_utilisation_by_section(self) -> None:
        self.add_first()
        self.add_second()
        first = routes.set_route(
            self.store,
            "sam",
            "SIG1",
            "SIG2",
            route_date=DAY,
            start_min=parse_clock("08:00"),
            end_min=parse_clock("09:00"),
            service_code="IC1",
            service_date=DAY,
        )
        routes.transition_route(self.store, "sam", first.reference, "released")
        routes.set_route(
            self.store,
            "sam",
            "SIG1",
            "SIG2",
            route_date=DAY,
            start_min=parse_clock("20:00"),
            end_min=parse_clock("20:30"),
        )
        utilisation = coverage.route_utilisation(self.store, *DECEMBER)
        self.assertEqual(utilisation["routes"], 2)
        self.assertEqual(utilisation["route_minutes"], 90)
        self.assertEqual(utilisation["mean_route_minutes"], 45.0)
        self.assertEqual(utilisation["busiest_section"], "ALP-BRK")
        self.assertEqual(utilisation["service_linked_routes"], 1)
        self.assertEqual(utilisation["unlinked_routes"], 1)
        peak = cast(dict[str, object], utilisation["peak_day"])
        self.assertEqual(peak, {"date": DAY, "routes": 2})
        sections = cast(list[dict[str, object]], utilisation["by_section"])
        self.assertEqual(sections[0]["released"], 1)
        self.assertEqual(sections[0]["set_minutes"], 30)

    def test_coverage_report_headline(self) -> None:
        self.seed_failures("cli-range")
        self.seed_fleet()
        self.inspect_sig1()
        headline_report = coverage.coverage_report(self.store, on_date=DAY)
        headline = cast(dict[str, object], headline_report["headline"])
        self.assertEqual(headline["active_signals"], 3)
        self.assertEqual(headline["open_failures"], 1)
        self.assertEqual(headline["fleet_coverage_percent"], 33.3)
        self.assertEqual(headline["unformed_services"], 1)
        self.assertTrue(headline_report["partial"])
        expiry = cast(dict[str, object], headline_report["expiry"])
        self.assertEqual(expiry["expiring_within_90_days"], 1)


class SeverityDemandTests(AnalyticsTestCase):
    def test_severity_summary_weights_the_risk(self) -> None:
        self.seed_failures("severity")
        summary = analytics.severity_summary(self.store, *DECEMBER)
        self.assertEqual(summary["failures"], 4)
        self.assertEqual(summary["weighted_score"], 22)
        rows = cast(list[dict[str, object]], summary["severities"])
        critical = rows[0]
        self.assertEqual(critical["severity"], "critical")
        self.assertEqual(critical["failures"], 2)
        self.assertEqual(critical["weighted_score"], 18)
        self.assertEqual(critical["weighted_share_percent"], 81.8)
        self.assertEqual(critical["open"], 0)
        minor = rows[2]
        self.assertEqual(minor["open"], 1)
        self.assertFalse(summary["partial"])

    def test_restoration_summary_median_and_slowest(self) -> None:
        self.seed_failures("restoration")
        summary = analytics.restoration_summary(self.store, *DECEMBER)
        self.assertEqual(summary["restored"], 3)
        self.assertEqual(summary["still_open"], 1)
        self.assertEqual(summary["restoration_percent"], 75.0)
        self.assertEqual(summary["median_minutes"], 120)
        self.assertEqual(summary["slowest_minutes"], 360)
        self.assertEqual(summary["fastest_minutes"], 90)
        self.assertEqual(summary["restored_within_day"], 3)
        slowest = cast(dict[str, object], summary["slowest_failure"])
        self.assertEqual(slowest["signal"], "SIG2")
        self.assertEqual(slowest["mode"], "wrong_side")
        by_mode = cast(list[dict[str, object]], summary["by_mode"])
        dark_row = next(row for row in by_mode if row["mode"] == "dark")
        self.assertEqual(dark_row["mean_minutes"], 105.0)

    def test_restoration_summary_empty_range(self) -> None:
        summary = analytics.restoration_summary(self.store, "2026-01-01", "2026-01-31")
        self.assertEqual(summary["failures"], 0)
        self.assertIsNone(summary["median_minutes"])
        self.assertIsNone(summary["slowest_failure"])
        self.assertEqual(summary["by_mode"], [])

    def test_demand_map_by_place(self) -> None:
        self.seed_failures("demand")
        demand = analytics.demand_map(self.store, on_date=DAY)
        self.assertEqual(demand["highest_level_anywhere"], 2)
        self.assertEqual(demand["most_demanding_place"], "ALP-BRK")
        self.assertEqual(demand["places_with_demand"], 1)
        places = cast(list[dict[str, object]], demand["places"])
        section = places[0]
        self.assertEqual(section["signals"], 2)
        self.assertEqual(section["highest_level"], 2)
        demanding = cast(list[dict[str, object]], section["demanding_signals"])
        self.assertEqual([entry["signal"] for entry in demanding], ["SIG1", "SIG2"])

    def test_level_matrix_supply_against_demand(self) -> None:
        self.add_first(level=2)
        self.seed_fleet()
        matrix = analytics.level_matrix(self.store, on_date=DAY)
        self.assertEqual(matrix["highest_demand"], 2)
        self.assertEqual(matrix["certified_units_at_or_above_demand"], 1)
        self.assertFalse(matrix["demand_without_supply"])
        levels = cast(list[dict[str, object]], matrix["levels"])
        self.assertEqual(levels[2]["signals_demanding"], 1)
        self.assertEqual(levels[2]["units_carrying"], 1)
        self.assertEqual(levels[2]["units"], ["DMU1"])
        self.assertEqual(levels[0]["units"], ["LOC1"])
        self.assertEqual(levels[3]["signals_demanding"], 0)

    def test_level_matrix_demand_without_supply(self) -> None:
        self.add_first(level=3)
        self.add_dmu("DMU9")
        matrix = analytics.level_matrix(self.store, on_date=DAY)
        self.assertTrue(matrix["demand_without_supply"])
        self.assertTrue(matrix["partial"])
        self.assertEqual(matrix["certified_units_at_or_above_demand"], 0)


class EdgeAnalyticsTests(AnalyticsTestCase):
    def test_empty_estate_analytics_are_quiet(self) -> None:
        empty_inventory = coverage.signal_inventory(self.store, on_date=DAY)
        self.assertEqual(empty_inventory["signals"], 0)
        self.assertEqual(empty_inventory["highest_protection_level"], 0)
        self.assertIsNone(empty_inventory["longest_overdue"])
        self.assertFalse(empty_inventory["partial"])
        empty_demand = analytics.demand_map(self.store, on_date=DAY)
        self.assertEqual(empty_demand["places"], [])
        self.assertIsNone(empty_demand["most_demanding_place"])
        empty_matrix = analytics.level_matrix(self.store, on_date=DAY)
        self.assertEqual(empty_matrix["highest_demand"], 0)
        self.assertFalse(empty_matrix["partial"])
        utilisation = coverage.route_utilisation(self.store, *DECEMBER)
        self.assertEqual(utilisation["routes"], 0)
        self.assertIsNone(utilisation["busiest_section"])
        self.assertIsNone(utilisation["peak_day"])
        pareto = reliability.mode_pareto(self.store, *DECEMBER)
        self.assertEqual(pareto["modes"], [])
        self.assertIsNone(pareto["dominant_mode"])
        degraded_rows = reliability.degraded_summary(self.store, *DECEMBER)
        self.assertEqual(degraded_rows["authorisations"], 0)
        self.assertIsNone(degraded_rows["longest"])
        spads = reliability.spad_summary(self.store, *DECEMBER)
        self.assertEqual(spads["events"], 0)
        self.assertIsNone(spads["worst_event"])

    def test_analytics_refuse_reversed_ranges(self) -> None:
        with self.assert_error("validation_error"):
            reliability.reliability_report(self.store, "2026-12-31", "2026-12-01")
        with self.assert_error("validation_error"):
            coverage.route_utilisation(self.store, "2026-12-31", "2026-12-01")
        with self.assert_error("validation_error"):
            analytics.severity_summary(self.store, "2027-01-01", "2026-01-01")

    def test_inventory_counts_retired_signals_separately(self) -> None:
        self.add_first()
        self.add_second()
        signalling.retire_signal(self.store, "sam", "SIG2")
        retired_inventory = coverage.signal_inventory(self.store, on_date=DAY)
        self.assertEqual(retired_inventory["signals"], 2)
        self.assertEqual(retired_inventory["active"], 1)
        self.assertEqual(retired_inventory["retired"], 1)
        by_status = cast(list[dict[str, object]], retired_inventory["by_status"])
        self.assertEqual({row["status"] for row in by_status}, {"active", "retired"})

    def test_expiry_forecast_expired_bucket_marks_partial(self) -> None:
        self.add_dmu("DMU7")
        self.fit_unit("DMU7", "tpws", "2023-05-01", "2025-05-01")
        forecast = coverage.expiry_forecast(self.store, on_date=DAY)
        self.assertEqual(forecast["expired"], 1)
        self.assertTrue(forecast["partial"])
        by_name = self.buckets_by_name(forecast)
        expired_entries = cast(list[dict[str, object]], by_name["expired"]["entries"])
        self.assertEqual(expired_entries[0]["unit"], "DMU7")
        self.assertLess(cast(int, expired_entries[0]["expires_in_days"]), 0)

    def test_service_coverage_uncovered_after_demand_rises(self) -> None:
        self.add_first(level=1)
        self.add_dmu("DMU1")
        self.fit_unit("DMU1", "aws", "2026-01-01", "2027-06-01")
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        self.add_second(level=2)
        uncovered_report = coverage.service_coverage(self.store, on_date=DAY)
        self.assertEqual(uncovered_report["uncovered_services"], 1)
        self.assertEqual(uncovered_report["coverage_percent"], 0.0)
        self.assertTrue(uncovered_report["partial"])
        entries = cast(list[dict[str, object]], uncovered_report["entries"])
        self.assertEqual(entries[0]["standing"], "uncovered")
        self.assertTrue(cast(list[str], entries[0]["problems"]))

    def test_spad_bands_at_signal_and_medium(self) -> None:
        self.add_first()
        self.add_second()
        self.record_spad("SIG1", "09:01", "stopped at the signal", 0)
        self.record_spad("SIG2", "09:12", "medium overshoot", 30)
        summary = reliability.spad_summary(self.store, *DECEMBER)
        bands = cast(dict[str, int], summary["overshoot_bands"])
        self.assertEqual(bands["at_the_signal"], 1)
        self.assertEqual(bands["medium"], 1)
        self.assertEqual(summary["without_driver"], 2)
        self.assertEqual(summary["with_incident"], 0)

    def test_monthly_trend_improving_direction(self) -> None:
        self.add_first()
        self.fail(
            "SIG1", "dark", "major", "2026-10-03", "08:00", ("2026-10-03", "09:00")
        )
        self.fail(
            "SIG1", "power", "major", "2026-10-20", "08:00", ("2026-10-20", "09:00")
        )
        trend = reliability.monthly_trend(self.store, "2026-10-01", "2026-12-31")
        self.assertEqual(trend["direction"], "improving")
        self.assertEqual(trend["busiest_month"], "2026-10")
        self.assertEqual(trend["total_failures"], 2)

    def test_protection_coverage_without_demand_covers_fleet(self) -> None:
        self.add_first()
        self.seed_fleet()
        undemanded_report = coverage.protection_coverage(self.store, on_date=DAY)
        self.assertEqual(undemanded_report["highest_required_level"], 0)
        self.assertEqual(undemanded_report["covered_units"], 3)
        self.assertEqual(undemanded_report["coverage_percent"], 100.0)
        self.assertEqual(undemanded_report["shortfalls"], [])
        self.assertFalse(undemanded_report["partial"])


class AnalyticsCliTests(AnalyticsTestCase):
    def test_range_analytics_commands(self) -> None:
        self.seed_failures("cli-dated")
        for command in (
            "reliability",
            "mode-pareto",
            "place-reliability",
            "degraded-summary",
            "spad-summary",
            "monthly-trend",
            "route-utilisation",
            "severity-summary",
            "restoration-summary",
        ):
            code, payload = self.run_cli(
                "signal", command, "--from", DECEMBER[0], "--to", DECEMBER[1]
            )
            self.assertEqual(code, 0, command)
            self.assertEqual(payload["from"], DECEMBER[0], command)
            self.assertEqual(payload["to"], DECEMBER[1], command)

    def test_dated_analytics_commands(self) -> None:
        self.seed_failures("trend")
        self.seed_fleet()
        for command in (
            "inventory",
            "protection-coverage",
            "expiry-forecast",
            "service-coverage",
            "coverage-report",
            "demand-map",
            "level-matrix",
        ):
            code, payload = self.run_cli("signal", command, "--on", DAY)
            self.assertIn(code, (0, 1), command)
            self.assertEqual(payload["on"], DAY, command)
        code, payload = self.run_cli(
            "signal", "inspection-forecast", "--on", DAY, "--horizon-days", "60"
        )
        self.assertIn(code, (0, 1))
        self.assertEqual(payload["horizon_days"], 60)

    def test_cli_partial_exit_codes(self) -> None:
        self.add_first(level=2)
        self.add_dmu("DMU1")
        code, payload = self.run_cli("signal", "protection-coverage", "--on", DAY)
        self.assertEqual(code, 1)
        self.assertTrue(payload["partial"])
        matrix_code, matrix_payload = self.run_cli(
            "signal", "level-matrix", "--on", DAY
        )
        self.assertEqual(matrix_code, 1)
        self.assertTrue(matrix_payload["demand_without_supply"])
        quiet_code, quiet_payload = self.run_cli(
            "signal", "reliability", "--from", DECEMBER[0], "--to", DECEMBER[1]
        )
        self.assertEqual(quiet_code, 0)
        self.assertFalse(quiet_payload["partial"])
        demand_code, demand_payload = self.run_cli("signal", "demand-map", "--on", DAY)
        self.assertEqual(demand_code, 0)
        self.assertEqual(demand_payload["highest_level_anywhere"], 2)


if __name__ == "__main__":
    unittest.main()

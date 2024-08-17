"""Punctuality measures: right-time, PPM thresholds, cancellations."""

from __future__ import annotations

import unittest

from railora import punctuality, running, scheduling
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, build_service


def _final(case: ServiceTestCase, report: dict[str, object]) -> dict[str, object]:
    final = report["final_arrival"]
    case.assertIsInstance(final, dict)
    return final  # type: ignore[return-value]


class PunctualityMeasureTests(ServiceTestCase):
    def _second_train(
        self, code: str, dep: str, final_actual: str, **kwargs: object
    ) -> None:
        build_service(self.store, code, dep=dep, publish=True)
        planned_final = parse_clock(dep) + 30
        delay = parse_clock(final_actual) - planned_final
        running.record_actual(
            self.store,
            "sam",
            running.StopEvent(code, DAY, 3, "arrival"),
            running.ActualReport(
                parse_clock(final_actual),
                reason=str(kwargs.get("reason", "signal" if delay >= 5 else "none")),
            ),
        )

    def test_right_time_and_ppm_from_final_arrival(self) -> None:
        self.record_actual(1, "departure", "09:02")
        self.record_actual(3, "arrival", "09:34")
        self._second_train("IC2", "10:00", "10:30")
        self._second_train("IC3", "11:00", "11:42", reason="stock")
        report = punctuality.measure(self.store, DAY, DAY)
        self.assertEqual(report["services"], 3)
        self.assertEqual(report["cancelled"], 0)
        self.assertEqual(report["coverage_percent"], 100.0)
        final = _final(self, report)
        self.assertEqual(final["measured"], 3)
        self.assertEqual(final["right_time"], 1)
        self.assertEqual(final["right_time_percent"], 33.3)
        self.assertEqual(final["within_ppm"], 2)
        self.assertEqual(final["ppm_percent"], 66.7)
        self.assertEqual(final["max_delay_min"], 12)
        self.assertEqual(final["median_delay_min"], 4)
        self.assertEqual(final["total_delay_min"], 16)
        origin = report["origin_departure"]
        assert isinstance(origin, dict)
        self.assertEqual(origin["measured"], 1)
        self.assertEqual(origin["mean_delay_min"], 2.0)

    def test_threshold_table_counts_within_each_band(self) -> None:
        self.record_actual(3, "arrival", "09:31")
        self._second_train("IC2", "10:00", "10:37", reason="crew")
        final = _final(self, punctuality.measure(self.store, DAY, DAY))
        thresholds = final["thresholds"]
        assert isinstance(thresholds, list)
        by_band = {row["within_min"]: row["trains"] for row in thresholds}
        self.assertEqual(by_band[0], 0)
        self.assertEqual(by_band[1], 1)
        self.assertEqual(by_band[5], 1)
        self.assertEqual(by_band[10], 2)
        self.assertEqual(by_band[60], 2)

    def test_cancellation_counts_beside_not_inside_arrival_measures(self) -> None:
        self.record_actual(3, "arrival", "09:29")
        build_service(self.store, "IC2", dep="10:20", publish=True)
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "cancelled")
        report = punctuality.measure(self.store, DAY, DAY)
        self.assertEqual(report["services"], 2)
        self.assertEqual(report["cancelled"], 1)
        self.assertEqual(report["cancellation_percent"], 50.0)
        self.assertEqual(report["coverage_percent"], 100.0)
        final = _final(self, report)
        self.assertEqual(final["ppm_percent"], 100.0)
        cancelled = report["cancelled_services"]
        assert isinstance(cancelled, list)
        self.assertEqual(cancelled[0]["service"], "IC2")
        self.assertEqual(cancelled[0]["route"], "ALP-CRD")

    def test_unmeasured_train_lowers_coverage_not_ppm(self) -> None:
        self.record_actual(3, "arrival", "09:28")
        build_service(self.store, "IC2", dep="11:00", publish=True)
        report = punctuality.measure(self.store, DAY, DAY)
        self.assertEqual(report["measured_final_arrivals"], 1)
        self.assertEqual(report["coverage_percent"], 50.0)
        self.assertEqual(_final(self, report)["ppm_percent"], 100.0)

    def test_draft_services_never_count(self) -> None:
        build_service(self.store, "IC9", dep="12:00")
        report = punctuality.measure(self.store, DAY, DAY)
        self.assertEqual(report["services"], 1)

    def test_superseded_record_does_not_vote_twice(self) -> None:
        first = self.record_actual(3, "arrival", "09:50", reason="signal")
        running.correct_record(
            self.store,
            "sam",
            first.reference,
            running.ActualReport(parse_clock("09:32")),
        )
        final = _final(self, punctuality.measure(self.store, DAY, DAY))
        self.assertEqual(final["measured"], 1)
        self.assertEqual(final["max_delay_min"], 2)

    def test_scopes_filter_route_station_and_kind(self) -> None:
        self.record_actual(3, "arrival", "09:40", reason="weather")
        route = punctuality.checked_scope(self.store, "route", "alp-crd")
        self.assertEqual(route.code, "ALP-CRD")
        self.assertEqual(
            punctuality.measure(self.store, DAY, DAY, route)["services"], 1
        )
        reverse = punctuality.checked_scope(self.store, "route", "CRD-ALP")
        self.assertEqual(
            punctuality.measure(self.store, DAY, DAY, reverse)["services"], 0
        )
        station = punctuality.checked_scope(self.store, "station", "BRK")
        self.assertEqual(
            punctuality.measure(self.store, DAY, DAY, station)["services"], 1
        )
        freight = punctuality.checked_scope(self.store, "service_kind", "freight")
        self.assertEqual(
            punctuality.measure(self.store, DAY, DAY, freight)["services"], 0
        )

    def test_scope_validation_refuses_nonsense(self) -> None:
        with self.assert_error("performance_scope_code"):
            punctuality.checked_scope(self.store, "network", "ALP")
        with self.assert_error("performance_scope_code"):
            punctuality.checked_scope(self.store, "route", None)
        with self.assert_error("performance_route_scope"):
            punctuality.checked_scope(self.store, "route", "ALP-ALP")
        with self.assert_error("performance_no_station"):
            punctuality.checked_scope(self.store, "station", "ZZZ")
        with self.assert_error("validation_error"):
            punctuality.checked_scope(self.store, "depot", "ALP")

    def test_breakdowns_name_route_day_and_station(self) -> None:
        self.record_actual(2, "arrival", "09:21", reason="signal")
        self.record_actual(3, "arrival", "09:40", reason="signal")
        report = punctuality.measure(self.store, DAY, DAY)
        by_route = report["by_route"]
        assert isinstance(by_route, list)
        self.assertEqual(by_route[0]["route"], "ALP-CRD")
        self.assertEqual(by_route[0]["ppm_percent"], 0.0)
        by_day = report["by_day"]
        assert isinstance(by_day, list)
        self.assertEqual(by_day[0]["date"], DAY)
        by_station = report["by_station"]
        assert isinstance(by_station, list)
        stations = {row["station"] for row in by_station}
        self.assertEqual(stations, {"BRK", "CRD"})
        worst = report["worst_final_arrivals"]
        assert isinstance(worst, list)
        self.assertEqual(worst[0]["final_delay_min"], 10)

    def test_empty_range_measures_nothing_honestly(self) -> None:
        report = punctuality.measure(self.store, "2027-01-01", "2027-01-31")
        self.assertEqual(report["services"], 0)
        self.assertIsNone(report["cancellation_percent"])
        final = _final(self, report)
        self.assertIsNone(final["ppm_percent"])
        self.assertIsNone(final["mean_delay_min"])
        self.assertIsNone(final["max_delay_min"])

    def test_ppm_threshold_is_the_callers_promise(self) -> None:
        self.record_actual(3, "arrival", "09:38", reason="congestion")
        at_five = _final(self, punctuality.measure(self.store, DAY, DAY))
        at_ten = _final(
            self, punctuality.measure(self.store, DAY, DAY, ppm_threshold_min=10)
        )
        self.assertEqual(at_five["ppm_percent"], 0.0)
        self.assertEqual(at_ten["ppm_percent"], 100.0)
        with self.assert_error("validation_error"):
            punctuality.measure(self.store, DAY, DAY, ppm_threshold_min=0)

    def test_tenths_arithmetic_is_exact(self) -> None:
        self.assertEqual(punctuality.percent_tenths(2, 3), 667)
        self.assertEqual(punctuality.percent_tenths(1, 8), 125)
        self.assertIsNone(punctuality.percent_tenths(1, 0))
        self.assertEqual(punctuality.mean_tenths(-5, 2), -25)
        self.assertEqual(punctuality.mean_tenths(1, 3), 3)
        self.assertEqual(punctuality.percentile([1, 2, 3, 100], 90), 100)
        self.assertIsNone(punctuality.percentile([], 50))

    def test_headline_tenths_match_the_report(self) -> None:
        self.record_actual(3, "arrival", "09:36", reason="track")
        self._second_train("IC2", "10:00", "10:29")
        tenths = punctuality.headline_tenths(punctuality.measure(self.store, DAY, DAY))
        self.assertEqual(tenths["right_time_tenths"], 500)
        self.assertEqual(tenths["ppm_tenths"], 500)
        self.assertEqual(tenths["cancellation_tenths"], 0)
        self.assertEqual(tenths["mean_delay_tenths"], 25)
        self.assertEqual(tenths["coverage_tenths"], 1000)

    def test_weekday_and_time_band_breakdowns_keep_natural_order(self) -> None:
        self.record_actual(3, "arrival", "09:34")
        build_service(self.store, "IC7", dep="17:00", day="2026-12-25", publish=True)
        from railora import running
        from railora.values import parse_clock as clock

        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("IC7", "2026-12-25", 3, "arrival"),
            running.ActualReport(clock("17:45"), reason="congestion"),
        )
        build_service(self.store, "IC8", dep="06:00", day="2026-12-26", publish=True)
        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("IC8", "2026-12-26", 3, "arrival"),
            running.ActualReport(clock("06:29")),
        )
        report = punctuality.measure(self.store, DAY, "2026-12-26")
        by_weekday = report["by_weekday"]
        assert isinstance(by_weekday, list)
        self.assertEqual(
            [row["weekday"] for row in by_weekday],
            ["Thursday", "Friday", "Saturday"],
        )
        friday = by_weekday[1]
        self.assertEqual(friday["ppm_percent"], 0.0)
        self.assertEqual(friday["max_delay_min"], 15)
        by_band = report["by_time_band"]
        assert isinstance(by_band, list)
        self.assertEqual(
            [row["time_band"] for row in by_band],
            ["morning_peak", "evening_peak"],
        )
        saturday_band = by_band[0]
        self.assertEqual(saturday_band["services"], 2)


if __name__ == "__main__":
    unittest.main()

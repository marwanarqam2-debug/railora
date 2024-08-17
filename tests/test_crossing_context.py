"""Crossings in weather, under possession, and exported.

The weather cases pin the sighting arithmetic: a passive crossing
whose clear-air sighting is already short becomes blind in major
fog, an active one keeps its warning, and a withdrawn reading
stops blinding anything. The possession cases pin the road-impact
estimate and the diversion threshold. The export cases pin column
order, formula safety and the snapshot counts, because a closure
case built on a spreadsheet is only as good as its columns.
"""

from __future__ import annotations

import csv
import io
import unittest
from pathlib import Path

from railora import crossing_export as exporter
from railora import crossing_possessions as possession_context
from railora import crossing_weather as weather_context
from railora import possessions, weather
from railora.values import parse_clock
from railora_fixtures import DAY
from test_crossings import CrossingTestCase


def fog_reading(
    case: CrossingTestCase,
    severity: str = "major",
    start: str = "06:00",
    end: str = "12:00",
) -> object:
    """An active fog reading over the ALP-BRK section for the test day."""
    return weather.record_reading(
        case.store,
        "sam",
        kind="observed",
        phenomenon="fog",
        severity=severity,
        valid_on=DAY,
        start_min=parse_clock(start),
        end_min=parse_clock(end),
        section_from="ALP",
        section_to="BRK",
        visibility_m=120,
    )


class WeatherWatchTests(CrossingTestCase):
    def test_major_fog_blinds_passive_crossing(self) -> None:
        self.add_passive()
        fog_reading(self)
        watch = weather_context.weather_crossing_watch(self.store, DAY)
        self.assertEqual(watch["blind_crossings"], ["LC2"])
        entries = watch["entries"]
        self.assertIsInstance(entries, list)
        self.assertEqual(entries[0]["effective_sight_distance_m"], 120)  # type: ignore[index]
        self.assertEqual(entries[0]["required_sight_distance_m"], 300)  # type: ignore[index]
        self.assertTrue(entries[0]["attendant_advised"])  # type: ignore[index]

    def test_active_crossing_warns_through_fog(self) -> None:
        self.add_crossing()
        fog_reading(self)
        watch = weather_context.weather_crossing_watch(self.store, DAY)
        self.assertEqual(watch["blind_crossings"], [])
        entries = watch["entries"]
        self.assertTrue(isinstance(entries, list))
        self.assertEqual(entries[0]["effective_shortfall_m"], 180)  # type: ignore[index]
        self.assertFalse(entries[0]["treat_as_blind"])  # type: ignore[index]

    def test_withdrawn_reading_stops_blinding(self) -> None:
        self.add_passive()
        reading = fog_reading(self)
        weather.withdraw_reading(
            self.store, "jo", reading.reference, note="fog lifted early"
        )  # type: ignore[attr-defined]
        watch = weather_context.weather_crossing_watch(self.store, DAY)
        self.assertEqual(watch["entries"], [])
        self.assertEqual(watch["readings"], 0)

    def test_weather_history_counts_blind_days_once(self) -> None:
        self.add_passive()
        fog_reading(self)
        fog_reading(self, severity="critical", start="13:00", end="18:00")
        history = weather_context.crossing_weather_history(
            self.store, "LC2", "2026-12-01", "2026-12-31"
        )
        self.assertEqual(history["touched_days"], 1)
        self.assertEqual(history["blind_days"], 1)
        self.assertEqual(history["worst_visibility_m"], 120)

    def test_effective_sighting_is_the_lesser(self) -> None:
        crossing = self.add_crossing()
        self.assertEqual(
            weather_context.effective_sight_distance_m(crossing, None), 150
        )
        self.assertEqual(weather_context.effective_sight_distance_m(crossing, 90), 90)
        self.assertEqual(weather_context.effective_sight_distance_m(crossing, 900), 150)


class PossessionImpactTests(CrossingTestCase):
    def propose_possession(self) -> possessions.Possession:
        return possessions.propose_possession(
            self.store,
            "sam",
            "ALP",
            "BRK",
            DAY,
            start_min=parse_clock("09:00"),
            end_min=parse_clock("15:00"),
            reason="crossing surface renewal",
        )

    def test_impact_estimates_vehicles_and_diversion(self) -> None:
        self.add_crossing()
        self.propose_possession()
        impact = possession_context.possession_crossing_impact(self.store, DAY)
        self.assertEqual(impact["crossings_affected"], 1)
        self.assertEqual(impact["diversion_signing_expected"], ["LC1"])
        entries = impact["entries"]
        self.assertEqual(type(entries), list)
        # Six hours of a 2000-vehicle day is a quarter of the traffic.
        self.assertEqual(entries[0]["vehicles_affected_estimate"], 500)  # type: ignore[index]
        self.assertEqual(entries[0]["minutes"], 360)  # type: ignore[index]

    def test_quiet_passive_crossing_needs_no_diversion(self) -> None:
        self.add_passive()
        self.propose_possession()
        impact = possession_context.possession_crossing_impact(self.store, DAY)
        self.assertEqual(impact["diversion_signing_expected"], [])
        entries = impact["entries"]
        self.assertIs(type(entries), list)
        self.assertTrue(entries[0]["attendant_expected"])  # type: ignore[index]

    def test_possession_history_sums_minutes(self) -> None:
        self.add_crossing()
        self.propose_possession()
        history = possession_context.crossing_possession_history(
            self.store, "LC1", "2026-12-01", "2026-12-31"
        )
        self.assertEqual(history["possessions"], 1)
        self.assertEqual(history["total_minutes"], 360)

    def test_cli_context_leaves(self) -> None:
        self.add_crossing()
        code, watch = self.run_cli("crossing-context", "weather-watch", "--on", DAY)
        self.assertEqual((code, watch["entries"]), (0, []))  # type: ignore[index]
        code, impact = self.run_cli(
            "crossing-context", "possession-impact", "--on", DAY
        )
        self.assertEqual((code, impact["possessions"]), (0, 0))  # type: ignore[index]


class ExportTests(CrossingTestCase):
    def test_crossings_csv_columns_and_values(self) -> None:
        self.add_crossing()
        text = exporter.export_crossing_csv(self.store, "crossings")
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "LC1")
        self.assertEqual(rows[0]["protection"], "lights_and_bells")
        self.assertEqual(rows[0]["traffic_moment"], "80000")

    def test_formula_cells_are_neutralised(self) -> None:
        self.add_crossing(road_name="=SUM(A1:A9) Lane")
        text = exporter.export_crossing_csv(self.store, "crossings")
        self.assertIn("'=SUM(A1:A9) Lane", text)

    def test_snapshot_counts_every_register(self) -> None:
        self.add_crossing()
        self.record()
        snapshot = exporter.crossing_snapshot(self.store)
        counts = snapshot["counts"]
        self.assertIsInstance(counts, dict)
        self.assertEqual(counts["crossings"], 1)  # type: ignore[index]
        self.assertEqual(counts["events"], 1)  # type: ignore[index]
        self.assertEqual(snapshot["schema_version"], 64)

    def test_write_csv_to_path_and_cli(self) -> None:
        self.add_crossing()
        target = Path(self.tmp.name) / "crossings.csv"
        result = exporter.write_crossing_csv(self.store, "crossings", str(target))
        self.assertEqual(result["rows"], 1)
        self.assertIn("LC1", target.read_text(encoding="utf-8"))
        code, payload = self.run_cli(
            "crossing",
            "export-csv",
            "events",
            "--path",
            str(Path(self.tmp.name) / "events.csv"),
        )
        self.assertEqual((code, payload["kind"]), (0, "events"))  # type: ignore[index]
        code, snapshot = self.run_cli("crossing", "snapshot")
        self.assertEqual((code, snapshot["format"]), (0, "railora-crossings"))  # type: ignore[index]

    def test_unknown_csv_kind_refused(self) -> None:
        with self.assert_error("validation_error"):
            exporter.export_crossing_csv(self.store, "signals")


if __name__ == "__main__":
    unittest.main()

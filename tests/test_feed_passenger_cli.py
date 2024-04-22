"""Feed contract, export, publication, staleness and the passenger CLI."""

from __future__ import annotations

import tempfile
import unittest

from railora import (
    feed_contract,
    feed_export,
    interchange,
    observability,
    passenger_notices,
    passenger_reference,
    running,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store


class FeedTests(ServiceTestCase):
    def publish_notice(self) -> passenger_notices.PassengerNotice:
        notice = passenger_notices.create_notice(
            self.store,
            "sam",
            headline="=Delays at Brookfield",
            body="Signal failure.",
            channel="online",
            valid_on=DAY,
            valid_from_min=parse_clock("09:00"),
            valid_to_min=parse_clock("12:00"),
        )
        return passenger_notices.transition_notice(
            self.store, "sam", notice.reference, "published", at_min=parse_clock("09:05")
        )

    def test_export_validates_against_contract(self) -> None:
        self.publish_notice()
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=1,
            event_kind="departure",
            actual_min=parse_clock("09:07"),
            reason="crew",
        )
        exported = feed_export.export_feed(
            self.store, DAY, generated_min=parse_clock("09:10"), kind="full"
        )
        validation = exported["validation"]
        assert isinstance(validation, dict)
        self.assertTrue(validation["valid"], validation)
        self.assertFalse(exported["partial"])
        payload = exported["payload"]
        assert isinstance(payload, dict)
        self.assertEqual(payload["format"], "railora-passenger-feed")
        self.assertGreater(exported["row_count"], 0)  # type: ignore[operator]
        self.assertEqual(len(str(exported["checksum"])), 64)

    def test_contract_refuses_bad_payloads_by_field(self) -> None:
        payload = feed_export.build_feed(self.store, DAY, generated_min=parse_clock("09:10"))
        payload["departures"] = [
            {
                "service": "IC1",
                "date": DAY,
                "station": "ALP",
                "platform": "one",
                "planned_min": 540,
                "expected_min": 550,
                "delay_min": 3,
                "status": "cancelled",
                "basis": "timetable",
                "surprise": True,
            }
        ]
        verdict = feed_contract.validate_feed(payload)
        self.assertFalse(verdict["valid"])
        problems = verdict["problems"]
        assert isinstance(problems, list)
        fields = {problem["field"] for problem in problems}
        self.assertIn("platform", fields)
        self.assertIn("surprise", fields)
        self.assertIn("expected_min", fields)
        self.assertIn("delay_min", fields)

    def test_csv_export_neutralises_formula_cells(self) -> None:
        self.publish_notice()
        exported = feed_export.export_feed(
            self.store,
            DAY,
            generated_min=parse_clock("09:10"),
            kind="notices",
            format="csv",
        )
        content = str(exported["content"])
        self.assertIn("'=Delays at Brookfield", content)
        self.assertTrue(content.startswith("reference,headline"))

    def test_publish_records_and_health_ages(self) -> None:
        published = feed_export.publish_feed(
            self.store, "sam", DAY, generated_min=parse_clock("09:10"), kind="full"
        )
        self.assertEqual(published["status"], "published")
        fresh = feed_export.feed_health(self.store, DAY, at_min=parse_clock("09:20"))
        self.assertEqual(fresh["status"], "ok")
        stale = feed_export.feed_health(self.store, DAY, at_min=parse_clock("10:30"))
        self.assertEqual(stale["status"], "degraded")
        self.assertIn("departures", stale["stale_kinds"])  # type: ignore[operator]
        self.assertTrue(stale["partial"])
        listed = feed_export.list_publications(self.store, on_date=DAY)
        self.assertEqual(len(listed), 1)
        self.assertTrue(listed[0].valid)

    def test_health_without_publication_is_stale_by_absence(self) -> None:
        health = feed_export.feed_health(self.store, DAY, at_min=parse_clock("09:00"))
        self.assertEqual(health["status"], "degraded")
        kinds = health["kinds"]
        assert isinstance(kinds, list)
        self.assertTrue(all(kind["stale"] for kind in kinds))
        self.assertTrue(all(kind["age_min"] is None for kind in kinds))

    def test_interchange_round_trip_carries_running_and_notices(self) -> None:
        self.publish_notice()
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=1,
            event_kind="departure",
            actual_min=parse_clock("09:07"),
            reason="crew",
        )
        payload = interchange.export_network(self.store)
        verdict = interchange.validate_import(payload)
        self.assertTrue(verdict["valid"], verdict)
        counts = verdict["counts"]
        assert isinstance(counts, dict)
        self.assertEqual(counts["running_records"], 1)
        self.assertEqual(counts["passenger_notices"], 1)

    def test_schema_v58_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            upgraded = upgraded_store(tmp, upto=57)
            try:
                self.assertEqual(upgraded.schema_version, 58)
                names = table_names(upgraded)
                for table in (
                    "running_records",
                    "predictions",
                    "passenger_notices",
                    "feed_publications",
                ):
                    self.assertIn(table, names)
            finally:
                upgraded.close()

    def test_health_and_metrics_carry_passenger_signals(self) -> None:
        self.publish_notice()
        running.record_actual(
            self.store,
            "sam",
            "IC1",
            DAY,
            stop_seq=1,
            event_kind="departure",
            actual_min=parse_clock("09:07"),
            reason="crew",
        )
        health = observability.health(self.store, on_date=DAY)
        warnings = health["warnings"]
        assert isinstance(warnings, dict)
        self.assertEqual(warnings["published_passenger_notices_on_day"], 1)
        self.assertIn("live_disruptions_without_passenger_notice", warnings)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_passenger_notices_by_status", metrics)
        self.assertIn("railora_running_records_by_reason", metrics)

    def test_reference_serving(self) -> None:
        self.assertIn("recording_actuals", passenger_reference.handbook_topics())
        entry = passenger_reference.handbook_entry("boards")
        self.assertIn("command", entry)
        self.assertIn("stale", passenger_reference.glossary_terms())
        standards = passenger_reference.standards()
        entries = standards["entries"]
        assert isinstance(entries, list)
        self.assertTrue(any(entry["key"] == "feed_staleness" for entry in entries))
        found = passenger_reference.glossary_search("stale")
        self.assertGreaterEqual(found["match_count"], 1)  # type: ignore[operator]


class PassengerCliTests(ServiceTestCase):
    def test_cli_round_trip(self) -> None:
        recorded = self.cli_ok(
            "passenger",
            "record",
            "IC1",
            DAY,
            "--seq",
            "1",
            "--event",
            "departure",
            "--actual",
            "09:07",
            "--reason",
            "crew",
        )
        self.assertEqual(recorded["delay_min"], 7)
        predicted = self.run_cli("passenger", "predict", "IC1", DAY, "--issued", "09:08")
        self.assertEqual(predicted[0], 0)
        board = self.cli_ok("passenger", "board", "BRK", DAY, "--at", "09:00")
        rows = board["rows"]
        assert isinstance(rows, list)
        self.assertEqual(rows[0]["expected"], "09:24")
        notice = self.cli_ok(
            "passenger",
            "notice-create",
            "--headline",
            "Delays",
            "--body",
            "Crew shortage",
            "--channel",
            "online",
            "--on",
            DAY,
            "--from",
            "09:00",
            "--to",
            "12:00",
        )
        published = self.cli_ok(
            "passenger", "notice-publish", str(notice["reference"]), "--at", "09:09"
        )
        self.assertEqual(published["status"], "published")
        feed = self.cli_ok(
            "passenger", "feed-publish", DAY, "--generated", "09:10", "--kind", "full"
        )
        self.assertEqual(feed["status"], "published")
        health = self.cli_ok("passenger", "feed-health", DAY, "--at", "09:15")
        self.assertEqual(health["status"], "ok")
        coverage = self.cli_ok("passenger", "coverage", DAY)
        self.assertIn("covered", coverage)
        handbook = self.cli_ok("passenger", "handbook", "--topic", "boards")
        self.assertEqual(handbook["topic"], "boards")
        delay = self.cli_ok("passenger", "delay-report", "--from", DAY, "--to", DAY)
        self.assertEqual(delay["records"], 1)
        accuracy = self.cli_ok("passenger", "accuracy", "--from", DAY, "--to", DAY)
        self.assertIn("mean_absolute_error_min", accuracy)


if __name__ == "__main__":
    unittest.main()

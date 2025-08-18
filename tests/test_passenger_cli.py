"""Passenger dispatch: running records, predictions, notices, board.

Feed suites judge publication; this suite judges the operational
leaves an operator drives during the day -- recording an actual,
predicting from it, raising a notice, reading the board back.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase


class PassengerCliTests(ServiceTestCase):
    def record_departure(self) -> dict[str, object]:
        return self.cli_ok(
            "passenger",
            "record",
            "IC1",
            DAY,
            "--seq",
            "1",
            "--event",
            "departure",
            "--actual",
            "09:04",
        )

    def test_record_and_records_filter(self) -> None:
        recorded = self.record_departure()
        self.assertEqual(recorded["delay_min"], 4)
        self.assertEqual(recorded["station"], "ALP")
        listed = self.cli_list("passenger", "records", "--service", "IC1", "--on", DAY)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["reference"], recorded["reference"])

    def test_running_pairs_planned_with_actual(self) -> None:
        self.record_departure()
        running = self.cli_ok("passenger", "running", "IC1", DAY)
        events = running["events"]
        assert isinstance(events, list)
        departure = events[0]
        assert isinstance(departure, dict)
        self.assertEqual(departure["planned"], "09:00")
        self.assertEqual(departure["actual"], "09:04")
        self.assertEqual(departure["delay_min"], 4)

    def test_prediction_carries_the_delay_forward(self) -> None:
        self.record_departure()
        predicted = self.cli_list("passenger", "predict", "IC1", DAY, "--issued", "09:05")
        self.assertTrue(predicted)
        self.assertEqual(predicted[0]["delay_min"], 4)
        listed = self.cli_list("passenger", "predictions", "--service", "IC1", "--on", DAY)
        self.assertEqual(len(listed), len(predicted))

    def test_notice_create_publish_and_list(self) -> None:
        created = self.cli_ok(
            "passenger",
            "notice-create",
            "--headline",
            "Delays at Alpine",
            "--body",
            "Signal checks in progress",
            "--channel",
            "display",
            "--on",
            DAY,
            "--from",
            "09:00",
            "--to",
            "12:00",
            "--station",
            "ALP",
        )
        reference = str(created["reference"])
        published = self.cli_ok("passenger", "notice-publish", reference, "--at", "09:06")
        self.assertEqual(published["status"], "published")
        listed = self.cli_list("passenger", "notices", "--on", DAY, "--station", "ALP")
        self.assertEqual([notice["reference"] for notice in listed], [reference])

    def test_board_shows_the_delayed_departure(self) -> None:
        self.record_departure()
        board = self.cli_ok("passenger", "board", "ALP", DAY, "--at", "08:30")
        rows = board["rows"]
        assert isinstance(rows, list)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        assert isinstance(row, dict)
        self.assertEqual(row["destination"], "CRD")
        self.assertEqual(row["delay_min"], 4)


if __name__ == "__main__":
    unittest.main()

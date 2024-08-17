"""Departure boards, alterations feed and passenger notice lifecycle."""

from __future__ import annotations

import unittest

from railora import (
    departure_boards,
    passenger_notices,
    scheduling,
    timetable,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class BoardTests(ServiceTestCase):
    def board(self, station: str = "ALP", **kwargs: object) -> dict[str, object]:
        request = departure_boards.BoardRequest(
            station,
            DAY,
            at_min=parse_clock("08:30"),
            **kwargs,  # type: ignore[arg-type]
        )
        return departure_boards.board(self.store, request)

    def rows(self, station: str = "ALP", **kwargs: object) -> list[dict[str, object]]:
        rows = self.board(station, **kwargs)["rows"]
        assert isinstance(rows, list)
        return rows

    def test_board_shows_plan_and_destination(self) -> None:
        board = self.board()
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["service"], "IC1")
        self.assertEqual(rows[0]["planned"], "09:00")
        self.assertEqual(rows[0]["expected"], "09:00")
        self.assertEqual(rows[0]["status"], "on_time")
        self.assertEqual(rows[0]["destination"], "CRD")
        self.assertFalse(board["truncated"])

    def test_board_uses_prediction_then_actual(self) -> None:
        self.issue_prediction(1, "departure", "09:10", "08:40")
        rows = self.rows()
        self.assertEqual(rows[0]["expected"], "09:10")
        self.assertEqual(rows[0]["status"], "delayed")
        self.assertEqual(rows[0]["basis"], "prediction:manual")
        self.record_actual(1, "departure", "09:11", reason="crew")
        rows = self.rows()
        self.assertEqual(rows[0]["status"], "departed")
        self.assertEqual(rows[0]["actual"], "09:11")

    def test_board_platform_filter_and_arrivals(self) -> None:
        self.assertEqual(self.board(platform=2)["row_count"], 0)
        rows = self.rows("CRD", kind="arrivals")
        self.assertEqual(rows[0]["planned"], "09:30")
        self.assertEqual(rows[0]["origin"], "ALP")

    def test_cancelled_service_stays_on_board(self) -> None:
        scheduling.transition_service(self.store, "sam", "IC1", DAY, "cancelled")
        rows = self.rows()
        self.assertEqual(rows[0]["status"], "cancelled")

    def test_short_turn_changes_destination(self) -> None:
        disruption = self.declare_disruption(
            "track_defect", "major", "Track defect", "BRK"
        )
        self.add_alteration(disruption, "short_turn", at_station="BRK")
        rows = self.rows()
        self.assertEqual(rows[0]["destination"], "BRK")
        self.assertEqual(rows[0]["status"], "short_turn")

    def test_alterations_feed_includes_plain_cancellations(self) -> None:
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(
            self.store, "sam", "IC2", DAY, "ALP", departure_min=parse_clock("10:00")
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "BRK",
            arrival_min=parse_clock("10:15"),
            platform=1,
        )
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "cancelled")
        feed = departure_boards.alterations_feed(self.store, DAY)
        self.assertEqual(feed["entry_count"], 1)
        self.assertEqual(feed["cancellations"], 1)
        self.assertEqual(feed["without_notice"], 1)
        self.assertTrue(feed["partial"])


class NoticeTests(ServiceTestCase):
    def draft(self, **kwargs: object) -> passenger_notices.PassengerNotice:
        defaults: dict[str, object] = {
            "headline": "Delays at Brookfield",
            "body": "Signal failure; trains may be delayed.",
            "channel": "station",
            "station_code": "BRK",
            "valid_on": DAY,
            "valid_from_min": parse_clock("09:00"),
            "valid_to_min": parse_clock("12:00"),
            "severity": "warning",
        }
        return passenger_notices.create_notice(
            self.store,
            "sam",
            passenger_notices.NoticeDraft(**{**defaults, **kwargs}),  # type: ignore[arg-type]
        )

    def transition(
        self,
        notice: passenger_notices.PassengerNotice,
        target: str,
        clock: str,
        **kwargs: object,
    ) -> passenger_notices.PassengerNotice:
        return passenger_notices.transition_notice(
            self.store,
            "sam",
            notice.reference,
            target,
            at_min=parse_clock(clock),
            **kwargs,  # type: ignore[arg-type]
        )

    def test_lifecycle_draft_publish_expire(self) -> None:
        notice = self.draft()
        self.assertEqual(notice.status, "draft")
        published = self.transition(notice, "published", "09:05")
        self.assertEqual(published.published_by, "sam")
        live = passenger_notices.live_notices(
            self.store, DAY, at_min=parse_clock("10:00"), station_code="BRK"
        )
        self.assertEqual([item.reference for item in live], [notice.reference])
        expired = self.transition(notice, "expired", "12:00", reason="signals restored")
        self.assertEqual(expired.status, "expired")
        self.assertEqual(expired.close_reason, "signals restored")
        self.assertEqual(
            passenger_notices.live_notices(
                self.store, DAY, at_min=parse_clock("10:00")
            ),
            [],
        )

    def test_station_channel_requires_station(self) -> None:
        with self.assert_error("notice_station_required"):
            self.draft(station_code=None)

    def test_service_link_needs_code_and_date(self) -> None:
        with self.assert_error("notice_service_link"):
            self.draft(service_code="IC1")

    def test_publish_after_validity_is_refused(self) -> None:
        notice = self.draft()
        with self.assert_error("notice_validity_passed"):
            self.transition(notice, "published", "12:30")

    def test_withdraw_draft_and_illegal_transition(self) -> None:
        notice = self.draft()
        withdrawn = self.transition(notice, "withdrawn", "08:50")
        self.assertEqual(withdrawn.status, "withdrawn")
        self.assertIsNone(withdrawn.published_by)
        with self.assertRaises(Exception) as caught:
            self.transition(notice, "published", "09:05")
        self.assertIn("withdrawn", str(caught.exception))

    def test_coverage_names_silent_disruption_and_service(self) -> None:
        disruption = self.declare_disruption("weather", "severe", "Storm", "BRK")
        self.add_alteration(disruption, "retime", delay_min=15)
        report = passenger_notices.coverage_report(self.store, DAY)
        self.assertEqual(report["silent_disruption_count"], 1)
        self.assertEqual(report["silent_service_count"], 1)
        self.assertFalse(report["covered"])
        notice = self.draft(disruption_reference=disruption.reference)
        self.transition(notice, "published", "09:05")
        covered = passenger_notices.coverage_report(self.store, DAY)
        self.assertTrue(covered["covered"])
        self.assertEqual(covered["published_notices"], 1)

    def test_live_notices_scope_by_station(self) -> None:
        station_notice = self.draft()
        network_notice = self.draft(
            headline="Network update", channel="online", station_code=None
        )
        for notice in (station_notice, network_notice):
            self.transition(notice, "published", "09:05")
        at_alp = passenger_notices.live_notices(
            self.store, DAY, at_min=parse_clock("10:00"), station_code="ALP"
        )
        self.assertEqual(
            [item.reference for item in at_alp], [network_notice.reference]
        )
        everywhere = passenger_notices.live_notices(
            self.store, DAY, at_min=parse_clock("10:00")
        )
        self.assertEqual(len(everywhere), 2)


if __name__ == "__main__":
    unittest.main()

"""list_services filters are judged in SQL, not by loading everything."""

from __future__ import annotations

import unittest

from railora_fixtures import RailoraTestCase

from railora import network, timetable
from railora.errors import ValidationError


class ServiceFilterTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        network.add_station(self.store, "sam", "ALP", "Alpine", platforms=4)
        for code, day in (
            ("IC1", "2026-12-24"),
            ("IC1", "2026-12-25"),
            ("IC2", "2026-12-25"),
            ("IC2", "2026-12-27"),
        ):
            timetable.create_service(self.store, "sam", code, day)

    def codes(self, **filters: object) -> list[tuple[str, str]]:
        return [
            (service.code, service.service_date)
            for service in timetable.list_services(self.store, **filters)  # type: ignore[arg-type]
        ]

    def test_code_and_range_filter(self) -> None:
        self.assertEqual(
            self.codes(code="IC1", from_date="2026-12-25", to_date="2026-12-31"),
            [("IC1", "2026-12-25")],
        )

    def test_status_set_filter(self) -> None:
        self.assertEqual(len(self.codes(statuses=("draft", "published"))), 4)
        self.assertEqual(self.codes(statuses=("published",)), [])

    def test_unknown_status_in_set_is_refused(self) -> None:
        with self.assertRaises(ValidationError):
            timetable.list_services(self.store, statuses=("bogus",))

    def test_unfiltered_listing_is_unchanged(self) -> None:
        self.assertEqual(len(self.codes()), 4)


if __name__ == "__main__":
    unittest.main()

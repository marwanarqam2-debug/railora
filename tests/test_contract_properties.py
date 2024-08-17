"""Seeded property checks over the round's contract judgements.

Fingerprint invariance, cent-exact splitting and board ordering
are stated as examples elsewhere; here they are judged over many
seeded shapes so a special case cannot hide behind the example
that happened to be written down.
"""

from __future__ import annotations

import random
import unittest

from railora import reports, station_gateline
from railora.errors import ConflictError
from railora.interchange_contract import payload_fingerprint
from railora.reference_table import standards_table
from railora.revenue_allocation import split_cents
from railora_fixtures import DAY, ServiceTestCase, build_service


class FingerprintPropertyTests(unittest.TestCase):
    def test_key_order_never_changes_the_fingerprint(self) -> None:
        rng = random.Random(20261226)
        for _ in range(50):
            payload = {
                f"field_{index}": rng.choice([index, f"value-{index}", True, None])
                for index in range(rng.randint(1, 12))
            }
            items = list(payload.items())
            rng.shuffle(items)
            self.assertEqual(
                payload_fingerprint(payload), payload_fingerprint(dict(items))
            )

    def test_any_value_change_changes_the_fingerprint(self) -> None:
        rng = random.Random(7)
        for _ in range(50):
            payload = {"stations": [{"code": "ALP", "platforms": rng.randint(1, 9)}]}
            changed = {
                "stations": [
                    {
                        "code": "ALP",
                        "platforms": payload["stations"][0]["platforms"] + 1,
                    }
                ]
            }
            self.assertNotEqual(
                payload_fingerprint(payload), payload_fingerprint(changed)
            )


class SplitCentsPropertyTests(unittest.TestCase):
    def test_lines_always_sum_to_the_total(self) -> None:
        rng = random.Random(99)
        for _ in range(200):
            shares = [rng.randint(0, 10000) for _ in range(rng.randint(1, 6))]
            total_share = sum(shares) or 1
            normalised = [
                (f"OP{index}", share * 10000 // total_share)
                for index, share in enumerate(shares)
            ]
            total = rng.randint(-100000, 100000)
            lines = split_cents(total, normalised)
            self.assertEqual(sum(amount for _code, _share, amount in lines), total)
            self.assertEqual(
                [code for code, _s, _a in lines], [code for code, _s in normalised]
            )


class DepartureBoardPropertyTests(ServiceTestCase):
    def test_board_is_time_ordered_and_capped_at_any_limit(self) -> None:
        rng = random.Random(4242)
        departures = sorted(rng.sample(range(360, 1200, 15), 8))
        for index, minute in enumerate(departures):
            build_service(
                self.store,
                f"S{index}",
                dep=f"{minute // 60:02d}:{minute % 60:02d}",
                publish=True,
            )
        board = reports.departure_board(self.store, "ALP", DAY, limit=100)
        shown = [row for row in board if "service" in row]
        self.assertEqual(
            [row["departure"] for row in shown],
            sorted(row["departure"] for row in shown),
        )
        for limit in (1, 3, 8):
            capped = reports.departure_board(self.store, "ALP", DAY, limit=limit)
            entries = [row for row in capped if "service" in row]
            self.assertEqual(len(entries), min(limit, len(shown)))
            self.assertEqual(
                bool(capped and capped[-1].get("truncated")), limit < len(shown)
            )


class OverlapBoundaryTests(ServiceTestCase):
    """Adjacent windows share an endpoint, not a minute: no clash."""

    def count(self, starts: int, ends: int) -> object:
        return station_gateline.record_gateline_count(
            self.store,
            "sam",
            "ALP",
            "GATE1",
            counted_on=DAY,
            starts_min=starts,
            ends_min=ends,
            entries=10,
            exits=5,
        )

    def test_adjacent_windows_do_not_clash_but_overlapping_do(self) -> None:
        self.count(480, 540)
        self.count(540, 600)
        self.count(420, 480)
        for starts, ends in ((479, 481), (539, 541), (500, 520), (400, 700)):
            with self.assertRaises(ConflictError):
                self.count(starts, ends)


class StandardsTableTests(unittest.TestCase):
    def test_tuple_spec_derives_the_served_shape(self) -> None:
        table = standards_table(
            {
                "cap": ("maximum discount", 2500, "basis points", "floor binds below"),
                "shelf": ("handbook topics", 240, "topics", "served from constants"),
            }
        )
        self.assertEqual(
            table["cap"],
            {
                "standard": "maximum discount",
                "value": 2500,
                "unit": "basis points",
                "note": "floor binds below",
            },
        )
        self.assertEqual(table["shelf"]["value"], 240)


if __name__ == "__main__":
    unittest.main()

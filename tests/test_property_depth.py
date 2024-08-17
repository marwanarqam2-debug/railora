"""Property-based depth: invariants over generated inputs, seeded.

Example tests pin known cases; these state the rules every input
must obey -- parser/formatter round-trips, half-up money shares,
allocation splits summing to the cent, CSV formula neutralising,
and import validation answering a verdict for any payload shape
instead of raising. Generators are seeded ``random.Random``
streams, so a failure reproduces exactly; no new dependency.
"""

from __future__ import annotations

import contextlib
import copy
import random
import string
import unittest
from datetime import date, timedelta
from typing import Any

from railora import interchange, revenue, values
from railora.errors import RailoraError
from railora.interchange_files import csv_safe
from railora.revenue_allocation import split_cents

SEED = 20221226


class ParserRoundTripTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rng = random.Random(SEED)

    def test_money_round_trips_exactly(self) -> None:
        for _ in range(2000):
            cents = self.rng.randrange(-10_000_000, 10_000_001)
            self.assertEqual(
                values.parse_money_cents(values.format_money(cents)), cents
            )

    def test_milli_round_trips_exactly(self) -> None:
        for _ in range(2000):
            milli = self.rng.randrange(0, 10_000_001)
            self.assertEqual(values.parse_milli(values.format_milli(milli)), milli)

    def test_clock_round_trips_within_the_day(self) -> None:
        for minutes in range(0, 1440, 7):
            self.assertEqual(values.parse_clock(values.format_clock(minutes)), minutes)

    def test_date_round_trips_and_next_day_advances(self) -> None:
        start = date(2020, 1, 1)
        for _ in range(1000):
            day = start + timedelta(days=self.rng.randrange(0, 3650))
            self.assertEqual(values.parse_date(day.isoformat()), day)
            self.assertEqual(
                values.next_day(day.isoformat()), (day + timedelta(1)).isoformat()
            )

    def test_codes_normalise_to_their_canonical_form(self) -> None:
        for _ in range(1000):
            length = self.rng.randrange(2, 13)
            code = self.rng.choice(string.ascii_uppercase) + "".join(
                self.rng.choice(string.ascii_uppercase + string.digits + "-")
                for _ in range(length - 1)
            )
            self.assertEqual(values.require_code(code.lower()), code)
            self.assertEqual(values.require_code(f"  {code}  "), code)

    def test_mutated_valid_inputs_only_raise_typed_errors(self) -> None:
        valid = ["12.50", "0.01", "23:59", "2027-02-28", "ALP-1", "12.500"]
        parsers = (
            values.parse_money_cents,
            values.parse_clock,
            values.parse_date,
            values.require_code,
            values.parse_milli,
        )
        alphabet = string.printable
        for _ in range(3000):
            text = list(self.rng.choice(valid))
            for _ in range(self.rng.randrange(1, 4)):
                if text and self.rng.random() < 0.5:
                    text[self.rng.randrange(len(text))] = self.rng.choice(alphabet)
                else:
                    text.insert(
                        self.rng.randrange(len(text) + 1), self.rng.choice(alphabet)
                    )
            mutated = "".join(text)
            for parser in parsers:
                with contextlib.suppress(RailoraError):
                    parser(mutated)


class MoneyInvariantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rng = random.Random(SEED + 1)

    def test_share_is_bounded_and_monotonic_in_share(self) -> None:
        for _ in range(1000):
            amount = self.rng.randrange(0, 1_000_001)
            shares = sorted(self.rng.randrange(0, 10001) for _ in range(5))
            results = [revenue.share_cents(amount, share) for share in shares]
            self.assertEqual(results, sorted(results))
            for result in results:
                self.assertGreaterEqual(result, 0)
                self.assertLessEqual(result, amount)

    def test_adjustment_identity_and_half_up(self) -> None:
        for _ in range(1000):
            amount = self.rng.randrange(-1_000_000, 1_000_001)
            self.assertEqual(revenue.adjusted_cents(amount, 0), amount)
            self.assertEqual(revenue.share_cents(amount, 10000), amount)
            self.assertEqual(revenue.share_cents(amount, 0), 0)
        # Half-up at the cent, both signs stated once.
        self.assertEqual(revenue.share_cents(101, 5000), 51)
        self.assertEqual(revenue.share_cents(-101, 5000), -51)

    def test_split_sums_to_total_and_stays_near_shares(self) -> None:
        for _ in range(1000):
            total = self.rng.randrange(0, 1_000_001)
            count = self.rng.randrange(1, 8)
            cuts = sorted(self.rng.randrange(0, 10001) for _ in range(count - 1))
            bounds = [0, *cuts, 10000]
            shares = [
                (f"OP{index}", bounds[index + 1] - bounds[index])
                for index in range(count)
            ]
            lines = split_cents(total, shares)
            self.assertEqual(sum(amount for _code, _share, amount in lines), total)
            for _code, share, amount in lines:
                exact = total * share / 10000
                self.assertLessEqual(abs(amount - exact), count)


class ImportAndCsvInvariantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rng = random.Random(SEED + 2)

    def test_csv_safe_neutralises_formula_starts_only(self) -> None:
        for _ in range(2000):
            text = "".join(
                self.rng.choice(string.printable[:80])
                for _ in range(self.rng.randrange(0, 12))
            )
            safe = csv_safe(text)
            if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
                self.assertEqual(safe, "'" + text)
            else:
                self.assertEqual(safe, text)
        for value in (0, 42, None, True, 3.5):
            self.assertEqual(csv_safe(value), value)

    def random_payload(self, depth: int = 0) -> Any:
        choices = (
            ["none", "bool", "int", "text", "list", "dict"]
            if depth < 3
            else ["int", "text"]
        )
        kind = self.rng.choice(choices)
        if kind == "none":
            return None
        if kind == "bool":
            return self.rng.random() < 0.5
        if kind == "int":
            return self.rng.randrange(-1000, 1000)
        if kind == "text":
            return "".join(self.rng.choice(string.ascii_letters) for _ in range(6))
        if kind == "list":
            return [
                self.random_payload(depth + 1) for _ in range(self.rng.randrange(4))
            ]
        keys = ["format", "version", "stations", "fares", "bogus", "code"]
        return {
            self.rng.choice(keys): self.random_payload(depth + 1)
            for _ in range(self.rng.randrange(5))
        }

    def test_validate_import_always_answers_a_verdict(self) -> None:
        for _ in range(500):
            payload = self.random_payload()
            verdict = interchange.validate_import(payload)
            self.assertIn("valid", verdict)
            self.assertIn("problem_count", verdict)
            self.assertEqual(verdict["valid"], verdict["problem_count"] == 0)

    def test_validate_import_mutations_of_a_valid_payload(self) -> None:
        valid: dict[str, Any] = {"format": "railora-export", "version": 1}
        self.assertTrue(interchange.validate_import(copy.deepcopy(valid))["valid"])
        for _ in range(500):
            payload = copy.deepcopy(valid)
            mutation = self.rng.randrange(4)
            if mutation == 0:
                payload["version"] = self.random_payload()
            elif mutation == 1:
                payload["format"] = self.random_payload()
            elif mutation == 2:
                payload[self.rng.choice(["stations", "fares", "bogus"])] = (
                    self.random_payload()
                )
            else:
                payload.pop(self.rng.choice(list(payload)), None)
            verdict = interchange.validate_import(payload)
            self.assertEqual(verdict["valid"], verdict["problem_count"] == 0)


if __name__ == "__main__":
    unittest.main()

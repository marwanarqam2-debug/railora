"""Seeded fuzz: parsers and CLI never traceback on hostile input."""

from __future__ import annotations

import contextlib
import io
import random
import string
import tempfile
import unittest
from pathlib import Path

from railora.cli import main
from railora.errors import RailoraError
from railora.values import (
    parse_clock,
    parse_date,
    parse_money_cents,
    percent_of,
    require_code,
)


class FuzzTests(unittest.TestCase):
    def test_value_parsers_only_raise_typed_errors(self) -> None:
        rng = random.Random(20261223)
        alphabet = string.printable
        parsers = (parse_money_cents, parse_clock, parse_date, require_code)
        for _ in range(2000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 20)))
            for parser in parsers:
                with contextlib.suppress(RailoraError):
                    parser(text)

    def test_percent_of_bounds(self) -> None:
        rng = random.Random(7)
        for _ in range(1000):
            cents = rng.randrange(-100000, 100000)
            percent = rng.randrange(0, 1001)
            result = percent_of(cents, percent)
            self.assertLessEqual(abs(result), abs(cents) * 10 + 1)

    def test_cli_never_tracebacks_on_random_arguments(self) -> None:
        rng = random.Random(99)
        words = [
            "station",
            "add",
            "ALP",
            "--platforms",
            "x",
            "service",
            "list",
            "--json",
            "route",
            "ZZZ",
            "ticket",
            "sell",
            "2026-13-40",
            "",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "fuzz.db")
            for _ in range(200):
                argv = [rng.choice(words) for _ in range(rng.randrange(1, 6))]
                out, err = io.StringIO(), io.StringIO()
                try:
                    code = main(["--db", db, *argv], out=out, err=err)
                except SystemExit as exc:  # argparse usage errors are allowed
                    code = int(exc.code or 0)
                self.assertIn(code, (0, 1, 2))
                self.assertNotIn("Traceback", err.getvalue())


if __name__ == "__main__":
    unittest.main()

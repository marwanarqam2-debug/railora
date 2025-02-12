"""Integrity violations surface as typed conflicts, never tracebacks."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from railora import cli
from railora.errors import ConflictError, IntegrityConflictError
from railora.store import Store

INSERT = (
    "INSERT INTO stations(code, name, platforms, zone, step_free, created_by, "
    "created_at) VALUES ('ALP', 'Alpine', 4, 1, 1, 'sam', '2026-01-01T00:00:00+00:00')"
)


class IntegrityErrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "network.db"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_duplicate_unique_key_is_a_typed_conflict(self) -> None:
        with Store(self.db) as store, store.transaction():
            store.execute(INSERT)
            with self.assertRaises(IntegrityConflictError) as caught:
                store.execute(INSERT)
        self.assertIsInstance(caught.exception, ConflictError)
        self.assertEqual(caught.exception.code, "integrity_conflict")
        self.assertEqual(caught.exception.exit_status, 1)

    def test_check_violation_is_a_typed_conflict(self) -> None:
        with (
            Store(self.db) as store,
            store.transaction(),
            self.assertRaises(IntegrityConflictError),
        ):
            store.execute(INSERT.replace(", 4, 1,", ", -1, 1,"))

    def test_cli_answers_exit_1_not_a_traceback(self) -> None:
        import io

        out, err = io.StringIO(), io.StringIO()
        args = ["--db", str(self.db), "--actor", "sam"]
        self.assertEqual(
            cli.main(
                [*args, "station", "add", "ALP", "Alpine", "--platforms", "4"], out=out, err=err
            ),
            0,
        )
        # A second identical station is a domain conflict either way;
        # the contract is a coded error line and exit 1.
        status = cli.main(
            [*args, "station", "add", "ALP", "Alpine", "--platforms", "4"], out=out, err=err
        )
        self.assertEqual(status, 1)
        self.assertIn("error[", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


if __name__ == "__main__":
    unittest.main()

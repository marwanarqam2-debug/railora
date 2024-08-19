"""Integrity violations surface as typed conflicts, never tracebacks."""

from __future__ import annotations

import io
import unittest
from pathlib import Path

from railora_fixtures import RailoraTestCase

from railora import cli
from railora.errors import ConflictError, IntegrityConflictError

INSERT = (
    "INSERT INTO stations(code, name, platforms, zone, step_free, created_by, "
    "created_at) VALUES ('ALP', 'Alpine', 4, 1, 1, 'sam', '2026-01-01T00:00:00+00:00')"
)


class IntegrityErrorTests(RailoraTestCase):
    def test_duplicate_unique_key_is_a_typed_conflict(self) -> None:
        with self.store.transaction():
            self.store.execute(INSERT)
            with self.assertRaises(IntegrityConflictError) as caught:
                self.store.execute(INSERT)
        self.assertIsInstance(caught.exception, ConflictError)
        self.assertEqual(caught.exception.code, "integrity_conflict")
        self.assertEqual(caught.exception.exit_status, 1)

    def test_check_violation_is_a_typed_conflict(self) -> None:
        with self.store.transaction(), self.assertRaises(IntegrityConflictError):
            self.store.execute(INSERT.replace(", 4, 1,", ", -1, 1,"))

    def test_cli_answers_exit_1_not_a_traceback(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        db = str(Path(self.tmp.name) / "cli.db")
        argv = ["--db", db, "--actor", "sam", "station", "add", "ALP", "Alpine"]
        self.assertEqual(cli.main([*argv, "--platforms", "4"], out=out, err=err), 0)
        status = cli.main([*argv, "--platforms", "4"], out=out, err=err)
        self.assertEqual(status, 1)
        self.assertIn("error[", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


if __name__ == "__main__":
    unittest.main()

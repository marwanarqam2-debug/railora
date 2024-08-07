"""Store behaviour: migrations, transactions, audit, permissions."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

from railora.errors import StorageError, ValidationError
from railora.store import MIGRATIONS, Store


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "network.db"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @pytest.mark.xfail(
        sys.platform == "win32",
        reason="POSIX file permissions not enforced on Windows",
        strict=False,
    )
    def test_fresh_database_is_migrated_and_owner_only(self) -> None:
        with Store(self.db) as store:
            self.assertEqual(store.schema_version, len(MIGRATIONS))
            self.assertEqual(store.integrity_check(), "ok")
        mode = stat.S_IMODE(os.stat(self.db).st_mode)
        self.assertEqual(mode, 0o600)

    def test_reopening_keeps_data_and_version(self) -> None:
        with Store(self.db) as store, store.transaction():
            store.execute(
                "INSERT INTO stations(code, name, platforms, zone, step_free, created_by, "
                "created_at) VALUES ('ALP', 'Alpine', 4, 1, 1, 'sam', '2026-01-01T00:00:00+00:00')"
            )
        with Store(self.db) as store:
            row = store.fetchone("SELECT name FROM stations WHERE code = 'ALP'")
            self.assertIsNotNone(row)
            assert row is not None
            self.assertEqual(row["name"], "Alpine")

    def test_failed_transaction_rolls_back_everything(self) -> None:
        with Store(self.db) as store:
            with self.assertRaises(RuntimeError), store.transaction():
                store.execute(
                    "INSERT INTO stations(code, name, platforms, zone, created_by, created_at) "
                    "VALUES ('ALP', 'Alpine', 4, 1, 'sam', '2026-01-01T00:00:00+00:00')"
                )
                store.audit("sam", "station.add", "station", "ALP")
                raise RuntimeError("crash mid-operation")
            self.assertIsNone(store.fetchone("SELECT code FROM stations"))
            self.assertEqual(store.audit_entries(), [])

    def test_nested_transaction_joins_outer(self) -> None:
        with Store(self.db) as store:
            with self.assertRaises(RuntimeError), store.transaction():
                with store.transaction():
                    store.audit("sam", "station.add", "station", "ALP")
                raise RuntimeError("outer fails after inner succeeded")
            self.assertEqual(store.audit_entries(), [])

    def test_audit_requires_a_transaction(self) -> None:
        with Store(self.db) as store, self.assertRaises(StorageError):
            store.audit("sam", "station.add", "station", "ALP")

    def test_savepoint_rolls_back_one_row_only(self) -> None:
        with Store(self.db) as store, store.transaction():
            store.audit("sam", "a", "station", "ALP")
            with self.assertRaises(RuntimeError), store.savepoint("row1"):
                store.audit("sam", "b", "station", "BRK")
                raise RuntimeError("bad row")
            store.audit("sam", "c", "station", "CRD")
            actions = [entry["action"] for entry in store.audit_entries()]
            self.assertEqual(actions, ["c", "a"])

    @pytest.mark.xfail(
        sys.platform == "win32",
        reason="POSIX file permissions not enforced on Windows",
        strict=False,
    )
    def test_newer_schema_is_refused(self) -> None:
        with Store(self.db) as store:
            store.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 5}")
        with self.assertRaises(StorageError):
            Store(self.db)

    def test_audit_entries_are_newest_first_and_filterable(self) -> None:
        with Store(self.db) as store:
            with store.transaction():
                store.audit("sam", "station.add", "station", "ALP")
                store.audit("sam", "service.create", "service", "IC1")
                store.audit("vic", "station.add", "station", "BRK")
            actions = [entry["action"] for entry in store.audit_entries()]
            self.assertEqual(actions, ["station.add", "service.create", "station.add"])
            stations = store.audit_entries(entity="station", limit=1)
            self.assertEqual([entry["entity_id"] for entry in stations], ["BRK"])
            with self.assertRaises(ValidationError):
                store.audit_entries(limit=0)

    def test_unopenable_path_is_a_storage_error(self) -> None:
        with self.assertRaises(StorageError):
            Store(Path(self.tmp.name) / "missing-dir" / "network.db")


if __name__ == "__main__":
    unittest.main()

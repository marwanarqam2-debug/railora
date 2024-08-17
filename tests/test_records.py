"""Generic record mapping: bool conversion, overrides, renames, drops."""

from __future__ import annotations

import sqlite3
import unittest
from dataclasses import dataclass

from railora import records
from railora.errors import StorageError


@dataclass(frozen=True)
class Widget:
    id: int
    code: str
    active: bool
    tags: tuple[str, ...] = ()


class RecordTests(unittest.TestCase):
    def row(self) -> sqlite3.Row:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT 7 AS id, 'W1' AS code, 1 AS active").fetchone()

    def test_from_row_converts_bools_and_applies_overrides(self) -> None:
        widget = records.from_row(Widget, self.row(), tags=("a", "b"))
        self.assertEqual(widget, Widget(id=7, code="W1", active=True, tags=("a", "b")))
        overridden = records.from_row(Widget, self.row(), code="W2")
        self.assertEqual(overridden.code, "W2")

    def test_to_dict_rename_drop_extra_and_tuples(self) -> None:
        widget = Widget(id=7, code="W1", active=False, tags=("x",))
        result = records.to_dict(
            widget, rename={"code": "label"}, drop=("id",), extra={"extra": 1}
        )
        self.assertEqual(
            result, {"label": "W1", "active": False, "tags": ["x"], "extra": 1}
        )

    def test_dict_factory_presents_fields_and_ints(self) -> None:
        factory = records.dict_factory("id", "code", int_fields=("id",))
        self.assertEqual(factory(self.row()), {"id": 7, "code": "W1"})

    def test_as_int_extracts_or_raises_storage_error(self) -> None:
        self.assertEqual(records.as_int(3), 3)
        for bad in (True, "3", 3.0, None):
            with self.assertRaises(StorageError):
                records.as_int(bad)


if __name__ == "__main__":
    unittest.main()

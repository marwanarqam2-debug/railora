"""Generic record mapping: bool conversion, overrides, renames, drops."""

from __future__ import annotations

import sqlite3
import unittest
from dataclasses import dataclass

from railora import records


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


if __name__ == "__main__":
    unittest.main()

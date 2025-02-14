"""Re-import idempotency: identical rows skip, changed rows conflict."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from railora import interchange
from railora.store import Store


def station(code: str, platforms: int = 4) -> dict[str, object]:
    return {"code": code, "name": code.title(), "platforms": platforms}


class ImportIdempotencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "network.db"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_reimport_of_many_rows_skips_every_row(self) -> None:
        payload = {
            "format": "railora-export",
            "version": 1,
            "stations": [station(f"S{i:03d}") for i in range(60)],
        }
        with Store(self.db) as store:
            first = interchange.import_network(store, "sam", payload)
            second = interchange.import_network(store, "sam", payload)
        self.assertEqual(first["imported"]["stations"], 60)
        self.assertEqual(second["imported"]["stations"], 0)
        self.assertEqual(second["skipped"]["stations"], 60)
        self.assertFalse(second["partial"])

    def test_duplicate_row_inside_one_file_skips_once(self) -> None:
        payload = {
            "format": "railora-export",
            "version": 1,
            "stations": [station("ALP"), station("ALP"), station("BET")],
        }
        with Store(self.db) as store:
            result = interchange.import_network(store, "sam", payload)
        self.assertEqual(result["imported"]["stations"], 2)
        self.assertEqual(result["skipped"]["stations"], 1)

    def test_same_code_different_facts_still_conflicts(self) -> None:
        with Store(self.db) as store:
            interchange.import_network(
                store,
                "sam",
                {"format": "railora-export", "version": 1, "stations": [station("ALP")]},
            )
            result = interchange.import_network(
                store,
                "sam",
                {
                    "format": "railora-export",
                    "version": 1,
                    "stations": [station("ALP", platforms=9)],
                },
            )
        self.assertTrue(result["partial"])
        self.assertEqual(result["imported"]["stations"], 0)


if __name__ == "__main__":
    unittest.main()

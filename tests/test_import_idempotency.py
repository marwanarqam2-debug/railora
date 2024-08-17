"""Re-import idempotency: identical rows skip, changed rows conflict."""

from __future__ import annotations

import unittest

from railora import interchange
from railora_fixtures import RailoraTestCase


def payload(*stations: dict[str, object]) -> dict[str, object]:
    return {"format": "railora-export", "version": 1, "stations": list(stations)}


def station(code: str, platforms: int = 4) -> dict[str, object]:
    return {"code": code, "name": code.title(), "platforms": platforms}


class ImportIdempotencyTests(RailoraTestCase):
    def test_reimport_of_many_rows_skips_every_row(self) -> None:
        body = payload(*(station(f"S{i:03d}") for i in range(60)))
        first = interchange.import_network(self.store, "sam", body)
        second = interchange.import_network(self.store, "sam", body)
        self.assertEqual(first["imported"]["stations"], 60)
        self.assertEqual(second["imported"]["stations"], 0)
        self.assertEqual(second["skipped"]["stations"], 60)
        self.assertFalse(second["partial"])

    def test_duplicate_row_inside_one_file_skips_once(self) -> None:
        result = interchange.import_network(
            self.store, "sam", payload(station("ALP"), station("ALP"), station("BET"))
        )
        self.assertEqual(result["imported"]["stations"], 2)
        self.assertEqual(result["skipped"]["stations"], 1)

    def test_same_code_different_facts_still_conflicts(self) -> None:
        interchange.import_network(self.store, "sam", payload(station("ALP")))
        result = interchange.import_network(
            self.store, "sam", payload(station("ALP", platforms=9))
        )
        self.assertTrue(result["partial"])
        self.assertEqual(result["imported"]["stations"], 0)


if __name__ == "__main__":
    unittest.main()

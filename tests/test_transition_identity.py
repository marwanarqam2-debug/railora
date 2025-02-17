"""Transition identity is a declared field, judged loudly when absent."""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from railora.record_transitions import identity_of


@dataclass
class Row:
    status: str = "draft"
    reference: str = "REF-1"
    code: str = "ALP"
    id: int = 7


@dataclass
class Renamed:
    status: str = "draft"
    ref: str = "REF-1"


class IdentityTests(unittest.TestCase):
    def test_declared_fields_read_as_text(self) -> None:
        row = Row()
        self.assertEqual(identity_of(row, "reference"), "REF-1")
        self.assertEqual(identity_of(row, "code"), "ALP")
        self.assertEqual(identity_of(row, "id"), "7")

    def test_renamed_identity_field_fails_with_the_field_named(self) -> None:
        with self.assertRaises(TypeError) as caught:
            identity_of(Renamed(), "reference")
        self.assertIn("reference", str(caught.exception))
        self.assertIn("Renamed", str(caught.exception))


if __name__ == "__main__":
    unittest.main()

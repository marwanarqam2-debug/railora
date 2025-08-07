"""Padded statuses: present, non-blank, and unmatchable.

The seeded IC1 service carries a clean lifecycle status; padding
it raw is exactly what a hand edit leaves behind. The family must
count it as an error while the blank-status family -- whose
business is absence, not spelling -- stays silent, and a clean
register must report nothing at all.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_shapes import findings_for


class PaddedStatusTests(ServiceTestCase):
    def test_padded_service_status_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        found = findings_for(self, "padded_status")
        self.assertTrue(any(f["table"] == "services" and f["column"] == "status" for f in found))
        whole = data_quality.report(self.store)
        self.assertIs(whole["partial"], True)
        self.assertGreaterEqual(whole["errors"], 1)

    def test_padded_status_is_not_a_blank_status(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = 'published ' WHERE code = 'IC1'")
        blank = findings_for(self, "blank_status")
        self.assertEqual([f for f in blank if f["table"] == "services"], [])

    def test_blank_status_stays_with_the_blank_family(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '   ' WHERE code = 'IC1'")
        padded = findings_for(self, "padded_status")
        self.assertEqual([f for f in padded if f["table"] == "services"], [])
        blank = findings_for(self, "blank_status")
        self.assertTrue(any(f["table"] == "services" for f in blank))

    def test_seeded_statuses_are_unpadded(self) -> None:
        self.assertEqual(findings_for(self, "padded_status"), [])


if __name__ == "__main__":
    unittest.main()

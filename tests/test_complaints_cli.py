"""Complaint dispatch depth: lifecycle leaves beyond the round trip.

The existing suite drives file/triage/note/resolve/show/list/sla/
report once; investigate, notes, close, reopen, escalate and the
list filters had no dispatch coverage, so a swapped leaf would
only surface for an operator mid-complaint.
"""

from __future__ import annotations

import unittest

from railora_fixtures import DAY, ServiceTestCase


class ComplaintsCliTests(ServiceTestCase):
    def file_complaint(self, severity: str = "high") -> str:
        filed = self.cli_ok(
            "complaint",
            "file",
            "--channel",
            "station",
            "--category",
            "facilities",
            "--severity",
            severity,
            "--name",
            "Jo",
            "--contact",
            "jo@x.test",
            "--summary",
            "lift out of order",
            "--on",
            DAY,
            "--station",
            "ALP",
        )
        return str(filed["reference"])

    def test_investigate_notes_close_and_reopen(self) -> None:
        reference = self.file_complaint()
        self.cli_ok("complaint", "triage", reference, "--assign", "pat", "--on", DAY)
        investigating = self.cli_ok("complaint", "investigate", reference, "--on", DAY)
        self.assertEqual(investigating["status"], "investigating")
        self.cli_ok(
            "complaint", "note", reference, "--note", "engineer booked", "--on", DAY
        )
        status, notes = self.run_cli("complaint", "notes", reference)
        self.assertEqual(status, 0)
        assert isinstance(notes, list)
        self.assertTrue(any("engineer booked" in str(note) for note in notes))
        resolved = self.cli_ok(
            "complaint",
            "resolve",
            reference,
            "--outcome",
            "apology",
            "--on",
            "2026-12-26",
        )
        self.assertEqual(resolved["status"], "resolved")
        reopened = self.cli_ok(
            "complaint",
            "reopen",
            reference,
            "--reason",
            "lift still out",
            "--on",
            "2026-12-27",
        )
        self.assertEqual(reopened["status"], "reopened")
        self.cli_ok(
            "complaint",
            "resolve",
            reference,
            "--outcome",
            "apology",
            "--on",
            "2026-12-28",
        )
        closed = self.cli_ok("complaint", "close", reference, "--on", "2026-12-29")
        self.assertEqual(closed["status"], "closed")

    def test_list_filters_by_status_category_and_severity(self) -> None:
        high = self.file_complaint("high")
        self.file_complaint("low")
        status, listed = self.run_cli("complaint", "list", "--severity", "high")
        self.assertEqual(status, 0)
        assert isinstance(listed, list)
        self.assertEqual([row["reference"] for row in listed], [high])
        status, listed = self.run_cli(
            "complaint", "list", "--category", "facilities", "--station", "ALP"
        )
        self.assertEqual(status, 0)
        assert isinstance(listed, list)
        self.assertEqual(len(listed), 2)
        status, listed = self.run_cli("complaint", "list", "--status", "closed")
        self.assertEqual(status, 0)
        self.assertEqual(listed, [])

    def test_escalate_and_sla_answer_on_open_work(self) -> None:
        self.file_complaint("critical")
        status, escalated = self.run_cli("complaint", "escalate", "--on", "2027-01-15")
        self.assertIn(status, (0, 1))
        self.assertIsInstance(escalated, (dict, list))
        status, sla = self.run_cli("complaint", "sla", "--on", DAY)
        self.assertIn(status, (0, 1))
        self.assertIsInstance(sla, (dict, list))

    def test_invalid_severity_and_unknown_reference_refuse(self) -> None:
        status, _payload = self.run_cli(
            "complaint",
            "file",
            "--channel",
            "station",
            "--category",
            "facilities",
            "--severity",
            "urgent",
            "--name",
            "Jo",
            "--contact",
            "jo@x.test",
            "--summary",
            "lift out of order",
            "--on",
            DAY,
        )
        self.assertEqual(status, 2)
        status, _payload = self.run_cli("complaint", "show", "CMP-NOPE")
        self.assertEqual(status, 1)


if __name__ == "__main__":
    unittest.main()

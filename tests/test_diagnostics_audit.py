"""Audit-trail shape in the diagnostics bundle.

Counts alone cannot tell a fresh install from a restored one, or
a trail written by one import from a trail written by months of
operations. The summary now states the trail's span and breadth
-- first and last stamps, distinct actions -- still without any
actor names or row contents.
"""

from __future__ import annotations

from railora_fixtures import ServiceTestCase

from railora import diagnostics


class AuditSummaryTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.audit = diagnostics.audit_summary(self.store)

    def test_span_and_breadth_are_stated(self) -> None:
        audit = self.audit
        self.assertGreater(int(audit["rows"]), 0)  # type: ignore[arg-type]
        self.assertIsNotNone(audit["first_at"])
        self.assertLessEqual(str(audit["first_at"]), str(audit["last_at"]))
        self.assertGreater(int(audit["actions"]), 1)  # type: ignore[arg-type]
        families = audit["families"]
        assert isinstance(families, dict)
        self.assertEqual(sum(families.values()), audit["rows"])
        self.assertLessEqual(len(families), int(audit["actions"]))  # type: ignore[arg-type]

    def test_no_actor_names_leak_into_the_summary(self) -> None:
        self.assertNotIn("sam", str(self.audit))

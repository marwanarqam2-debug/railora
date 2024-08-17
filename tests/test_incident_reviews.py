"""Root-cause reviews: workflow, critical closure gate, recurrence."""

from __future__ import annotations

import unittest

from railora import incident_reviews, incidents
from railora_fixtures import DAY, ServiceTestCase


class IncidentReviewTests(ServiceTestCase):
    def investigate(self, incident: incidents.Incident) -> incidents.Incident:
        return incidents.transition_incident(
            self.store, "pat", incident.id, "investigating"
        )

    def resolve(self, incident: incidents.Incident) -> incidents.Incident:
        return incidents.transition_incident(self.store, "pat", incident.id, "resolved")

    def critical(self, delay: int = 90) -> incidents.Incident:
        return self.investigate(
            self.report("signal", "critical", delay, "signal failure")
        )

    def open_for(self, incident: incidents.Incident) -> incident_reviews.IncidentReview:
        return incident_reviews.open_review(self.store, "sam", incident.id)

    def submit(
        self, review: incident_reviews.IncidentReview
    ) -> incident_reviews.IncidentReview:
        return incident_reviews.submit_review(self.store, "sam", review.id)

    def findings(
        self, review_id: int, category: str = "equipment"
    ) -> incident_reviews.IncidentReview:
        return incident_reviews.record_findings(
            self.store,
            "sam",
            review_id,
            root_cause_category=category,
            root_cause="relay contact welded shut",
            contributing_factors="inspection interval too long",
            lessons="halve the relay inspection interval",
        )

    def approved_review(
        self, incident: incidents.Incident, category: str = "equipment"
    ) -> None:
        review = self.open_for(incident)
        self.findings(review.id, category)
        self.submit(review)
        incident_reviews.decide_review(
            self.store, "pat", review.id, decision="approved"
        )

    def test_open_requires_investigation_and_is_unique(self) -> None:
        incident = self.report("weather", "minor", 5, "leaf fall")
        with self.assert_error("incident_not_investigating"):
            incident_reviews.open_review(self.store, "sam", incident.id)
        self.investigate(incident)
        review = self.open_for(incident)
        self.assertEqual(review.status, "draft")
        self.assertFalse(review.findings_complete)
        with self.assert_error("review_exists"):
            incident_reviews.open_review(self.store, "sam", incident.id)
        self.assertEqual(
            incident_reviews.review_for_incident(self.store, incident.id).id,
            review.id,  # type: ignore[union-attr]
        )

    def test_submit_needs_findings_and_decide_needs_second_person(self) -> None:
        review = self.open_for(self.critical())
        with self.assert_error("review_findings_incomplete"):
            self.submit(review)
        recorded = self.findings(review.id)
        self.assertTrue(recorded.findings_complete)
        submitted = self.submit(review)
        self.assertEqual(submitted.submitted_by, "sam")
        with self.assert_error("review_not_editable"):
            self.findings(review.id)
        with self.assert_error("segregation_of_duties"):
            incident_reviews.decide_review(
                self.store, "sam", review.id, decision="approved"
            )
        approved = incident_reviews.decide_review(
            self.store, "pat", review.id, decision="approved", note="sound"
        )
        self.assertEqual((approved.status, approved.decided_by), ("approved", "pat"))

    def test_returned_review_can_be_revised_and_resubmitted(self) -> None:
        review = self.open_for(self.critical())
        self.findings(review.id)
        self.submit(review)
        with self.assert_error("review_return_note_required"):
            incident_reviews.decide_review(
                self.store, "pat", review.id, decision="returned"
            )
        returned = incident_reviews.decide_review(
            self.store,
            "pat",
            review.id,
            decision="returned",
            note="evidence for cause?",
        )
        self.assertEqual(returned.status, "returned")
        revised = self.findings(review.id, category="process")
        self.assertEqual(revised.status, "draft")
        self.assertIsNone(revised.submitted_by)
        self.submit(review)
        approved = incident_reviews.decide_review(
            self.store, "pat", review.id, decision="approved"
        )
        self.assertEqual(approved.root_cause_category, "process")

    def test_critical_incident_cannot_resolve_without_approved_review(self) -> None:
        incident = self.critical()
        with self.assert_error("incident_review_required"):
            self.resolve(incident)
        self.approved_review(incident)
        resolved = self.resolve(incident)
        self.assertEqual(resolved.status, "resolved")

    def test_major_incident_resolves_without_review_but_is_queued(self) -> None:
        incident = self.report("track", "major", 40, "broken rail")
        self.investigate(incident)
        queue = incident_reviews.review_queue(self.store)
        self.assertEqual(queue["queued"], 1)
        self.assertEqual(queue["critical_queued"], 0)
        major_resolved = self.resolve(incident)
        self.assertEqual(major_resolved.status, "resolved")
        self.assertEqual(incident_reviews.review_queue(self.store)["queued"], 1)

    def test_queue_orders_critical_first(self) -> None:
        major = self.report("track", "major", 120, "broken rail")
        self.investigate(major)
        critical = self.critical(delay=30)
        queue = incident_reviews.review_queue(self.store)
        self.assertEqual(
            [entry["incident_id"] for entry in queue["entries"]],  # type: ignore[index]
            [critical.id, major.id],
        )
        self.assertTrue(queue["partial"])

    def test_recurrence_flags_repeated_root_causes(self) -> None:
        self.approved_review(self.critical(90), category="equipment")
        second = self.report("stock", "critical", 60, "brake failure")
        self.investigate(second)
        self.approved_review(second, category="equipment")
        third = self.report("weather", "major", 25, "flooding")
        self.investigate(third)
        self.approved_review(third, category="external")
        report = incident_reviews.recurrence_report(self.store, DAY, DAY)
        self.assertEqual(report["reviews"], 3)
        self.assertEqual(report["total_delay_min"], 175)
        self.assertEqual(report["by_root_cause"], {"equipment": 2, "external": 1})
        self.assertEqual(report["recurring_causes"], ["equipment"])
        self.assertTrue(report["partial"])
        listed = incident_reviews.list_reviews(
            self.store, status="approved", root_cause_category="equipment"
        )
        self.assertEqual(len(listed), 2)


if __name__ == "__main__":
    unittest.main()

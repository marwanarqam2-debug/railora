"""Competence assessments, knowledge currency and medical fitness."""

from __future__ import annotations

import unittest

from railora import certifications, competence, crew_roster, crew_welfare
from railora_fixtures import DAY, ServiceTestCase


class CompetenceTests(ServiceTestCase):
    def grant(
        self, crew_code: str, kind: str, days: int = 730, issued: str = "2026-01-01"
    ):  # type: ignore[no-untyped-def]
        return certifications.grant_certification(
            self.store,
            "sam",
            crew_code,
            kind,
            issued_on=issued,
            valid_days=days,
            issuer="Board",
        )

    def assess(self, **overrides: object) -> competence.Assessment:
        draft_fields: dict[str, object] = {
            "crew_code": "DRV1",
            "kind": "route",
            "assessed_on": "2026-12-01",
            "valid_days": 365,
            "assessor": "pat",
            "result": "competent",
            "subject": "ALP-CRD",
            "score_percent": 88,
        }
        draft_fields.update(overrides)
        return competence.record_assessment(
            self.store,
            "sam",
            competence.AssessmentDraft(**draft_fields),  # type: ignore[arg-type]
        )

    def test_assessment_supersedes_and_validates(self) -> None:
        self.add_driver()
        first = self.assess()
        self.assertTrue(first.reference.startswith("CMP"))
        self.assertEqual(first.valid_until, "2027-12-01")
        second = self.assess(assessed_on=DAY, score_percent=92)
        self.assertEqual(
            competence.get_assessment(self.store, first.reference).status, "superseded"
        )
        self.assertEqual(second.status, "live")
        with self.assert_error("competence_subject"):
            self.assess(subject="")
        with self.assert_error("competence_pass_mark"):
            self.assess(score_percent=55)
        with self.assert_error("competence_pass_mark"):
            self.assess(result="not_yet_competent", score_percent=90)
        revoked = competence.revoke_assessment(
            self.store, "pat", second.reference, reason="Assessor not authorised"
        )
        self.assertEqual(revoked.status, "revoked")
        with self.assert_error("competence_not_live"):
            competence.revoke_assessment(
                self.store, "pat", second.reference, reason="Again"
            )

    def test_certificate_link_checked(self) -> None:
        self.add_driver()
        cert = self.grant("DRV1", "route")
        linked = self.assess(certification_id=cert.id)
        self.assertEqual(linked.certification_id, cert.id)
        medical = self.grant("DRV1", "medical")
        with self.assert_error("competence_certificate_link"):
            self.assess(certification_id=medical.id)

    def test_member_currency_gaps(self) -> None:
        self.add_driver()
        for kind in ("medical", "traction", "safety"):
            self.grant("DRV1", kind)
        self.assess(kind="traction", subject="DMU")
        self.assess(kind="safety", subject="")
        self.assess(kind="rules", subject="")
        currency = competence.member_currency(self.store, "DRV1", on_date=DAY)
        self.assertEqual(currency["assessment_gaps"], [])
        self.assertTrue(currency["certificate_compliance"]["compliant"])  # type: ignore[index]
        self.assertFalse(currency["partial"])
        self.add_crew("DRV2", "driver")
        gaps = competence.member_currency(self.store, "DRV2", on_date=DAY)
        self.assertEqual(gaps["assessment_gaps"], ["rules", "safety", "traction"])
        self.assertTrue(gaps["partial"])

    def test_knowledge_currency_stale_route_and_traction(self) -> None:
        self.add_driver()
        self.add_dmu()
        self.assign_unit()
        crew_roster.assign_crew(self.store, "sam", "IC1", DAY, "DRV1")
        fresh = competence.knowledge_currency(self.store, "DRV1", on_date=DAY)
        self.assertEqual(fresh["stale_routes"], [])
        self.assertEqual(fresh["traction_knowledge"][0]["traction"], "dmu")  # type: ignore[index]
        later = competence.knowledge_currency(self.store, "DRV1", on_date="2027-08-01")
        self.assertEqual(sorted(later["stale_routes"]), ["ALP", "BRK", "CRD"])  # type: ignore[arg-type]
        self.assertEqual(later["stale_traction"], ["dmu"])
        self.assertTrue(later["partial"])

    def test_medical_board_bands_and_review_scheduled(self) -> None:
        self.add_driver()
        self.add_crew("DRV2", "driver")
        self.add_crew("CON1", "conductor")
        self.grant("DRV1", "medical", days=370)
        self.grant("CON1", "medical", days=365, issued="2024-01-01")
        crew_welfare.schedule_check(
            self.store,
            "pat",
            crew_welfare.CheckDraft("DRV1", "medical_review", "2027-01-02"),
        )
        board = competence.medical_board(self.store, on_date=DAY)
        by_crew = {row["crew"]: row for row in board["members"]}  # type: ignore[union-attr]
        self.assertEqual(by_crew["DRV1"]["medical_state"], "expires_30")
        self.assertTrue(by_crew["DRV1"]["review_scheduled"])
        self.assertEqual(by_crew["DRV2"]["medical_state"], "missing")
        self.assertEqual(by_crew["CON1"]["medical_state"], "expired")
        self.assertEqual(len(board["attention"]), 3)  # type: ignore[arg-type]
        self.assertEqual(board["partial"], True)

    def test_reassessment_due_includes_not_yet_competent(self) -> None:
        self.add_driver()
        self.assess(result="not_yet_competent", score_percent=40, valid_days=30)
        self.assess(kind="safety", subject="", valid_days=2000)
        due = competence.reassessment_due(self.store, on_date=DAY, within_days=90)
        self.assertEqual((due["count"], due["not_yet_competent"]), (1, 1))
        self.assertEqual(due["not_yet_competent"], 1)
        self.assertEqual(due["due"][0]["state"], "not_yet_competent")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()

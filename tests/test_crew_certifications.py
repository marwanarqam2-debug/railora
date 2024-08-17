"""Crew certification grant, renewal, revocation and compliance."""

from __future__ import annotations

from railora import certifications
from railora.errors import RailoraError
from railora_fixtures import DAY, TicketingTestCase


class CertificationTests(TicketingTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_crew("DRV1", "driver")
        self.add_crew("CON1", "conductor")

    def grant(
        self, code: str, kind: str, **overrides: object
    ) -> certifications.Certification:
        options: dict[str, object] = {
            "issued_on": "2026-01-01",
            "valid_days": 365,
            "issuer": "Rail Medical Board",
        }
        options.update(overrides)
        return certifications.grant_certification(
            self.store,
            "sam",
            code,
            kind,
            **options,  # type: ignore[arg-type]
        )

    def compliance(self, code: str) -> dict[str, object]:
        return certifications.member_compliance(self.store, code, on_date=DAY)

    def certify_driver(self) -> None:
        for needed in ("medical", "traction", "safety"):
            self.grant("DRV1", needed)

    def test_grant_expiry_and_live_duplicate_refused(self) -> None:
        medical_cert = self.grant("DRV1", "medical")
        self.assertEqual(medical_cert.expires_on, "2027-01-01")
        self.assertEqual(
            medical_cert.state_on(certifications.date(2026, 12, 24)), "due_soon"
        )
        with self.assertRaises(RailoraError) as caught:
            self.grant("DRV1", "medical", issued_on="2026-06-01")
        self.assertEqual(caught.exception.code, "certification_live")

    def test_compliance_gaps_until_role_requirements_held(self) -> None:
        verdict = self.compliance("DRV1")
        self.assertFalse(verdict["compliant"])
        self.assertEqual(len(verdict["gaps"]), 3)  # type: ignore[arg-type]
        self.certify_driver()
        verdict = self.compliance("DRV1")
        self.assertTrue(verdict["compliant"])
        self.assertEqual(sorted(verdict["due_soon"]), ["medical", "safety", "traction"])  # type: ignore[arg-type]

    def test_early_renewal_extends_from_expiry_not_today(self) -> None:
        traction = self.grant("DRV1", "traction")
        renewed = certifications.renew_certification(
            self.store, "pat", traction.id, renewed_on="2026-12-01", valid_days=365
        )
        self.assertEqual(renewed.expires_on, "2028-01-01")

    def test_expired_certificate_blocks_and_lapsed_renewal_restarts(self) -> None:
        safety = self.grant("DRV1", "safety", issued_on="2025-01-01", valid_days=180)
        verdict = self.compliance("DRV1")
        states_by_kind = {gap["kind"]: gap["state"] for gap in verdict["gaps"]}  # type: ignore[attr-defined]
        self.assertEqual(states_by_kind["safety"], "expired")
        renewed = certifications.renew_certification(
            self.store, "pat", safety.id, renewed_on=DAY, valid_days=180
        )
        self.assertEqual(renewed.expires_on, "2027-06-22")

    def test_revocation_blocks_and_cannot_renew(self) -> None:
        self.certify_driver()
        medical_cert = certifications.list_certifications(
            self.store, crew_code="DRV1", kind="medical", on_date=DAY
        )[0]
        revoked = certifications.revoke_certification(
            self.store,
            "pat",
            int(medical_cert["id"]),
            reason="failed eyesight retest",  # type: ignore[arg-type]
        )
        self.assertEqual(revoked.status, "revoked")
        verdict = self.compliance("DRV1")
        self.assertFalse(verdict["compliant"])
        with self.assertRaises(RailoraError) as caught:
            certifications.renew_certification(
                self.store, "pat", revoked.id, renewed_on=DAY, valid_days=90
            )
        self.assertEqual(caught.exception.code, "certification_revoked")

    def test_gaps_expiry_window_report_and_role_matrix(self) -> None:
        self.certify_driver()
        blocked_census = certifications.compliance_gaps(self.store, on_date=DAY)
        self.assertEqual(blocked_census["blocked"], 1)
        self.assertEqual(blocked_census["gaps"][0]["crew"], "CON1")  # type: ignore[index]
        expiry_window = certifications.expiry_horizon(
            self.store, on_date=DAY, within_days=30
        )
        self.assertEqual(expiry_window["count"], 3)
        cert_summary = certifications.certification_report(self.store, on_date=DAY)
        self.assertEqual(cert_summary["members_blocked"], 1)
        self.assertEqual(cert_summary["states"]["due_soon"], 3)  # type: ignore[index]
        role_matrix = certifications.requirement_matrix(self.store, on_date=DAY)
        driver_entry = role_matrix["roles"]["driver"]  # type: ignore[index]
        self.assertEqual(driver_entry["fully_compliant"], 1)
        self.assertEqual(driver_entry["satisfied_by_kind"]["medical"], 1)

    def test_unknown_kind_and_listing_filters(self) -> None:
        with self.assertRaises(RailoraError):
            self.grant("DRV1", "telepathy")
        self.grant("CON1", "first_aid", issuer="St John Ambulance")
        listed = certifications.list_certifications(
            self.store, crew_code="CON1", on_date=DAY
        )
        self.assertEqual([row["kind"] for row in listed], ["first_aid"])
        self.assertEqual(listed[0]["issuer"], "St John Ambulance")
        self.assertEqual(listed[0]["days_left"], 8)

    def test_shunter_needs_safety_and_route_only(self) -> None:
        self.add_crew("SHU1", "shunter")
        self.grant("SHU1", "safety", issuer="Depot Safety Office")
        verdict = self.compliance("SHU1")
        self.assertEqual([gap["kind"] for gap in verdict["gaps"]], ["route"])  # type: ignore[attr-defined]
        self.grant("SHU1", "route", issuer="Route Learning Centre")
        verdict = self.compliance("SHU1")
        self.assertTrue(verdict["compliant"])
        self.assertEqual(verdict["role"], "shunter")

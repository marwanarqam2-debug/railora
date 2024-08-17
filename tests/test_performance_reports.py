"""Compensation linkage, regulatory packs, trend and forecast."""

from __future__ import annotations

import unittest

from railora import (
    compensation,
    incidents,
    performance_compensation,
    punctuality,
    running,
)
from railora import performance_reports as reports
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, TicketingTestCase, build_service


class CompensationLinkageTests(TicketingTestCase):
    def _incident(self, delay: int) -> incidents.Incident:
        return incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            description="Signal failure",
            delay_min=delay,
            severity="major",
            category="signal",
            at_station="BRK",
        )

    def _actual(self, clock: str) -> None:
        running.record_actual(
            self.store,
            "sam",
            running.StopEvent("IC1", DAY, 3, "arrival"),
            running.ActualReport(parse_clock(clock), reason="signal"),
        )

    def test_clean_claim_matches_measured_delay(self) -> None:
        ticket = self.sell()
        incident = self._incident(35)
        compensation.file_claim(self.store, "sam", incident.id, ticket.reference)
        self._actual("10:04")
        report = performance_compensation.linkage_report(self.store, DAY, DAY)
        self.assertEqual(report["claim_count"], 1)
        self.assertEqual(report["flagged"], 0)
        claims = report["claims"]
        assert isinstance(claims, list)
        self.assertEqual(claims[0]["measured_final_delay_min"], 34)
        self.assertEqual(claims[0]["flags"], [])

    def test_mismatched_claim_is_flagged_not_rewritten(self) -> None:
        ticket = self.sell()
        incident = self._incident(65)
        claim = compensation.file_claim(
            self.store, "sam", incident.id, ticket.reference
        )
        self._actual("10:05")
        report = performance_compensation.linkage_report(self.store, DAY, DAY)
        self.assertEqual(report["flagged"], 1)
        claims = report["claims"]
        assert isinstance(claims, list)
        self.assertIn("delay_mismatch", claims[0]["flags"])
        self.assertIn("percent_mismatch", claims[0]["flags"])
        self.assertEqual(claims[0]["claim_percent"], 50)
        self.assertEqual(claims[0]["measured_percent"], 25)
        self.assertEqual(compensation.get_claim(self.store, claim.id).percent, 50)

    def test_claim_without_actual_record_is_flagged(self) -> None:
        ticket = self.sell()
        incident = self._incident(40)
        compensation.file_claim(self.store, "sam", incident.id, ticket.reference)
        report = performance_compensation.linkage_report(self.store, DAY, DAY)
        claims = report["claims"]
        assert isinstance(claims, list)
        self.assertEqual(claims[0]["flags"], ["no_actual_record"])

    def test_eligible_unclaimed_uses_measured_basis(self) -> None:
        self.sell()
        self._actual("10:35")
        report = performance_compensation.eligible_unclaimed(self.store, DAY, DAY)
        self.assertEqual(report["eligible_tickets"], 1)
        eligible = report["eligible"]
        assert isinstance(eligible, list)
        self.assertEqual(eligible[0]["basis"], "measured")
        self.assertEqual(eligible[0]["percent"], 50)
        self.assertEqual(eligible[0]["delay_min"], 65)
        self.assertGreater(report["exposure_cents"], 0)

    def test_eligible_unclaimed_falls_back_to_incident_basis(self) -> None:
        self.sell()
        self._incident(45)
        report = performance_compensation.eligible_unclaimed(self.store, DAY, DAY)
        eligible = report["eligible"]
        assert isinstance(eligible, list)
        self.assertEqual(eligible[0]["basis"], "incident")
        self.assertEqual(eligible[0]["percent"], 25)

    def test_claimed_and_ontime_tickets_are_not_exposure(self) -> None:
        ticket = self.sell()
        incident = self._incident(45)
        compensation.file_claim(self.store, "sam", incident.id, ticket.reference)
        report = performance_compensation.eligible_unclaimed(self.store, DAY, DAY)
        self.assertEqual(report["eligible_tickets"], 0)
        combined = performance_compensation.compensation_linkage(self.store, DAY, DAY)
        self.assertEqual(combined["claims_checked"], 1)
        self.assertEqual(combined["exposure_cents"], 0)


class RegulatoryPackTests(ServiceTestCase):
    def _prepare(self, **overrides: object) -> reports.RegulatoryPack:
        fields: dict[str, object] = {
            "title": "December return",
            "scope": punctuality.Scope("network", None),
            "period_from": "2026-12-01",
            "period_to": "2026-12-31",
        }
        fields.update(overrides)
        return reports.prepare_pack(self.store, "sam", **fields)  # type: ignore[arg-type]

    def test_pack_freezes_measures_with_checksum(self) -> None:
        self.record_actual(3, "arrival", "09:34")
        pack = self._prepare()
        self.assertEqual(pack.status, "draft")
        self.assertEqual(pack.services, 1)
        self.assertEqual(pack.measured_arrivals, 1)
        self.assertEqual(pack.ppm_tenths, 1000)
        self.assertEqual(pack.right_time_tenths, 0)
        self.assertEqual(len(pack.checksum), 16)
        presented = pack.to_dict()
        self.assertEqual(presented["ppm_percent"], 100.0)
        self.assertEqual(presented["compensation"], "0.00")

    def test_pack_lifecycle_to_accepted(self) -> None:
        self.record_actual(3, "arrival", "09:26")
        pack = self._prepare()
        reports.transition_pack(self.store, "sam", pack.reference, "ready")
        submitted = reports.transition_pack(
            self.store, "pat", pack.reference, "submitted"
        )
        self.assertEqual(submitted.submitted_by, "pat")
        accepted = reports.transition_pack(
            self.store, "pat", pack.reference, "accepted", note="filed"
        )
        self.assertEqual(accepted.status, "accepted")
        with self.assert_error("illegal_transition"):
            reports.transition_pack(self.store, "pat", pack.reference, "returned")

    def test_unmeasured_pack_cannot_be_submitted(self) -> None:
        pack = self._prepare(period_from="2027-02-01", period_to="2027-02-28")
        self.assertEqual(pack.measured_arrivals, 0)
        reports.transition_pack(self.store, "sam", pack.reference, "ready")
        with self.assert_error("pack_unmeasured"):
            reports.transition_pack(self.store, "sam", pack.reference, "submitted")

    def test_returned_pack_stays_in_register(self) -> None:
        self.record_actual(3, "arrival", "09:25")
        pack = self._prepare()
        reports.transition_pack(self.store, "sam", pack.reference, "ready")
        reports.transition_pack(self.store, "sam", pack.reference, "submitted")
        returned = reports.transition_pack(
            self.store, "pat", pack.reference, "returned", note="coverage unexplained"
        )
        self.assertEqual(returned.decision_note, "coverage unexplained")
        self.assertEqual(len(reports.list_packs(self.store, status="returned")), 1)

    def test_drift_names_corrections_after_freezing(self) -> None:
        record = self.record_actual(3, "arrival", "09:34")
        pack = self._prepare()
        clean = reports.pack_drift(self.store, pack.reference)
        self.assertFalse(clean["drifted"])
        running.correct_record(
            self.store,
            "sam",
            record.reference,
            running.ActualReport(parse_clock("09:50"), reason="signal"),
        )
        drift = reports.pack_drift(self.store, pack.reference)
        self.assertTrue(drift["drifted"])
        differences = drift["differences"]
        assert isinstance(differences, list)
        fields = {row["field"] for row in differences}
        self.assertIn("ppm_tenths", fields)
        self.assertIn("mean_delay_tenths", fields)


class TrendForecastTests(ServiceTestCase):
    def _day_train(self, day: str, final_delay: int) -> None:
        code = f"IC{day[-2:]}"
        build_service(self.store, code, dep="09:00", day=day, publish=True)
        running.record_actual(
            self.store,
            "sam",
            running.StopEvent(code, day, 3, "arrival"),
            running.ActualReport(
                parse_clock("09:30") + final_delay,
                reason="signal" if final_delay >= 5 else "none",
            ),
        )

    def test_trend_states_measured_and_missing_days(self) -> None:
        self.record_actual(3, "arrival", "09:24")
        self._day_train("2026-12-25", 20)
        report = reports.trend(self.store, DAY, "2026-12-27", measure="ppm")
        self.assertEqual(report["measured_days"], 2)
        self.assertEqual(report["unmeasured_days"], 2)
        self.assertEqual(report["best"], 100.0)
        self.assertEqual(report["worst"], 0.0)
        days = report["days"]
        assert isinstance(days, list)
        self.assertEqual(days[0]["value"], 100.0)
        self.assertIsNone(days[2]["value"])

    def test_forecast_projects_direction_and_clamps(self) -> None:
        for day, delay in (
            ("2026-12-21", 30),
            ("2026-12-22", 20),
            ("2026-12-23", 10),
            ("2026-12-24", 0),
        ):
            if day == DAY:
                self.record_actual(3, "arrival", "09:30")
            else:
                self._day_train(day, delay)
        report = reports.forecast(
            self.store, "2026-12-21", DAY, measure="mean_delay", horizon_days=3
        )
        self.assertEqual(report["measured_days"], 4)
        self.assertLess(report["slope_per_day"], 0)
        self.assertEqual(report["direction"], "improving")
        projected = report["projected"]
        assert isinstance(projected, list)
        self.assertEqual(len(projected), 3)
        self.assertEqual(projected[0]["date"], "2026-12-25")

    def test_forecast_refuses_too_few_measured_days(self) -> None:
        self.record_actual(3, "arrival", "09:23")
        with self.assert_error("forecast_too_few_days"):
            reports.forecast(self.store, DAY, "2026-12-31", measure="ppm")

    def test_trend_measure_vocabulary_is_closed(self) -> None:
        with self.assert_error("validation_error"):
            reports.trend(self.store, DAY, DAY, measure="vibes")


if __name__ == "__main__":
    unittest.main()

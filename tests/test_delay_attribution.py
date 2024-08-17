"""Delay attribution: splits, second-party agreement, coverage."""

from __future__ import annotations

import unittest

from railora import delay_attribution as attribution
from railora import incidents, running
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, build_service


class AttributionTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        # Every attribution test argues over the same twelve
        # minutes lost to a signal failure on IC1.
        self.late = self.record_actual(3, "arrival", "09:42", reason="signal")

    def _propose(
        self, reference: str, cause: str, party: str, minutes: int, actor: str = "sam"
    ) -> attribution.DelayAttribution:
        return attribution.propose_attribution(
            self.store,
            actor,
            reference,
            attribution.AttributionProposal(cause, party, minutes),
        )

    def test_split_delay_between_causes_and_parties(self) -> None:
        first = self._propose(self.late.reference, "signal", "infrastructure", 8)
        second = self._propose(self.late.reference, "late_inbound", "operator", 4)
        self.assertEqual(first.status, "proposed")
        self.assertEqual(first.delay_min, 12)
        self.assertEqual(first.service_code, "IC1")
        presented = second.to_dict()
        self.assertEqual(presented["station"], "CRD")
        self.assertEqual(presented["service"], "IC1")
        self.assertNotIn("incident_id", presented)
        self.assertEqual(attribution.attributed_minutes(self.store, self.late.id), 12)

    def test_over_attribution_is_refused(self) -> None:
        self._propose(self.late.reference, "signal", "infrastructure", 10)
        with self.assert_error("attribution_over_delay"):
            self._propose(self.late.reference, "crew", "operator", 3)

    def test_duplicate_cause_and_party_is_refused(self) -> None:
        self._propose(self.late.reference, "signal", "infrastructure", 5)
        with self.assert_error("attribution_duplicate"):
            self._propose(self.late.reference, "signal", "infrastructure", 2)
        other_party = self._propose(self.late.reference, "signal", "shared", 2)
        self.assertEqual(other_party.responsibility, "shared")

    def test_on_time_and_superseded_records_cannot_be_attributed(self) -> None:
        on_time = self.record_actual(1, "departure", "09:00")
        with self.assert_error("attribution_no_delay"):
            self._propose(on_time.reference, "crew", "operator", 1)
        running.correct_record(
            self.store,
            "sam",
            self.late.reference,
            running.ActualReport(parse_clock("09:40"), reason="signal"),
        )
        with self.assert_error("attribution_not_live"):
            self._propose(self.late.reference, "signal", "infrastructure", 5)

    def test_incident_link_must_exist_and_match_the_service(self) -> None:
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            description="Signal failure at Brookfield",
            delay_min=12,
            severity="major",
            category="signal",
            at_station="BRK",
        )
        linked = attribution.propose_attribution(
            self.store,
            "sam",
            self.late.reference,
            attribution.AttributionProposal(
                "signal", "infrastructure", 9, incident_id=incident.id
            ),
        )
        self.assertEqual(linked.incident_id, incident.id)
        with self.assert_error("attribution_no_incident"):
            attribution.propose_attribution(
                self.store,
                "sam",
                self.late.reference,
                attribution.AttributionProposal("crew", "operator", 1, incident_id=999),
            )
        build_service(self.store, "IC2", dep="13:00", publish=True)
        other = incidents.report_incident(
            self.store,
            "sam",
            "IC2",
            DAY,
            category="stock",
            severity="minor",
            delay_min=3,
            description="Door fault",
        )
        with self.assert_error("attribution_wrong_service"):
            attribution.propose_attribution(
                self.store,
                "sam",
                self.late.reference,
                attribution.AttributionProposal(
                    "stock", "operator", 1, incident_id=other.id
                ),
            )

    def test_agreement_needs_the_other_party(self) -> None:
        proposed = self._propose(self.late.reference, "signal", "infrastructure", 12)
        with self.assert_error("attribution_second_party"):
            attribution.transition_attribution(
                self.store, "sam", proposed.reference, "agreed"
            )
        agreed = attribution.transition_attribution(
            self.store, "pat", proposed.reference, "agreed", note="log checked"
        )
        self.assertEqual(agreed.decided_by, "pat")
        final = attribution.transition_attribution(
            self.store, "sam", proposed.reference, "final"
        )
        self.assertEqual(final.status, "final")
        with self.assert_error("illegal_transition"):
            attribution.transition_attribution(
                self.store, "pat", proposed.reference, "disputed"
            )

    def test_dispute_then_agree_and_withdraw_frees_minutes(self) -> None:
        proposed = self._propose(self.late.reference, "weather", "weather", 12)
        disputed = attribution.transition_attribution(
            self.store, "pat", proposed.reference, "disputed"
        )
        self.assertEqual(disputed.status, "disputed")
        agreed = attribution.transition_attribution(
            self.store, "pat", proposed.reference, "agreed"
        )
        self.assertEqual(agreed.status, "agreed")
        withdrawn_source = self.record_actual(
            2, "arrival", "09:25", reason="congestion"
        )
        row = self._propose(withdrawn_source.reference, "congestion", "shared", 10)
        attribution.transition_attribution(
            self.store, "sam", row.reference, "withdrawn"
        )
        replacement = self._propose(
            withdrawn_source.reference, "congestion", "shared", 10
        )
        self.assertEqual(replacement.minutes, 10)

    def test_coverage_report_splits_minutes(self) -> None:
        first = self._propose(self.late.reference, "signal", "infrastructure", 8)
        self._propose(self.late.reference, "crew", "operator", 2)
        attribution.transition_attribution(self.store, "pat", first.reference, "agreed")
        report = attribution.attribution_coverage(self.store, DAY, DAY)
        self.assertEqual(report["delay_minutes"], 12)
        self.assertEqual(report["attributed_minutes"], 10)
        self.assertEqual(report["unattributed_minutes"], 2)
        self.assertEqual(report["attributed_percent"], 83.3)
        self.assertEqual(report["settled_minutes"], 8)
        self.assertEqual(report["proposed_minutes"], 2)
        by_cause = report["by_cause"]
        assert isinstance(by_cause, list)
        self.assertEqual(by_cause[0], {"cause": "signal", "minutes": 8})
        by_party = report["by_responsibility"]
        assert isinstance(by_party, list)
        self.assertEqual(by_party[0]["responsibility"], "infrastructure")

    def test_unattributed_delays_names_the_gap(self) -> None:
        self._propose(self.late.reference, "signal", "infrastructure", 5)
        gaps = attribution.unattributed_delays(self.store, DAY, DAY)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["unattributed_minutes"], 7)
        self.assertEqual(gaps[0]["reason"], "signal")
        self.assertEqual(
            attribution.unattributed_delays(self.store, DAY, DAY, minimum_min=20), []
        )

    def test_listing_filters_validate(self) -> None:
        self._propose(self.late.reference, "signal", "infrastructure", 12)
        self.assertEqual(len(attribution.list_attributions(self.store, on_date=DAY)), 1)
        self.assertEqual(
            attribution.list_attributions(self.store, responsibility="operator"), []
        )
        with self.assert_error("validation_error"):
            attribution.list_attributions(self.store, cause="act_of_god")

    def test_vocabulary_is_closed(self) -> None:
        with self.assert_error("validation_error"):
            self._propose(self.late.reference, "act_of_god", "weather", 1)
        with self.assert_error("validation_error"):
            self._propose(self.late.reference, "weather", "nobody", 1)
        with self.assert_error("validation_error"):
            self._propose(self.late.reference, "weather", "weather", 0)


if __name__ == "__main__":
    unittest.main()

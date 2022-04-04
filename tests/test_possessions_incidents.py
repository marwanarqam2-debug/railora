"""Possession approval rules and incident delay propagation."""

from __future__ import annotations

import unittest

from railora import incidents, possessions
from railora.errors import ConflictError, StateError
from railora.values import parse_clock
from railora_fixtures import DAY, RailoraTestCase, build_network, build_service


class PossessionIncidentTests(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)

    def propose(self, start: str = "22:00", end: str = "23:30") -> possessions.Possession:
        return possessions.propose_possession(
            self.store,
            "sam",
            "ALP",
            "BRK",
            DAY,
            start_min=parse_clock(start),
            end_min=parse_clock(end),
            reason="rail grinding",
        )

    def test_approval_needs_second_person(self) -> None:
        possession = self.propose()
        self.assert_error_code(
            "segregation_of_duties",
            possessions.transition_possession,
            self.store,
            "sam",
            possession.id,
            "approved",
        )
        approved = possessions.transition_possession(self.store, "pat", possession.id, "approved")
        self.assertEqual(approved.approved_by, "pat")

    def test_possession_over_service_is_refused_at_approval(self) -> None:
        possession = self.propose(start="09:05", end="10:00")
        conflicts = possessions.possession_conflicts(self.store, possession)
        self.assertTrue(any(c["kind"] == "service" for c in conflicts))
        self.assert_error_code(
            "possession_conflict",
            possessions.transition_possession,
            self.store,
            "pat",
            possession.id,
            "approved",
        )

    def test_possession_lifecycle(self) -> None:
        possession = self.propose()
        with self.assertRaises(StateError):
            possessions.transition_possession(self.store, "pat", possession.id, "active")
        possessions.transition_possession(self.store, "pat", possession.id, "approved")
        possessions.transition_possession(self.store, "pat", possession.id, "active")
        done = possessions.transition_possession(self.store, "pat", possession.id, "completed")
        self.assertEqual(done.status, "completed")

    def test_overlapping_approved_possessions_conflict(self) -> None:
        first = self.propose()
        possessions.transition_possession(self.store, "pat", first.id, "approved")
        second = possessions.propose_possession(
            self.store,
            "pat",
            "BRK",
            "ALP",
            DAY,
            start_min=parse_clock("23:00"),
            end_min=parse_clock("23:59"),
            reason="inspection",
        )
        self.assert_error_code(
            "possession_conflict",
            possessions.transition_possession,
            self.store,
            "sam",
            second.id,
            "approved",
        )

    def test_incident_delay_absorbed_by_slack(self) -> None:
        # IC1: ALP dep 09:00, BRK arr 09:15 (min 9.2, slack 5.8),
        # BRK dep 09:17, CRD arr 09:30 (min 7.2, slack 5.8).
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="signal",
            severity="major",
            delay_min=20,
            description="signal failure",
            at_station="ALP",
        )
        estimates = incidents.delay_propagation(self.store, incident)
        delays = [entry["delay_min"] for entry in estimates]
        self.assertEqual(delays[0], 20)
        self.assertAlmostEqual(delays[1], 14.2, places=1)
        self.assertAlmostEqual(delays[2], 8.4, places=1)
        self.assertEqual(estimates[2]["scheduled"], "09:30")

    def test_incident_lifecycle_and_listing(self) -> None:
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="weather",
            severity="minor",
            delay_min=5,
            description="leaf fall",
        )
        incidents.transition_incident(self.store, "pat", incident.id, "investigating")
        resolved = incidents.transition_incident(self.store, "pat", incident.id, "resolved")
        self.assertEqual(resolved.status, "resolved")
        with self.assertRaises(StateError):
            incidents.transition_incident(self.store, "pat", incident.id, "open")
        self.assertEqual(len(incidents.list_incidents(self.store, status="resolved")), 1)
        self.assertEqual(len(incidents.list_incidents(self.store, status="open")), 0)


if __name__ == "__main__":
    unittest.main()

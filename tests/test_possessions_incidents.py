"""Possession approval rules and incident delay propagation."""

from __future__ import annotations

import unittest

from railora import incidents, possessions
from railora.errors import StateError
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class PossessionIncidentTests(ServiceTestCase):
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
        with self.assert_error("segregation_of_duties"):
            possessions.transition_possession(self.store, "sam", possession.id, "approved")
        approved = possessions.transition_possession(self.store, "pat", possession.id, "approved")
        self.assertEqual(approved.approved_by, "pat")

    def test_possession_over_service_is_refused_at_approval(self) -> None:
        possession = self.propose(start="09:05", end="10:00")
        conflicts = possessions.possession_conflicts(self.store, possession)
        self.assertTrue(any(c["kind"] == "service" for c in conflicts))
        with self.assert_error("possession_conflict"):
            possessions.transition_possession(self.store, "pat", possession.id, "approved")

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
        with self.assert_error("possession_conflict"):
            possessions.transition_possession(self.store, "sam", second.id, "approved")

    def test_incident_delay_absorbed_by_slack(self) -> None:
        # IC1: ALP dep 09:00, BRK arr 09:15 (min 9.2, slack 5.8),
        # BRK dep 09:17, CRD arr 09:30 (min 7.2, slack 5.8).
        incident = self.report("signal", "major", 20, "signal failure", at_station="ALP")
        estimates = incidents.delay_propagation(self.store, incident)
        delays = [entry["delay_min"] for entry in estimates]
        self.assertEqual(delays[0], 20)
        self.assertAlmostEqual(delays[1], 14.2, places=1)
        self.assertAlmostEqual(delays[2], 8.4, places=1)
        self.assertEqual(estimates[2]["scheduled"], "09:30")

    def test_incident_lifecycle_and_listing(self) -> None:
        incident = self.report("weather", "minor", 5, "leaf fall")
        incidents.transition_incident(self.store, "pat", incident.id, "investigating")
        resolved = incidents.transition_incident(self.store, "pat", incident.id, "resolved")
        self.assertEqual(resolved.status, "resolved")
        with self.assertRaises(StateError):
            incidents.transition_incident(self.store, "pat", incident.id, "open")
        self.assertEqual(len(incidents.list_incidents(self.store, status="resolved")), 1)
        self.assertEqual(len(incidents.list_incidents(self.store, status="open")), 0)

    def test_incident_actions_block_resolution_until_closed(self) -> None:
        incident = self.report("signal", "major", 20, "signal failure")
        action = incidents.add_action(
            self.store,
            "sam",
            incident.id,
            title="Inspect relay room",
            owner="pat",
            due_date="2026-12-20",
        )
        self.assertEqual(action.status, "open")
        with self.assert_error("incident_open_actions"):
            incidents.transition_incident(self.store, "pat", incident.id, "resolved")
        overdue = incidents.overdue_actions(self.store, DAY)
        self.assertEqual(len(overdue), 1)
        self.assertEqual(overdue[0]["days_overdue"], 4)
        self.assertEqual(overdue[0]["service"], "IC1")
        done = incidents.transition_action(self.store, "pat", action.id, "done")
        self.assertEqual(done.closed_by, "pat")
        with self.assert_error("incident_action_closed"):
            incidents.transition_action(self.store, "pat", action.id, "cancelled")
        resolved = incidents.transition_incident(self.store, "pat", incident.id, "resolved")
        self.assertEqual(resolved.status, "resolved")
        with self.assert_error("incident_resolved"):
            incidents.add_action(
                self.store,
                "sam",
                incident.id,
                title="Too late",
                owner="pat",
                due_date="2026-12-31",
            )
        self.assertEqual(len(incidents.list_actions(self.store, incident.id)), 1)
        self.assertEqual(len(incidents.list_actions(self.store, incident.id, status="open")), 0)

    def test_incident_summary_groups_delay_and_open_actions(self) -> None:
        first = self.report("signal", "major", 20, "signal failure")
        self.report("signal", "major", 10, "second failure")
        self.report("weather", "minor", 5, "leaf fall")
        incidents.add_action(
            self.store,
            "sam",
            first.id,
            title="Replace relay",
            owner="pat",
            due_date="2026-12-31",
        )
        summary = incidents.incident_summary(self.store, DAY, DAY)
        self.assertEqual(summary["incidents"], 3)
        self.assertEqual(summary["total_delay_min"], 35)
        self.assertEqual(summary["open_actions"], 1)
        signal = next(g for g in summary["groups"] if g["category"] == "signal")
        self.assertEqual(signal["incidents"], 2)
        self.assertEqual(signal["mean_delay_min"], 15.0)
        self.assertEqual(signal["open_actions"], 1)


if __name__ == "__main__":
    unittest.main()

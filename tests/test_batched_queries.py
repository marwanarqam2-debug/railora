"""Batched section lookups: conflict behaviour unchanged, no per-leg queries.

The v0.43.0 grade found ``section_between``/``get_section`` issued once
per leg inside whole-timetable scans, contradicting the architecture
doc. These tests pin both halves of the fix: the answers are exactly
what the per-leg code produced, and the per-leg entry points are never
called while producing them.
"""

from __future__ import annotations

import unittest
from unittest import mock

from railora import (
    components,
    incidents,
    network,
    possession_reports,
    scheduling,
    stock,
    timetable,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


def _forbidden(name: str) -> object:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError(f"per-leg query {name} called during a batched scan")

    return refuse


class BatchedScanTests(ServiceTestCase):
    def batched_only(self) -> mock._patch_dict:  # type: ignore[type-arg]
        # Setup calls (add_stop, propose) may resolve one section; the
        # scans under test may not resolve one per leg.
        return mock.patch.multiple(
            network,
            section_between=_forbidden("section_between"),
            get_section=_forbidden("get_section"),
        )

    def draft_clashing_service(self) -> timetable.Service:
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "ALP",
            departure_min=parse_clock("09:01"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "BRK",
            arrival_min=parse_clock("09:16"),
            departure_min=parse_clock("09:18"),
            platform=1,
        )
        return timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "CRD",
            arrival_min=parse_clock("09:33"),
            platform=2,
        )

    def test_conflict_detection_unchanged_without_per_leg_queries(self) -> None:
        candidate = self.draft_clashing_service()
        with self.batched_only():
            conflicts = scheduling.find_conflicts(self.store, candidate)
        kinds = sorted(str(conflict["kind"]) for conflict in conflicts)
        # Platform clashes at ALP and BRK, same-direction headway on the
        # double-track leg, single-track occupation on BRK-CRD.
        self.assertEqual(kinds, ["platform", "platform", "section", "section"])
        details = " ".join(str(conflict["detail"]) for conflict in conflicts)
        self.assertIn("headway", details)
        self.assertIn("single-track", details)
        with self.batched_only(), self.assert_error("timetable_conflict"):
            scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")

    def test_traversals_carry_electrification_for_stock_checks(self) -> None:
        service = timetable.get_service(self.store, "IC1", DAY)
        with self.batched_only():
            legs = scheduling.traversals(self.store, service)
        self.assertEqual([leg.electrified for leg in legs], [True, False])
        stock.add_unit(
            self.store,
            "sam",
            "EMU1",
            kind="emu",
            power="electric",
            home_station="ALP",
            seats=90,
        )
        with self.batched_only(), self.assert_error("section_not_electrified"):
            stock.assign_unit(self.store, "sam", "IC1", DAY, "EMU1")

    def test_propagation_impact_and_mileage_stay_batched(self) -> None:
        incident = self.report(
            "signal", "major", 20, "signal failure", at_station="ALP"
        )
        with self.batched_only():
            estimates = incidents.delay_propagation(self.store, incident)
        self.assertEqual([row["station"] for row in estimates], ["ALP", "BRK", "CRD"])
        self.assertEqual(estimates[0]["delay_min"], 20.0)
        self.assertLess(float(estimates[-1]["delay_min"]), 20.0)  # type: ignore[arg-type]

        possession = self.propose_possession("08:00", "10:00")
        with self.batched_only():
            impact = possession_reports.possession_impact(self.store, possession.id)
        self.assertEqual([row["service"] for row in impact["services"]], ["IC1"])  # type: ignore[union-attr]

        self.add_dmu()
        self.assign_unit()
        installed = components.install_component(
            self.store,
            "sam",
            "DMU1",
            "engine",
            "ENG-9",
            installed_on="2026-12-20",
            life_km=1000,
        )
        component = components.get_component(self.store, int(installed["id"]))  # type: ignore[arg-type]
        with self.batched_only():
            view = components.component_view(self.store, component, on_date=DAY)
        self.assertEqual(view["worked_km"], 30)  # 18.4km + 12km, floored


if __name__ == "__main__":
    unittest.main()

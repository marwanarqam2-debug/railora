"""Conflict diagnosis, proposals, application, gate, day and recurring."""

from __future__ import annotations

import io
import json
from typing import Any

from railora import (
    conflict_proposals,
    conflict_resolution,
    possessions,
    scheduling,
    timetable,
)
from railora.cli import main
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, build_service


class ConflictResolutionTests(ServiceTestCase):
    def add_service(
        self,
        code: str,
        stops: list[tuple[str, str | None, str | None, int]],
        *,
        day: str = DAY,
        kind: str = "passenger",
        publish: bool = False,
    ) -> timetable.Service:
        timetable.create_service(self.store, "sam", code, day, kind=kind)
        service = None
        for station, arrival, departure, platform in stops:
            service = timetable.add_stop(
                self.store,
                "sam",
                code,
                service_date=day,
                station_code=station,
                arrival_min=None if arrival is None else parse_clock(arrival),
                departure_min=None if departure is None else parse_clock(departure),
                platform=platform,
            )
        assert service is not None
        if publish:
            service = scheduling.transition_service(
                self.store, "sam", code, day, "published"
            )
        return service

    def shadow(
        self, code: str = "IC2", dep: str = "09:01", **kw: Any
    ) -> timetable.Service:
        """A draft one minute behind published IC1 on the same path."""
        return build_service(self.store, code, dep=dep, **kw)

    def proposal(self, code: str, proposal_id: str, **kw: Any) -> dict[str, Any]:
        priced = conflict_proposals.proposals(self.store, code, DAY, **kw)
        options = priced["proposals"]
        assert isinstance(options, list)
        return next(item for item in options if item["id"] == proposal_id)

    def test_diagnosis_measures_every_clash_and_knock_on(self) -> None:
        self.add_dmu()
        self.assign_unit()
        self.add_driver()
        self.assign_crew()
        self.shadow()
        report = conflict_resolution.diagnose_service(self.store, "IC2", DAY)
        self.assertEqual(report["conflict_count"], 5)
        self.assertEqual(report["by_kind"], {"platform": 3, "section": 2})
        self.assertEqual(report["worst_severity"], "high")
        self.assertEqual(report["total_overlap_minutes"], 37)
        self.assertFalse(report["conflict_free"])
        self.assertTrue(report["partial"] is True)
        section = next(c for c in report["conflicts"] if c["kind"] == "section")  # type: ignore[union-attr]
        self.assertEqual(section["with_service"], "IC1")
        self.assertEqual(section["with_status"], "published")
        self.assertEqual(section["overlap_minutes"], 17)
        self.assertEqual(section["window_start"], "09:01")
        self.assertEqual(section["window_end"], "09:15")
        knock = {entry["service"]: entry for entry in report["knock_on"]}  # type: ignore[union-attr]
        self.assertEqual(knock["IC1"]["crew"], ["DRV1"])
        self.assertEqual(knock["IC1"]["stock"], ["DMU1"])
        self.assertIn("disturbs 1 crew, 1 units", knock["IC1"]["warning"])

    def test_proposals_are_scored_sorted_and_not_applied(self) -> None:
        self.shadow()
        priced = conflict_proposals.proposals(self.store, "IC2", DAY)
        options = priced["proposals"]
        assert isinstance(options, list)
        self.assertEqual(options[0]["id"], "retime:+17")
        self.assertTrue(options[0]["feasible"])
        self.assertEqual(options[0]["score"], 91.5)
        scores = [float(item["score"]) for item in options if item["feasible"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        platform = self.proposal("IC2", "platform:ALP:2")
        self.assertFalse(platform["feasible"])
        self.assertEqual(platform["remaining_conflicts"], 4)
        hold = self.proposal("IC2", "hold:BRK:+12")
        self.assertEqual(hold["action"], "hold")
        self.assertFalse(hold["feasible"])
        unchanged = timetable.get_service(self.store, "IC2", DAY)
        self.assertEqual(unchanged.stops[0].departure_min, parse_clock("09:01"))
        self.assertEqual(priced["feasible_proposals"], 3)
        self.assertFalse(priced["partial"])

    def test_apply_retime_revalidates_and_then_publishes(self) -> None:
        self.shadow()
        applied = conflict_proposals.apply_proposal(
            self.store, "sam", "IC2", DAY, "retime:+17"
        )
        self.assertEqual(applied["remaining_conflicts"], 0)
        moved = timetable.get_service(self.store, "IC2", DAY)
        self.assertEqual(moved.stops[0].departure_min, parse_clock("09:18"))
        published = scheduling.transition_service(
            self.store, "sam", "IC2", DAY, "published"
        )
        self.assertEqual(published.status, "published")
        with self.assert_error("proposal_stale"):
            conflict_proposals.apply_proposal(
                self.store, "sam", "IC2", DAY, "retime:+17"
            )

    def test_apply_refuses_infeasible_and_unknown_proposals(self) -> None:
        self.shadow()
        with self.assert_error("proposal_stale"):
            conflict_proposals.apply_proposal(
                self.store, "sam", "IC2", DAY, "platform:ALP:2"
            )
        with self.assert_error("proposal_stale"):
            conflict_proposals.apply_proposal(
                self.store, "sam", "IC2", DAY, "retime:+99"
            )
        still = timetable.get_service(self.store, "IC2", DAY)
        self.assertEqual(still.stops[0].platform, 1)

    def test_platform_reassignment_can_clear_a_platform_clash(self) -> None:
        self.add_service(
            "IC3",
            [
                ("CRD", None, "09:00", 1),
                ("BRK", "09:13", "09:15", 1),
                ("ALP", "09:30", None, 2),
            ],
        )
        report = conflict_resolution.diagnose_service(self.store, "IC3", DAY)
        self.assertEqual(report["by_kind"], {"platform": 1})
        move = self.proposal("IC3", "platform:BRK:2")
        self.assertTrue(move["feasible"])
        conflict_proposals.apply_proposal(
            self.store, "sam", "IC3", DAY, "platform:BRK:2"
        )
        moved = timetable.get_service(self.store, "IC3", DAY)
        self.assertEqual(moved.stops[1].platform, 2)
        self.assertTrue(
            conflict_resolution.diagnose_service(self.store, "IC3", DAY)[
                "conflict_free"
            ]
        )

    def test_hold_at_crossing_loop_reorders_single_track(self) -> None:
        self.add_service(
            "IC4",
            [
                ("CRD", None, "09:20", 1),
                ("BRK", "09:33", "09:35", 2),
                ("ALP", "09:50", None, 2),
            ],
        )
        report = conflict_resolution.diagnose_service(self.store, "IC4", DAY)
        self.assertEqual(report["by_kind"], {"section": 1})
        clash = report["conflicts"][0]  # type: ignore[index]
        self.assertEqual(clash["tracks"], 1)
        self.assertEqual(clash["overlap_minutes"], 10)
        hold = self.proposal("IC4", "hold:CRD:+10")
        self.assertTrue(hold["feasible"])
        conflict_proposals.apply_proposal(self.store, "sam", "IC4", DAY, "hold:CRD:+10")
        held = timetable.get_service(self.store, "IC4", DAY)
        self.assertEqual(held.stops[0].departure_min, parse_clock("09:30"))
        self.assertEqual(held.stops[1].arrival_min, parse_clock("09:43"))

    def test_cancel_lowest_priority_freight_before_passenger(self) -> None:
        self.add_service(
            "FR1",
            [
                ("ALP", None, "20:00", 3),
                ("BRK", "20:15", "20:17", 1),
                ("CRD", "20:30", None, 2),
            ],
            kind="freight",
            publish=True,
        )
        self.shadow("IC9", dep="20:01")
        cancel = self.proposal("IC9", "cancel:FR1")
        self.assertTrue(cancel["feasible"])
        self.assertIn("lowest-priority", cancel["description"])
        conflict_proposals.apply_proposal(self.store, "sam", "IC9", DAY, "cancel:FR1")
        self.assertEqual(
            timetable.get_service(self.store, "FR1", DAY).status, "cancelled"
        )
        self.assertEqual(timetable.get_service(self.store, "IC9", DAY).status, "draft")

    def test_cancel_candidate_when_it_is_the_lowest_priority(self) -> None:
        build_service(self.store, "FR9", dep="09:01", publish=False)
        # FR9 was built as a passenger shadow; cancel pricing still picks
        # the later of two equal-priority services in the clash.
        cancel = self.proposal("FR9", "cancel:FR9")
        self.assertEqual(cancel["cost"], 60.0)
        conflict_proposals.apply_proposal(self.store, "sam", "FR9", DAY, "cancel:FR9")
        self.assertEqual(
            timetable.get_service(self.store, "FR9", DAY).status, "cancelled"
        )

    def test_possession_clash_diagnosis_gate_and_retime(self) -> None:
        proposed = self.propose_possession("09:30", "10:30")
        possessions.transition_possession(self.store, "pat", proposed.id, "approved")
        self.shadow("IC5", dep="09:40")
        report = conflict_resolution.diagnose_service(self.store, "IC5", DAY)
        self.assertEqual(report["by_kind"], {"possession": 1})
        clash = report["conflicts"][0]  # type: ignore[index]
        self.assertEqual(clash["severity"], "high")
        self.assertEqual(clash["possession_id"], proposed.id)
        gate = conflict_resolution.publication_gate(self.store, "IC5", DAY)
        self.assertFalse(gate["publishable"])
        self.assertTrue(gate["partial"])
        later = self.proposal("IC5", "retime:+50")
        self.assertTrue(later["feasible"])

    def test_publication_gate_strict_counts_drafts_and_warns(self) -> None:
        self.shadow()
        self.add_service(
            "IC6",
            [
                ("ALP", None, "12:00", 1),
                ("BRK", "12:15", "12:17", 1),
                ("CRD", "12:30", None, 2),
            ],
        )
        plain = conflict_resolution.publication_gate(self.store, "IC6", DAY)
        self.assertTrue(plain["publishable"])
        self.shadow("IC7", dep="12:01")
        strict = conflict_resolution.publication_gate(
            self.store, "IC6", DAY, strict=True
        )
        self.assertFalse(strict["publishable"])
        self.assertGreater(strict["conflict_count"], 0)  # type: ignore[arg-type]
        self.assertTrue(
            conflict_resolution.publication_gate(self.store, "IC6", DAY)["publishable"]
        )

    def test_drafts_only_count_when_asked(self) -> None:
        self.add_service(
            "IC8",
            [
                ("ALP", None, "12:00", 1),
                ("BRK", "12:15", "12:17", 1),
                ("CRD", "12:30", None, 2),
            ],
        )
        self.shadow("IC9", dep="12:01")
        plain = conflict_resolution.diagnose_service(self.store, "IC8", DAY)
        self.assertTrue(plain["conflict_free"])
        with_drafts = conflict_resolution.diagnose_service(
            self.store, "IC8", DAY, include_drafts=True
        )
        self.assertGreater(with_drafts["conflict_count"], 0)  # type: ignore[arg-type]

    def test_diagnose_day_dedupes_pairs_and_measures_pressure(self) -> None:
        self.shadow()
        self.shadow("IC3", dep="09:02")
        day = conflict_resolution.diagnose_day(self.store, DAY)
        self.assertEqual(day["services_examined"], 3)
        self.assertGreater(day["conflict_count"], 0)  # type: ignore[arg-type]
        pressure = {row["station"]: row for row in day["platform_pressure"]}  # type: ignore[union-attr]
        self.assertEqual(pressure["BRK"]["platforms"], 2)
        self.assertGreaterEqual(pressure["BRK"]["peak_demand"], 3)
        self.assertTrue(pressure["BRK"]["over_capacity"])
        self.assertGreaterEqual(day["stations_over_capacity"], 1)  # type: ignore[arg-type]
        published = conflict_resolution.diagnose_day(
            self.store, DAY, include_drafts=False
        )
        self.assertEqual(published["services_examined"], 1)
        self.assertEqual(published["conflict_count"], 0)

    def test_recurring_conflicts_group_pattern_dates(self) -> None:
        for day in ("2026-12-25", "2026-12-26"):
            build_service(self.store, "IC1", dep="09:00", day=day, publish=True)
            build_service(self.store, "IC2", dep="09:01", day=day)
        self.shadow()
        report = conflict_resolution.recurring_conflicts(
            self.store, "IC2", "2026-12-24", "2026-12-26"
        )
        self.assertEqual(report["instances_examined"], 3)
        self.assertGreater(report["recurring_groups"], 0)  # type: ignore[arg-type]
        top = report["groups"][0]  # type: ignore[index]
        self.assertEqual(top["occurrences"], 3)
        self.assertTrue(top["recurring"])
        self.assertEqual(top["dates"], ["2026-12-24", "2026-12-25", "2026-12-26"])
        self.assertTrue(report["partial"] is True)

    def test_conflict_free_service_has_no_proposals(self) -> None:
        priced = conflict_proposals.proposals(self.store, "IC1", DAY)
        self.assertEqual(priced["proposals"], [])
        self.assertEqual(priced["feasible_proposals"], 0)
        self.assertFalse(priced["partial"])
        gate = conflict_resolution.publication_gate(self.store, "IC1", DAY, strict=True)
        self.assertTrue(gate["publishable"])
        self.assertEqual(gate["warnings"], [])

    def test_completed_service_cannot_be_resolved(self) -> None:
        scheduling.transition_service(self.store, "sam", "IC1", DAY, "completed")
        with self.assert_error("service_not_resolvable"):
            conflict_proposals.apply_proposal(
                self.store, "sam", "IC1", DAY, "retime:+5"
            )

    def test_cli_conflict_commands(self) -> None:
        self.shadow()
        db = str(self.store.path)

        def run(*argv: str) -> tuple[int, Any]:
            out, err = io.StringIO(), io.StringIO()
            code = main(
                ["--db", db, "--actor", "sam", "--json", *argv], out=out, err=err
            )
            return code, json.loads(
                out.getvalue()
            ) if out.getvalue() else err.getvalue()

        code, diagnosed = run("service", "conflict-diagnose", "IC2", DAY)
        self.assertEqual((code, diagnosed["conflict_count"]), (1, 5))
        code, priced = run("service", "conflict-proposals", "IC2", DAY)
        self.assertEqual(code, 0)
        self.assertEqual(priced["proposals"][0]["id"], "retime:+17")
        code, gate = run("service", "publish-check", "IC2", DAY, "--strict")
        self.assertEqual(code, 1)
        self.assertFalse(gate["publishable"])
        code, applied = run("service", "conflict-apply", "IC2", DAY, "retime:+17")
        self.assertEqual((code, applied["applied"]), (0, "retime:+17"))
        code, day = run("service", "conflict-day", DAY, "--published-only")
        self.assertEqual((code, day["conflict_count"]), (0, 0))
        code, recurring = run(
            "service", "conflict-recurring", "IC2", "--from", DAY, "--to", DAY
        )
        self.assertEqual((code, recurring["instances_examined"]), (0, 1))

"""Capacity profiles, utilisation, headway, paths and allocation."""

from __future__ import annotations

from railora import capacity, scheduling, timetable
from railora import capacity_allocation as allocation
from railora import capacity_enhancements as enhancements
from railora import capacity_paths as paths
from railora import capacity_reports as reports
from railora import capacity_robustness as robustness
from railora_fixtures import DAY, ServiceTestCase, build_service


class CapacityStage(ServiceTestCase):
    """Published IC1 plus an active peak profile on ALP-BRK."""

    def setUp(self) -> None:
        super().setUp()
        capacity.create_profile(
            self.store,
            "sam",
            capacity.ProfileDraft(
                "PEAK1",
                "ALP",
                "BRK",
                "peak",
                "2026-01-01",
                "2027-12-31",
                420,
                600,
                headway_min=10,
                buffer_min=2,
                max_utilisation_bp=8000,
            ),
        )
        capacity.set_profile_status(self.store, "pat", "PEAK1", "active")


class ProfileTest(CapacityStage):
    def test_profile_presentation_and_standard(self) -> None:
        profile = capacity.get_profile(self.store, "PEAK1")
        self.assertEqual(profile.section_label, "ALP-BRK")
        self.assertEqual(profile.paths_per_hour, 6)
        self.assertEqual(profile.window_minutes, 180)
        board = capacity.section_utilisation(
            self.store, "ALP", "BRK", on_date=DAY, period_kind="peak"
        )
        # 180 minutes, two directions, 10-minute headway: 36 paths.
        self.assert_fields(board, paths_available=36, paths_used=1, paths_free=35)
        self.assertEqual(board["utilisation_bp"], 278)
        standard = board["standard"]
        assert isinstance(standard, dict)
        self.assert_fields(standard, profile="PEAK1", stated=True, headway_min=10)

    def test_default_standard_says_so(self) -> None:
        board = capacity.section_utilisation(
            self.store, "BRK", "CRD", on_date=DAY, period_kind="peak"
        )
        # Single track: 180 // 6 default headway = 30 paths.
        self.assert_fields(board, paths_available=30, tracks=1)
        standard = board["standard"]
        assert isinstance(standard, dict)
        self.assert_fields(standard, profile=None, stated=False)

    def test_activation_second_person_and_overlap(self) -> None:
        capacity.create_profile(
            self.store,
            "sam",
            capacity.ProfileDraft(
                "PEAK2", "ALP", "BRK", "peak", "2026-06-01", "2027-06-01", 480, 600
            ),
        )
        with self.assert_error("segregation_of_duties"):
            capacity.set_profile_status(self.store, "sam", "PEAK2", "active")
        with self.assert_error("profile_overlap"):
            capacity.set_profile_status(self.store, "pat", "PEAK2", "active")
        retired = capacity.set_profile_status(self.store, "sam", "PEAK2", "retired")
        self.assertEqual(retired.status, "retired")

    def test_profile_refusals(self) -> None:
        with self.assert_error("profile_exists"):
            capacity.create_profile(
                self.store,
                "sam",
                capacity.ProfileDraft(
                    "PEAK1", "ALP", "BRK", "peak", "2026-01-01", "2027-01-01", 420, 600
                ),
            )
        with self.assert_error("profile_validity"):
            capacity.create_profile(
                self.store,
                "sam",
                capacity.ProfileDraft(
                    "BAD1", "ALP", "BRK", "peak", "2027-01-01", "2026-01-01", 420, 600
                ),
            )
        with self.assert_error("profile_window"):
            capacity.create_profile(
                self.store,
                "sam",
                capacity.ProfileDraft(
                    "BAD2", "ALP", "BRK", "peak", "2026-01-01", "2027-01-01", 600, 420
                ),
            )

    def test_utilisation_by_kind_and_occupation(self) -> None:
        build_service(self.store, "FR1", dep="08:00", publish=False)
        timetable.create_service(self.store, "sam", "FR2", DAY, kind="freight")
        board = capacity.section_utilisation(
            self.store,
            "ALP",
            "BRK",
            on_date=DAY,
            window_start_min=480,
            window_end_min=600,
        )
        # Only published IC1 counts; drafts ask, they do not use.
        self.assertEqual(
            board["paths_by_kind"], {"passenger": 1, "freight": 0, "empty": 0}
        )
        self.assertEqual(board["occupied_minutes"], 15)
        self.assertEqual(board["occupation_bp"], 625)

    def test_headway_gaps_named(self) -> None:
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(
            self.store, "sam", "IC2", DAY, "ALP", departure_min=560, platform=1
        )
        timetable.add_stop(
            self.store, "sam", "IC2", DAY, "BRK", arrival_min=575, platform=2
        )
        scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        analysis = capacity.headway_analysis(self.store, "ALP", "BRK", on_date=DAY)
        self.assert_fields(analysis, traversals=2, gaps_measured=1, min_gap_min=20)
        self.assertEqual(analysis["below_standard"], 0)
        self.assertFalse(analysis["partial"])
        tightest = analysis["tightest"]
        assert isinstance(tightest, list)
        self.assertEqual(tightest[0]["first"], "IC1")
        self.assertEqual(tightest[0]["second"], "IC2")


class PathRequestTest(CapacityStage):
    def submit(self, desired: int = 540) -> paths.PathRequest:
        return paths.submit_request(
            self.store,
            "sam",
            paths.RequestDraft(
                "freight", "ALP", "CRD", DAY, 480, 720, desired, priority=3
            ),
        )

    def test_blocked_at_submission_with_nearest_yes(self) -> None:
        request = self.submit()
        self.assertEqual(request.status, "conflicted")
        assessed = paths.assess_request(self.store, request.reference)
        self.assert_fields(assessed, verdict="blocked", conflict_count=2, depth=4)
        suggestion = assessed["suggested_departure"]
        assert isinstance(suggestion, dict)
        self.assertEqual(suggestion["verdict"], "clear")
        legs = assessed["legs"]
        assert isinstance(legs, list)
        self.assertEqual([leg["section"] for leg in legs], ["ALP-BRK", "BRK-CRD"])

    def test_retime_then_accept_second_person(self) -> None:
        request = self.submit()
        moved = paths.retime_request(
            self.store, "sam", request.reference, desired_min=528
        )
        self.assertEqual(moved.status, "submitted")
        with self.assert_error("segregation_of_duties"):
            paths.decide_request(self.store, "sam", request.reference, "accepted")
        accepted = paths.decide_request(
            self.store, "pat", request.reference, "accepted"
        )
        self.assertEqual(accepted.status, "accepted")
        self.assertEqual(accepted.decided_by, "pat")

    def test_reject_needs_note_and_withdraw(self) -> None:
        request = self.submit(desired=660)
        self.assertEqual(request.status, "submitted")
        with self.assert_error("request_decision_note"):
            paths.decide_request(self.store, "pat", request.reference, "rejected")
        rejected = paths.decide_request(
            self.store, "pat", request.reference, "rejected", note="no freight path"
        )
        self.assertEqual(rejected.decision_note, "no freight path")
        other = self.submit(desired=690)
        withdrawn = paths.decide_request(
            self.store, "sam", other.reference, "withdrawn"
        )
        self.assertEqual(withdrawn.status, "withdrawn")

    def test_request_window_refusals(self) -> None:
        with self.assert_error("request_window"):
            paths.submit_request(
                self.store,
                "sam",
                paths.RequestDraft("freight", "ALP", "CRD", DAY, 480, 720, 780),
            )
        request = self.submit(desired=660)
        with self.assert_error("request_window"):
            paths.retime_request(self.store, "sam", request.reference, desired_min=300)

    def test_possession_blocks_path(self) -> None:
        possession = self.propose_possession(
            "10:00", "12:00", from_code="BRK", to_code="CRD", reason="bridge work"
        )
        from railora import possessions

        possessions.transition_possession(self.store, "pat", possession.id, "approved")
        request = self.submit(desired=630)
        assessed = paths.assess_request(self.store, request.reference)
        kinds = [clash["kind"] for clash in assessed["conflicts"]]  # type: ignore[union-attr]
        self.assertIn("possession", kinds)
        self.assertEqual(assessed["verdict"], "blocked")


class AllocationTest(CapacityStage):
    def draft(self, **shares: int) -> allocation.CapacityAllocation:
        return allocation.create_allocation(
            self.store,
            "sam",
            allocation.AllocationDraft("ALP", "BRK", DAY, 420, 600, **shares),
        )

    def test_allocation_judged_against_window_and_use(self) -> None:
        item = self.draft(passenger_paths=10, freight_paths=4, reserve_paths=2)
        detail = allocation.allocation_detail(self.store, item.reference)
        self.assert_fields(detail, paths_available=36, unallocated_paths=20)
        shares = detail["shares"]
        assert isinstance(shares, dict)
        self.assertEqual(shares["passenger"]["committed"], 1)
        self.assertEqual(shares["passenger"]["headroom"], 9)
        self.assertEqual(shares["reserve"]["share_bp"], 556)
        approved = allocation.set_allocation_status(
            self.store, "pat", item.reference, "approved"
        )
        self.assertEqual(approved.approved_by, "pat")

    def test_over_capacity_and_overlap_refused(self) -> None:
        wide = self.draft(passenger_paths=40)
        with self.assert_error("allocation_over_capacity"):
            allocation.set_allocation_status(
                self.store, "pat", wide.reference, "approved"
            )
        first = self.draft(passenger_paths=10)
        allocation.set_allocation_status(self.store, "pat", first.reference, "approved")
        second = self.draft(freight_paths=5)
        with self.assert_error("allocation_overlap"):
            allocation.set_allocation_status(
                self.store, "pat", second.reference, "approved"
            )

    def test_board_names_unallocated_sections(self) -> None:
        board = allocation.allocation_board(self.store, on_date=DAY)
        self.assertEqual(board["unallocated_sections"], ["ALP-BRK", "BRK-CRD"])
        self.assertTrue(board["partial"])


class RobustnessTest(CapacityStage):
    def test_service_buffer_position(self) -> None:
        measured = robustness.service_robustness(self.store, "IC1", DAY)
        # Legs: 15 scheduled vs 10 fastest, 13 vs 8; dwell 2 vs 1.
        self.assert_fields(
            measured,
            total_buffer_min=11,
            min_buffer_min=1,
            journey_min=30,
            rating="tight",
        )
        self.assertEqual(measured["recovery_bp"], 3667)

    def test_delay_absorbed_leg_by_leg(self) -> None:
        scenario = robustness.delay_scenario(self.store, "IC1", DAY, delay_min=7)
        self.assert_fields(
            scenario, arrival_delay_min=0, absorbed_min=7, fully_absorbed=True
        )
        self.assertEqual(scenario["absorbed_at"], "BRK-CRD")
        worse = robustness.delay_scenario(self.store, "IC1", DAY, delay_min=20)
        self.assertEqual(worse["arrival_delay_min"], 9)
        self.assertTrue(worse["partial"])

    def test_assessment_lifecycle(self) -> None:
        assessment = robustness.assess_service(
            self.store, "sam", "IC1", DAY, assessed_on=DAY, note="peak judgement"
        )
        self.assertEqual(assessment.rating, "tight")
        with self.assert_error("segregation_of_duties"):
            robustness.set_assessment_status(
                self.store, "sam", assessment.reference, "accepted"
            )
        accepted = robustness.set_assessment_status(
            self.store, "pat", assessment.reference, "accepted"
        )
        self.assertEqual(accepted.status, "accepted")
        board = robustness.robustness_board(self.store, on_date=DAY)
        self.assertEqual(board["ratings"]["tight"], 1)  # type: ignore[index]


class EnhancementAccessTest(CapacityStage):
    def test_proposal_appraisal_arithmetic(self) -> None:
        proposal = enhancements.create_proposal(
            self.store,
            "sam",
            enhancements.ProposalDraft(
                "LOOP1",
                "Passing loop at Carden",
                "passing_loop",
                2,
                50000000,
                8000000,
                section_from="BRK",
                section_to="CRD",
            ),
        )
        self.assertEqual(proposal.benefit_cost_bp, 1600)
        self.assertEqual(proposal.payback_years_tenths, 63)
        self.assertEqual(proposal.cost_per_path_cents, 25000000)
        with self.assert_error("illegal_transition"):
            enhancements.set_proposal_status(self.store, "pat", "LOOP1", "approved")
        enhancements.set_proposal_status(self.store, "sam", "LOOP1", "appraised")
        approved = enhancements.set_proposal_status(
            self.store, "pat", "LOOP1", "approved"
        )
        self.assertEqual(approved.status, "approved")
        board = enhancements.proposal_board(self.store)
        self.assertEqual(board["approved_added_paths_per_hour"], 2)

    def test_access_trade_off_counted(self) -> None:
        access = enhancements.plan_access(
            self.store,
            "sam",
            "BRK",
            "CRD",
            access_date=DAY,
            start_min=540,
            end_min=660,
            reason="rail renewal",
        )
        self.assert_fields(
            access.to_dict(),
            paths_displaced=1,
            access_minutes=120,
            minutes_per_displaced_path=120,
            free_access=False,
        )
        enhancements.set_access_status(self.store, "pat", access.reference, "approved")
        completed = enhancements.set_access_status(
            self.store, "sam", access.reference, "completed"
        )
        self.assertEqual(completed.status, "completed")
        board = enhancements.access_board(self.store, on_date=DAY)
        self.assert_fields(board, access_minutes=120, paths_displaced=1)

    def test_digest_gathers_attention(self) -> None:
        digest = reports.digest(self.store, on_date=DAY)
        self.assertTrue(digest["partial"])
        self.assertEqual(digest["fragile_services"], 0)
        self.assertIn("ALP-BRK", digest["unallocated_sections"])  # type: ignore[arg-type]
        bottlenecks = reports.bottleneck_board(self.store, on_date=DAY)
        sections = bottlenecks["sections"]
        assert isinstance(sections, list)
        # BRK-CRD is fuller: one path of thirty beats one of thirty-six.
        self.assertEqual(sections[0]["section"], "BRK-CRD")

"""Terminal handling slots, shunting links/jobs and demurrage."""

from __future__ import annotations

from railora import crew, depots, terminal_ops
from railora.values import parse_clock
from railora_fixtures import WagonTestCase


class SlotTest(WagonTestCase):
    def create(self, capacity: int = 2) -> terminal_ops.HandlingSlot:
        return terminal_ops.create_slot(
            self.store,
            "sam",
            "ALPT",
            slot_date="2026-12-24",
            starts_min=parse_clock("08:00"),
            ends_min=parse_clock("12:00"),
            kind="loading",
            capacity_wagons=capacity,
        )

    def test_slot_booking_capacity_and_detail(self) -> None:
        slot = self.create(capacity=1)
        booking = terminal_ops.book_slot(self.store, "sam", slot.reference, "WAG1")
        self.assertEqual(booking.status, "booked")
        with self.assert_error("slot_full"):
            terminal_ops.book_slot(self.store, "sam", slot.reference, "WAG2")
        detail = terminal_ops.slot_detail(self.store, slot.reference)
        self.assertEqual(detail["booked_wagons"], 1)
        self.assertEqual(detail["free_wagons"], 0)
        self.assertEqual(len(detail["bookings"]), 1)  # type: ignore[arg-type]

    def test_same_kind_overlap_refused_other_kind_allowed(self) -> None:
        self.create()
        with self.assert_error("slot_overlap"):
            terminal_ops.create_slot(
                self.store,
                "sam",
                "ALPT",
                slot_date="2026-12-24",
                starts_min=parse_clock("10:00"),
                ends_min=parse_clock("14:00"),
                kind="loading",
                capacity_wagons=2,
            )
        other = terminal_ops.create_slot(
            self.store,
            "sam",
            "ALPT",
            slot_date="2026-12-24",
            starts_min=parse_clock("10:00"),
            ends_min=parse_clock("14:00"),
            kind="inspection",
            capacity_wagons=2,
        )
        self.assertEqual(other.kind, "inspection")

    def test_wagon_double_booking_refused(self) -> None:
        slot = self.create()
        terminal_ops.book_slot(self.store, "sam", slot.reference, "WAG1")
        other = terminal_ops.create_slot(
            self.store,
            "sam",
            "ALPT",
            slot_date="2026-12-24",
            starts_min=parse_clock("10:00"),
            ends_min=parse_clock("14:00"),
            kind="inspection",
            capacity_wagons=2,
        )
        with self.assert_error("wagon_slot_overlap"):
            terminal_ops.book_slot(self.store, "sam", other.reference, "WAG1")

    def test_booking_assignment_judged(self) -> None:
        leg = self.assign()
        slot = self.create()
        booking = terminal_ops.book_slot(
            self.store,
            "sam",
            slot.reference,
            "WAG1",
            assignment_reference=leg.reference,
        )
        self.assertEqual(booking.assignment_reference, leg.reference)
        other_slot = terminal_ops.create_slot(
            self.store,
            "sam",
            "CRDT",
            slot_date="2026-12-25",
            starts_min=parse_clock("08:00"),
            ends_min=parse_clock("12:00"),
            kind="unloading",
            capacity_wagons=2,
        )
        with self.assert_error("booking_assignment_wagon"):
            terminal_ops.book_slot(
                self.store,
                "sam",
                other_slot.reference,
                "WAG2",
                assignment_reference=leg.reference,
            )

    def test_booking_and_slot_lifecycle(self) -> None:
        slot = self.create()
        booking = terminal_ops.book_slot(self.store, "sam", slot.reference, "WAG1")
        with self.assert_error("slot_has_bookings"):
            terminal_ops.set_slot_status(self.store, "sam", slot.reference, "cancelled")
        done = terminal_ops.transition_booking(self.store, "pat", booking.reference, "completed")
        self.assertEqual(done.closed_by, "pat")
        cancelled = terminal_ops.set_slot_status(self.store, "sam", slot.reference, "cancelled")
        self.assertEqual(cancelled.status, "cancelled")
        with self.assert_error("slot_not_open"):
            terminal_ops.book_slot(self.store, "sam", slot.reference, "WAG2")


class ShuntTest(WagonTestCase):
    def setUp(self) -> None:
        super().setUp()
        depots.add_depot(self.store, "sam", "ALPD", station_code="ALP", name="Alpine Depot")
        self.link = terminal_ops.add_link(
            self.store,
            "sam",
            "ALPT",
            "DEP1",
            name="Depot link",
            capacity_wagons=1,
            depot_code="ALPD",
            max_length_m=20,
        )
        for code, role in (("DRV1", "driver"), ("SHU1", "shunter")):
            crew.add_member(self.store, "sam", code, f"Name {code}", role=role, home_station="ALP")
            crew.qualify(self.store, "sam", code, "ALP")

    def plan(self, unit: str = "WAG1", **kwargs: object) -> terminal_ops.ShuntJob:
        defaults: dict[str, object] = {
            "direction": "outbound",
            "planned_on": "2026-12-24",
            "starts_min": parse_clock("09:00"),
            "ends_min": parse_clock("10:00"),
            "driver_code": "DRV1",
            "shunter_code": "SHU1",
        }
        draft = terminal_ops.JobDraft(unit_code=unit, **{**defaults, **kwargs})  # type: ignore[arg-type]
        return terminal_ops.plan_job(self.store, "sam", self.link.reference, draft)

    def test_job_lifecycle_second_person(self) -> None:
        job = self.plan()
        with self.assert_error("segregation_of_duties"):
            terminal_ops.transition_job(self.store, "sam", job.reference, "authorised")
        authorised = terminal_ops.transition_job(self.store, "pat", job.reference, "authorised")
        self.assertEqual(authorised.authorised_by, "pat")
        completed = terminal_ops.transition_job(self.store, "pat", job.reference, "completed")
        self.assertEqual(completed.status, "completed")
        presented = completed.to_dict()
        self.assertEqual(presented["starts"], "09:00")
        self.assertEqual(presented["minutes"], 60)

    def test_link_capacity_and_crew_overlap(self) -> None:
        self.plan()
        with self.assert_error("shunt_link_capacity"):
            self.plan("WAG2")

    def test_unqualified_crew_refused(self) -> None:
        crew.add_member(self.store, "sam", "DRV2", "Name DRV2", role="driver", home_station="CRD")
        with self.assert_error("shunt_crew_unqualified"):
            self.plan(driver_code="DRV2")
        with self.assert_error("shunt_crew_role"):
            self.plan(driver_code="SHU1")

    def test_link_close_blocked_by_live_jobs(self) -> None:
        self.plan()
        with self.assert_error("link_has_jobs"):
            terminal_ops.set_link_status(self.store, "sam", self.link.reference, "closed")

    def test_terminal_board(self) -> None:
        self.plan()
        terminal_ops.create_slot(
            self.store,
            "sam",
            "ALPT",
            slot_date="2026-12-24",
            starts_min=parse_clock("08:00"),
            ends_min=parse_clock("12:00"),
            kind="loading",
            capacity_wagons=4,
        )
        board = terminal_ops.terminal_board(self.store, "ALPT", "2026-12-24")
        self.assertEqual(board["slot_capacity_wagons"], 4)
        self.assertEqual(len(board["shunt_jobs"]), 1)  # type: ignore[arg-type]
        self.assertTrue(board["partial"])


class DemurrageTest(WagonTestCase):
    def test_quote_counts_chargeable_days(self) -> None:
        leg = self.run_assignment(release="2026-12-30")
        quote = terminal_ops.demurrage_quote(leg, free_days=2, rate_cents_per_day=2500)
        self.assertEqual(quote["dwell_days"], 5)
        self.assertEqual(quote["chargeable_days"], 3)
        self.assertEqual(quote["amount_cents"], 7500)
        self.assertEqual(quote["amount"], "75.00")

    def test_assess_once_and_settle(self) -> None:
        leg = self.run_assignment(release="2026-12-30")
        assessed = terminal_ops.assess_demurrage(
            self.store, "sam", leg.reference, assessed_on="2026-12-31"
        )
        self.assertEqual(assessed.amount_cents, 7500)
        self.assertEqual(assessed.to_dict()["amount"], "75.00")
        with self.assert_error("demurrage_already_assessed"):
            terminal_ops.assess_demurrage(self.store, "sam", leg.reference)
        settled = terminal_ops.transition_demurrage(
            self.store, "pat", assessed.reference, "settled", note="paid"
        )
        self.assertEqual(settled.status, "settled")

    def test_waiver_second_person_with_reason(self) -> None:
        leg = self.run_assignment(release="2026-12-30")
        assessed = terminal_ops.assess_demurrage(self.store, "sam", leg.reference)
        with self.assert_error("demurrage_waiver_reason"):
            terminal_ops.transition_demurrage(self.store, "pat", assessed.reference, "waived")
        with self.assert_error("segregation_of_duties"):
            terminal_ops.transition_demurrage(
                self.store, "sam", assessed.reference, "waived", note="goodwill"
            )
        waived = terminal_ops.transition_demurrage(
            self.store, "pat", assessed.reference, "waived", note="terminal delay"
        )
        self.assertEqual(waived.status, "waived")

    def test_unreleased_cannot_assess(self) -> None:
        leg = self.assign()
        with self.assert_error("demurrage_not_released"):
            terminal_ops.assess_demurrage(self.store, "sam", leg.reference)
        with self.assert_error("demurrage_not_arrived"):
            terminal_ops.demurrage_quote(leg)

    def test_inside_free_days_no_charge(self) -> None:
        leg = self.run_assignment(release="2026-12-27")
        assessed = terminal_ops.assess_demurrage(self.store, "sam", leg.reference)
        self.assertEqual(assessed.chargeable_days, 0)
        self.assertEqual(assessed.amount_cents, 0)

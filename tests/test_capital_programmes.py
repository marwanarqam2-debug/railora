"""Capital programmes, year budgets, tranches and appraisal maths."""

from __future__ import annotations

from railora import capital
from railora import capital_funding as funding
from railora_fixtures import CapitalTestCase


class AppraisalMathsTest(CapitalTestCase):
    def test_present_value_exact(self) -> None:
        self.assertEqual(capital.present_value_cents(10000, 0, 350), 10000)
        self.assertEqual(capital.present_value_cents(10000, 5, 0), 10000)
        # 100.00 in one year at 10% is 90.91 to the cent.
        self.assertEqual(capital.present_value_cents(10000, 1, 1000), 9091)
        self.assertLess(
            capital.present_value_cents(10000, 10, 350),
            capital.present_value_cents(10000, 5, 350),
        )

    def test_annuity_and_ratios(self) -> None:
        annuity = capital.annuity_present_value_cents(10000, 3, 0)
        self.assertEqual(annuity, 30000)
        self.assertEqual(capital.benefit_cost_tenths(20000, 10000), 20)
        self.assertEqual(capital.benefit_cost_tenths(10000, 0), 0)
        self.assertEqual(capital.payback_years_tenths(10000, 4000), 25)
        self.assertIsNone(capital.payback_years_tenths(10000, 0))


class ProgrammeTest(CapitalTestCase):
    def test_fixture_programme_presented(self) -> None:
        programme = capital.get_programme(self.store, "CP27")
        self.assertEqual(programme.status, "active")
        self.assertEqual(programme.span_years, 2)
        self.assertEqual(programme.years_budgeted, 2)
        self.assertEqual(programme.budget_cents, 1_000_000_00)
        self.assertEqual(programme.to_dict()["budget"], "1000000.00")

    def test_create_refusals(self) -> None:
        with self.assert_error("programme_exists"):
            capital.create_programme(
                self.store,
                "sam",
                "CP27",
                name="Again",
                starts_year=2027,
                ends_year=2028,
            )
        with self.assert_error("programme_span"):
            capital.create_programme(
                self.store,
                "sam",
                "CPX",
                name="Backwards",
                starts_year=2030,
                ends_year=2029,
            )
        with self.assert_error("programme_span"):
            capital.create_programme(
                self.store,
                "sam",
                "CPY",
                name="Too long",
                starts_year=2027,
                ends_year=2070,
            )

    def test_approval_needs_years_and_second_person(self) -> None:
        capital.create_programme(
            self.store,
            "sam",
            "CP30",
            name="Later",
            starts_year=2030,
            ends_year=2031,
        )
        with self.assert_error("segregation_of_duties"):
            capital.set_programme_status(self.store, "sam", "CP30", "active")
        with self.assert_error("programme_years_missing"):
            capital.set_programme_status(self.store, "pat", "CP30", "active")
        capital.set_year_budget(self.store, "sam", "CP30", 2030, budget_cents=100)
        capital.set_year_budget(self.store, "sam", "CP30", 2031, budget_cents=100)
        approved = capital.set_programme_status(self.store, "pat", "CP30", "active")
        self.assertEqual(approved.approved_by, "pat")
        with self.assert_error("illegal_transition"):
            capital.set_programme_status(self.store, "pat", "CP30", "active")

    def test_close_refuses_open_candidates(self) -> None:
        self.candidate()
        with self.assert_error("programme_open_candidates"):
            capital.set_programme_status(
                self.store, "pat", "CP27", "closed", on_date="2028-12-31"
            )

    def test_list_filter(self) -> None:
        self.assertEqual(
            [p.code for p in capital.list_programmes(self.store, status="active")],
            ["CP27"],
        )
        self.assertEqual(capital.list_programmes(self.store, status="draft"), [])


class YearBudgetTest(CapitalTestCase):
    def test_contingency_and_headroom(self) -> None:
        year = capital.get_year(self.store, "CP27", 2027)
        self.assertEqual(year.contingency_cents, 50_000_00)
        self.assertEqual(year.allocatable_cents, 450_000_00)
        self.assertEqual(year.headroom_cents, 450_000_00)
        self.assertEqual(year.funded_cents, 400_000_00)
        presented = year.to_dict()
        self.assertEqual(presented["headroom"], "450000.00")
        self.assertFalse(presented["over_allocated"])

    def test_budget_outside_span_refused(self) -> None:
        with self.assert_error("programme_year_outside"):
            capital.set_year_budget(self.store, "sam", "CP27", 2035, budget_cents=100)

    def test_restate_and_freeze(self) -> None:
        restated = capital.set_year_budget(
            self.store,
            "sam",
            "CP27",
            2027,
            budget_cents=600_000_00,
            contingency_bp=500,
        )
        self.assertEqual(restated.contingency_cents, 30_000_00)
        frozen = capital.set_year_status(self.store, "sam", "CP27", 2027, "frozen")
        self.assertEqual(frozen.status, "frozen")
        with self.assert_error("programme_year_frozen"):
            capital.set_year_budget(self.store, "sam", "CP27", 2027, budget_cents=1)
        reopened = capital.set_year_status(self.store, "sam", "CP27", 2027, "planned")
        self.assertEqual(reopened.status, "planned")
        capital.set_year_status(self.store, "sam", "CP27", 2027, "closed")
        with self.assert_error("illegal_transition"):
            capital.set_year_status(self.store, "sam", "CP27", 2027, "planned")

    def test_reprofile_moves_budget_between_years(self) -> None:
        moved = capital.reprofile_budget(
            self.store,
            "sam",
            "CP27",
            from_year=2027,
            to_year=2028,
            amount_cents=100_000_00,
            reason="rail renewal slipped",
        )
        self.assertEqual(moved["moved_cents"], 100_000_00)
        self.assertEqual(moved["reason"], "rail renewal slipped")
        self.assertEqual(
            capital.get_year(self.store, "CP27", 2027).budget_cents, 400_000_00
        )
        self.assertEqual(
            capital.get_year(self.store, "CP27", 2028).budget_cents, 600_000_00
        )

    def test_reprofile_refusals(self) -> None:
        with self.assert_error("reprofile_same_year"):
            capital.reprofile_budget(
                self.store,
                "sam",
                "CP27",
                from_year=2027,
                to_year=2027,
                amount_cents=100,
            )
        candidate = self.approved_candidate()
        self.allocate(candidate, 100_000_00)
        with self.assert_error("reprofile_below_allocated"):
            capital.reprofile_budget(
                self.store,
                "sam",
                "CP27",
                from_year=2027,
                to_year=2028,
                amount_cents=450_000_00,
            )
        capital.set_year_status(self.store, "sam", "CP27", 2028, "frozen")
        with self.assert_error("programme_year_frozen"):
            capital.reprofile_budget(
                self.store,
                "sam",
                "CP27",
                from_year=2027,
                to_year=2028,
                amount_cents=100,
            )

    def test_missing_year_named(self) -> None:
        with self.assert_error("programme_year_not_found"):
            capital.get_year(self.store, "CP27", 2035)


class TrancheTest(CapitalTestCase):
    def test_pledge_confirm_draw(self) -> None:
        tranche = funding.pledge_tranche(
            self.store,
            "sam",
            funding.TrancheDraft("CP27", 2028, "loan", 100_000_00),
        )
        self.assertEqual(tranche.status, "pledged")
        with self.assert_error("segregation_of_duties"):
            funding.set_tranche_status(
                self.store, "sam", tranche.reference, "confirmed"
            )
        confirmed = funding.set_tranche_status(
            self.store, "pat", tranche.reference, "confirmed"
        )
        self.assertEqual(confirmed.confirmed_by, "pat")
        drawn = funding.set_tranche_status(
            self.store, "sam", tranche.reference, "drawn"
        )
        self.assertEqual(drawn.status, "drawn")
        with self.assert_error("illegal_transition"):
            funding.set_tranche_status(
                self.store, "sam", tranche.reference, "cancelled"
            )

    def test_pledge_refusals(self) -> None:
        with self.assert_error("programme_year_not_found"):
            funding.pledge_tranche(
                self.store, "sam", funding.TrancheDraft("CP27", 2035, "grant", 100)
            )
        capital.set_year_status(self.store, "sam", "CP27", 2028, "closed")
        with self.assert_error("programme_year_closed"):
            funding.pledge_tranche(
                self.store, "sam", funding.TrancheDraft("CP27", 2028, "grant", 100)
            )

    def test_board_gathers_years_and_money(self) -> None:
        board = funding.programme_board(self.store, "CP27")
        self.assertEqual(board["budget_cents"], 1_000_000_00)
        self.assertEqual(board["funded_cents"], 400_000_00)
        self.assertEqual(board["funding_gap_cents"], 600_000_00)
        self.assertEqual(len(board["years"]), 2)  # type: ignore[arg-type]
        self.assertFalse(board["partial"])

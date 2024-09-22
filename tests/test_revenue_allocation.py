"""Operator allocation, forecasts, evasion and revenue boards."""

from __future__ import annotations

from railora import revenue_allocation as allocation
from railora import revenue_reports as reports
from railora_fixtures import DAY, RevenueTestCase

DEC = ("2026-12-01", "2026-12-31")


class AllocationTest(RevenueTestCase):
    def test_run_splits_retained_revenue_exactly(self) -> None:
        self.add_operators()
        self.sell()
        self.sell()
        run = allocation.build_run(self.store, "sam", *DEC)
        self.assertEqual(run.total_cents, 2200)
        detail = allocation.run_detail(self.store, run.reference)
        lines = {line["operator_code"]: line["amount_cents"] for line in detail["lines"]}  # type: ignore[union-attr]
        self.assertEqual(lines, {"HOME": 1540, "NEIGH": 660})
        self.assertTrue(run.balanced)

    def test_split_remainder_goes_to_largest_share(self) -> None:
        lines = allocation.split_cents(101, [("A", 7000), ("B", 3000)])
        self.assertEqual(sum(amount for _c, _s, amount in lines), 101)
        self.assertEqual(lines[0][2], 71)

    def test_incomplete_shares_refuse_a_run(self) -> None:
        allocation.create_operator(self.store, "sam", "HOME", name="Home")
        agreement = allocation.create_agreement(
            self.store,
            "sam",
            allocation.AgreementDraft(
                operator_code="HOME",
                share_bp=7000,
                valid_from="2026-01-01",
                valid_to="2027-12-31",
            ),
        )
        allocation.set_agreement_status(self.store, "pat", agreement.reference, "active")
        with self.assert_error("allocation_shares_incomplete"):
            allocation.build_run(self.store, "sam", *DEC)

    def test_no_agreements_refuse_a_run(self) -> None:
        with self.assert_error("allocation_no_agreements"):
            allocation.build_run(self.store, "sam", *DEC)

    def test_overlapping_agreement_refused(self) -> None:
        self.add_operators()
        second = allocation.create_agreement(
            self.store,
            "sam",
            allocation.AgreementDraft(
                operator_code="HOME",
                share_bp=1000,
                valid_from="2027-06-01",
                valid_to="2027-12-31",
            ),
        )
        with self.assert_error("agreement_overlap"):
            allocation.set_agreement_status(self.store, "pat", second.reference, "active")

    def test_run_approval_and_settlement(self) -> None:
        self.add_operators()
        self.sell()
        run = allocation.build_run(self.store, "sam", *DEC)
        with self.assert_error("segregation_of_duties"):
            allocation.set_run_status(self.store, "sam", run.reference, "approved")
        allocation.set_run_status(self.store, "pat", run.reference, "approved")
        settled = allocation.set_run_status(
            self.store, "sam", run.reference, "settled", on_date=DAY
        )
        self.assertEqual(settled.settled_on, DAY)
        operator = allocation.get_operator(self.store, "HOME")
        self.assertEqual(operator.allocated_cents, 770)

    def test_operator_deactivation_guard(self) -> None:
        self.add_operators()
        with self.assert_error("operator_agreements_live"):
            allocation.set_operator_status(self.store, "sam", "HOME", "inactive")

    def test_leg_agreement_names_both_stations(self) -> None:
        allocation.create_operator(self.store, "sam", "HOME", name="Home")
        with self.assert_error("agreement_leg"):
            allocation.create_agreement(
                self.store,
                "sam",
                allocation.AgreementDraft(
                    operator_code="HOME",
                    share_bp=1000,
                    valid_from="2026-01-01",
                    valid_to="2027-12-31",
                    origin_code="ALP",
                ),
            )


class ForecastTest(RevenueTestCase):
    def test_forecast_judged_against_actuals(self) -> None:
        self.sell()
        forecast = allocation.create_forecast(
            self.store,
            "sam",
            allocation.ForecastDraft(
                period_from=DEC[0],
                period_to=DEC[1],
                basis="trend",
                expected_tickets=1,
                expected_cents=1000,
                confidence_bp=8000,
            ),
        )
        allocation.set_forecast_status(self.store, "sam", forecast.reference, "published")
        view = allocation.forecast_view(self.store, forecast.reference)
        self.assert_fields(
            view,
            actual_cents=1100,
            variance_cents=100,
            accuracy_bp=9000,
            confidence_met=True,
        )

    def test_forecast_board_flags_missed_confidence(self) -> None:
        forecast = allocation.create_forecast(
            self.store,
            "sam",
            allocation.ForecastDraft(
                period_from=DEC[0],
                period_to=DEC[1],
                basis="manual",
                expected_tickets=100,
                expected_cents=100000,
                confidence_bp=9000,
            ),
        )
        allocation.set_forecast_status(self.store, "sam", forecast.reference, "published")
        board = reports.forecast_board(self.store, on_date=DAY)
        self.assertEqual(board["confidence_missed"], [forecast.reference])
        self.assertTrue(board["partial"])


class EvasionTest(RevenueTestCase):
    def survey(self, **kwargs: object) -> allocation.EvasionSurvey:
        defaults: dict[str, object] = {
            "surveyed_on": DAY,
            "checked_count": 100,
            "invalid_count": 5,
            "average_fare_cents": 800,
            "station_code": "ALP",
        }
        return allocation.record_survey(
            self.store,
            "sam",
            allocation.SurveyDraft(**{**defaults, **kwargs}),  # type: ignore[arg-type]
        )

    def test_survey_rates_and_loss(self) -> None:
        survey = self.survey()
        self.assertEqual(survey.invalid_rate_bp, 500)
        self.assertEqual(survey.estimated_loss_cents, 4000)

    def test_invalid_above_checked_refused(self) -> None:
        with self.assert_error("survey_invalid_above_checked"):
            self.survey(invalid_count=101)

    def test_evasion_board_estimates_leakage(self) -> None:
        self.sell()
        survey = self.survey()
        allocation.set_survey_status(self.store, "sam", survey.reference, "accepted")
        board = reports.evasion_board(self.store, *DEC)
        self.assert_fields(board, invalid_rate_bp=500, survey_checked=100)
        # Retained 1100 scaled by 5/95.
        self.assertEqual(board["estimated_leakage_cents"], 57)
        self.assertTrue(board["partial"])


class BoardTest(RevenueTestCase):
    def test_catalogue_board(self) -> None:
        board = reports.catalogue_board(self.store, on_date=DAY)
        self.assertEqual(board["by_status"], {"active": 1})
        self.assertEqual(board["average_discount_bp"], 2000)
        self.assertFalse(board["partial"])

    def test_yield_board(self) -> None:
        self.sell()
        self.sell()
        board = reports.yield_board(self.store, *DEC)
        self.assert_fields(board, retained_cents=2200, tickets=2, average_fare_cents=1100)

    def test_refund_exposure(self) -> None:
        self.sell()
        board = reports.refund_exposure(self.store, on_date="2026-12-01")
        self.assert_fields(board, future_sold_tickets=1, refundable_exposure_cents=1100)

    def test_quota_and_corporate_boards(self) -> None:
        from railora import revenue_corporate as corporate
        from railora import revenue_quotas as quotas

        quotas.create_quota(
            self.store,
            "sam",
            quotas.QuotaDraft(
                catalogue_code="ADV21",
                service_code="IC1",
                service_date=DAY,
                quota_seats=1,
            ),
        )
        self.sell()
        quota_board = reports.quota_board(self.store, on_date=DAY)
        self.assertEqual(len(quota_board["exhausted"]), 1)  # type: ignore[arg-type]
        corporate.raise_charge(self.store, "sam", "ACME", amount_cents=500, charged_on="2026-11-01")
        corp_board = reports.corporate_board(self.store, on_date=DAY)
        self.assertEqual(corp_board["overdue_pending_charges"], 1)

    def test_allocation_board_shares(self) -> None:
        board = reports.allocation_board(self.store, on_date=DAY)
        self.assertFalse(board["shares_complete"])
        self.add_operators()
        board = reports.allocation_board(self.store, on_date=DAY)
        self.assert_fields(board, covering_share_bp=10000, shares_complete=True)

    def test_revenue_mix(self) -> None:
        self.sell()
        mix = reports.revenue_mix(self.store, *DEC)
        self.assertEqual(mix["total_cents"], 1100)
        streams = {row["stream"]: row["share_bp"] for row in mix["streams"]}  # type: ignore[union-attr]
        self.assertEqual(streams["tickets_retained"], 10000)

"""Weather operations lifecycles: clone, chain, expiry, seasons."""

from __future__ import annotations

from railora import weather_activations as activations
from railora import weather_coverage as coverage
from railora import weather_reports as reports
from railora import weather_scenarios as scenarios
from railora import weather_seasons as seasons
from railora.values import parse_clock
from railora_fixtures import DAY
from test_weather import WeatherTestCase


class ClonePlanTests(WeatherTestCase):
    def test_clone_carries_thresholds_response_and_checklist(self) -> None:
        plan = self.plan_leaf_season("LEAF26")
        self.sand_item(plan, title="Stock sand at Alpine")
        self.sand_item(plan, title="Order railhead gel", due_on="2026-09-20")
        cloned = seasons.clone_plan(
            self.store,
            "sam",
            plan.code,
            "LEAF27",
            valid_from="2027-10-01",
            valid_to="2027-12-31",
        )
        self.assertEqual(cloned["source"], "LEAF26")
        self.assertEqual(cloned["checklist_copied_total"], 2)
        clone = seasons.get_plan(self.store, "LEAF27")
        self.assertEqual(clone.kind, "leaf_fall")
        self.assertEqual(clone.status, "draft")
        self.assertEqual(clone.adhesion_risk_at_least, 70)
        self.assertEqual(clone.speed_cap_kmh, 65)
        self.assertEqual(clone.extra_minutes_per_leg, 3)
        self.assertEqual(clone.treatment_interval_days, 2)
        items = seasons.list_checklist(self.store, plan_code="LEAF27")
        self.assertEqual(items[0].title, "Stock sand at Alpine")
        self.assertEqual(items[0].due_on, "2027-09-15")
        self.assertEqual(items[1].due_on, "2027-09-20")
        self.assertTrue(all(item.status == "open" for item in items))

    def test_clone_without_checklist_and_cli(self) -> None:
        plan = self.plan_leaf_season("WINTER26")
        cloned = seasons.clone_plan(
            self.store,
            "sam",
            plan.code,
            "WINTER27",
            valid_from="2027-10-01",
            valid_to="2027-12-31",
            copy_checklist=False,
        )
        self.assertEqual(cloned["checklist_copied_total"], 0)
        self.assertEqual(seasons.list_checklist(self.store, plan_code="WINTER27"), [])
        cli_clone = self.cli_ok(
            "weather",
            "season-clone",
            plan.code,
            "WINTER28",
            "--valid-from",
            "2028-10-01",
            "--valid-to",
            "2028-12-31",
        )
        self.assertEqual(cli_clone["clone"]["code"], "WINTER28")  # type: ignore[index]
        self.assertEqual(seasons.get_plan(self.store, "WINTER28").status, "draft")


class ReadingChainTests(WeatherTestCase):
    def test_forecast_supersede_chain_walks_both_ways(self) -> None:
        first = self.reading(kind="forecast", adhesion_risk=60)
        second = self.reading(kind="forecast", adhesion_risk=75, supersedes=first.reference)
        third = self.reading(kind="forecast", adhesion_risk=88, supersedes=second.reference)
        chain = reports.reading_chain(self.store, second.reference)
        self.assertEqual(chain["links"], 3)
        self.assertEqual(chain["current"], third.reference)
        self.assertEqual(chain["phenomenon"], "leaf_fall")
        self.assertEqual(chain["place"], "ALP-BRK")
        entries = chain["chain"]
        self.assertEqual(entries[0]["reference"], first.reference)  # type: ignore[index]
        self.assertEqual(entries[0]["status"], "superseded")  # type: ignore[index]
        self.assertEqual(entries[0]["recommended_limit_kmh"], 65)  # type: ignore[index]
        self.assertEqual(entries[1]["recommended_limit_kmh"], 55)  # type: ignore[index]
        self.assertEqual(entries[2]["recommended_limit_kmh"], 45)  # type: ignore[index]
        self.assertEqual(entries[2]["status"], "active")  # type: ignore[index]
        self.assertFalse(chain["partial"])
        from_first = reports.reading_chain(self.store, first.reference)
        self.assertEqual(from_first["links"], 3)
        self.assertEqual(from_first["current"], third.reference)
        cli_chain = self.cli_ok("weather", "reading-chain", third.reference)
        self.assertEqual(cli_chain["links"], 3)

    def test_single_reading_chain_is_itself(self) -> None:
        reading = self.reading(adhesion_risk=72)
        chain = reports.reading_chain(self.store, reading.reference)
        self.assertEqual(chain["links"], 1)
        self.assertEqual(chain["current"], reading.reference)
        self.assertFalse(chain["partial"])


class ExpiryDigestTests(WeatherTestCase):
    def test_expiry_digest_names_restrictions_and_seasons(self) -> None:
        leaf = self.reading(adhesion_risk=81)
        restriction = self.restrict(leaf, limit_kmh=55)
        plan = self.plan_leaf_season("EXPIRY26")
        self.activate(plan, at="06:10", reason="expiry horizon check")
        digest = coverage.expiry_digest(self.store, DAY, horizon_days=7)
        self.assertEqual(digest["horizon_end"], "2026-12-31")
        expiring = digest["expiring_restrictions"]
        self.assertEqual(len(expiring), 1)  # type: ignore[arg-type]
        self.assertEqual(expiring[0]["reference"], restriction.reference)  # type: ignore[index]
        self.assertEqual(expiring[0]["days_left"], 0)  # type: ignore[index]
        ending = digest["ending_activations"]
        self.assertEqual(len(ending), 1)  # type: ignore[arg-type]
        self.assertEqual(ending[0]["plan"], "EXPIRY26")  # type: ignore[index]
        self.assertEqual(ending[0]["days_left"], 7)  # type: ignore[index]
        self.assertTrue(digest["partial"])
        cli_digest = self.cli_partial("weather", "expiry", "--on", DAY, "--horizon-days", "7")
        self.assertEqual(cli_digest["horizon_days"], 7)

    def test_expiry_digest_quiet_outside_horizon(self) -> None:
        digest = coverage.expiry_digest(self.store, "2026-11-01", horizon_days=7)
        self.assertEqual(digest["expiring_restrictions"], [])
        self.assertEqual(digest["ending_activations"], [])
        self.assertFalse(digest["partial"])


class SeasonLifecycleTests(WeatherTestCase):
    def test_full_leaf_fall_season_lifecycle(self) -> None:
        plan = self.draft_plan("SEASON26")
        applied = seasons.apply_checklist_template(self.store, "sam", plan.code, owner="sam")
        self.assertEqual(applied["created_total"], 6)
        for item in seasons.list_checklist(self.store, plan_code=plan.code):
            seasons.settle_checklist_item(
                self.store, "sam", item.reference, "done", on_date="2026-09-30"
            )
        seasons.transition_plan(self.store, "pat", plan.code, "active")
        reading = self.reading(adhesion_risk=86)
        activation = self.activate(plan, at="06:40", reading_reference=reading.reference)
        self.assertEqual(activation.status, "active")
        variant = scenarios.seasonal_variant(self.store, DAY)
        self.assertEqual(variant["activations"], [activation.reference])
        briefing = scenarios.morning_briefing(self.store, DAY)
        self.assertEqual(briefing["seasonal_activations"], [activation.reference])
        ended = activations.end_activation(
            self.store,
            "pat",
            activation.reference,
            ended_on=DAY,
            ended_min=parse_clock("20:15"),
        )
        self.assertEqual(ended.status, "ended")
        cloned = seasons.clone_plan(
            self.store,
            "sam",
            plan.code,
            "SEASON27",
            valid_from="2027-10-01",
            valid_to="2027-12-31",
        )
        self.assertEqual(cloned["checklist_copied_total"], 6)
        seasons.transition_plan(self.store, "pat", plan.code, "retired")
        self.assertEqual(seasons.get_plan(self.store, plan.code).status, "retired")


class TreatmentLifecycleTests(WeatherTestCase):
    def test_proposal_to_completed_run_clears_the_gap(self) -> None:
        from railora import weather_treatment as treatment

        self.reading(adhesion_risk=88)
        self.add_dmu()
        self.add_driver()
        proposal = scenarios.treatment_proposal(self.store, DAY)
        entry = proposal["proposals"][0]  # type: ignore[index]
        self.assertTrue(entry["proposable"])
        run = treatment.plan_run(
            self.store,
            "sam",
            "ALP",
            "BRK",
            kind=str(entry["kind"]),
            run_on=str(entry["run_on"]),
            start_min=parse_clock("04:00"),
            end_min=parse_clock("06:00"),
            unit_code=str(entry["unit"]),
            driver_code=str(entry["driver"]),
        )
        treatment.transition_run(self.store, "pat", run.reference, "authorised")
        completed = treatment.transition_run(
            self.store,
            "pat",
            run.reference,
            "completed",
            completed_end_min=parse_clock("05:40"),
            sand_kg=650,
        )
        self.assertEqual(completed.sand_kg, 650)
        self.assertEqual(completed.status, "completed")
        state = treatment.adhesion_state(
            self.store, "ALP", "BRK", on_date="2026-12-25", at_min=parse_clock("09:00")
        )
        self.assertTrue(state["treated"])
        self.assertLess(state["residual_risk"], state["base_risk"])  # type: ignore[arg-type]

    def test_closure_lifecycle_with_disruption_and_possession(self) -> None:
        from railora import weather_restrictions as restrictions

        flood = self.flood()
        closure = self.restrict(
            flood,
            limit_kmh=None,
            closure=True,
            reason="washout",
            declare_disruption=True,
            propose_possession=True,
        )
        self.assertEqual(closure.kind, "closure")
        self.assertIsNotNone(closure.disruption_reference)
        self.assertIsNotNone(closure.possession_id)
        briefing = scenarios.morning_briefing(self.store, DAY)
        self.assertEqual(briefing["closures_in_force"], [closure.reference])
        alerts = scenarios.alert_digest(self.store, DAY)
        self.assertEqual(alerts["alerts"][0]["level"], "closure")  # type: ignore[index]
        lifted = restrictions.lift_restriction(
            self.store,
            "pat",
            closure.reference,
            on_date=DAY,
            at_min=parse_clock("16:00"),
            note="inspected and reopened",
            resolve_disruption=True,
        )
        self.assertEqual(lifted.status, "lifted")
        recovery = scenarios.recovery_judging(self.store, DAY, at_min=parse_clock("16:30"))
        self.assertEqual(recovery["in_force"], 0)


class DiaryTests(WeatherTestCase):
    def seed_diary_day(self) -> None:

        leaf = self.reading(adhesion_risk=84)
        self.restrict(leaf, limit_kmh=55)
        self.report("weather", "major", 25, "leaf-fall slipping")
        self.completed_sanding(start="04:35", end="05:30", completed_end="05:20", sand_kg=485)

    def test_daily_diary_and_weekly_summary(self) -> None:
        from railora import weather_diary as diary

        self.seed_diary_day()
        entry = diary.daily_diary(self.store, DAY)
        self.assertEqual(entry["on_date"], DAY)
        self.assertEqual(len(entry["readings"]), 1)  # type: ignore[arg-type]
        self.assertEqual(entry["readings"][0]["phenomenon"], "leaf_fall")  # type: ignore[index]
        self.assertEqual(len(entry["restrictions_imposed"]), 1)  # type: ignore[arg-type]
        self.assertEqual(entry["closures_imposed"], [])
        self.assertEqual(len(entry["treatment_completed"]), 1)  # type: ignore[arg-type]
        self.assertEqual(entry["sand_kg_laid"], 485)
        self.assertEqual(entry["weather_delay_minutes"], 25)
        weekly = diary.weekly_summary(self.store, DAY)
        self.assertEqual(weekly["from"], "2026-12-18")
        self.assertEqual(weekly["to"], DAY)
        self.assertEqual(weekly["readings_total"], 1)
        self.assertEqual(weekly["treatment_total"], 1)
        self.assertEqual(weekly["sand_kg_total"], 485)
        self.assertEqual(weekly["weather_delay_total"], 25)
        self.assertEqual(weekly["worst_day"], DAY)
        cli_diary = self.cli_partial("weather", "diary", "--on", DAY)
        self.assertTrue(cli_diary["partial"])
        self.assertEqual(cli_diary["sand_kg_laid"], 485)
        cli_weekly = self.cli_partial("weather", "weekly", "--on", DAY)
        self.assertEqual(cli_weekly["worst_day"], DAY)

    def test_season_review_and_place_histories(self) -> None:
        from railora import weather_diary as diary

        self.seed_diary_day()
        plan = self.plan_leaf_season("DIARY26")
        item = self.sand_item(plan, title="Diary sand stock")
        seasons.settle_checklist_item(
            self.store, "sam", item.reference, "done", on_date="2026-09-30"
        )
        self.activate(plan, at="06:20", reason="diary season review")
        review = diary.season_review(self.store, plan.code)
        self.assertEqual(review["plan"], "DIARY26")
        self.assertEqual(review["activations"], 1)
        self.assertEqual(review["manual_activations"], 1)
        self.assertEqual(review["checklist_done"], 1)
        self.assertEqual(review["readiness_percent"], 100.0)
        self.assertEqual(review["treatment_completed_in_season"], 1)
        self.assertEqual(review["sand_kg_in_season"], 485)
        section = diary.section_history(
            self.store, "ALP", "BRK", from_date="2026-12-01", to_date=DAY
        )
        self.assertEqual(section["section"], "ALP-BRK")
        self.assertEqual(section["readings"], 1)
        self.assertEqual(section["restrictions"], 1)
        self.assertEqual(section["closures"], 0)
        station = diary.station_history(self.store, "BRK", from_date="2026-12-01", to_date=DAY)
        self.assertEqual(station["station"], "BRK")
        self.assertEqual(station["restrictions_touching"], 1)
        cli_review = self.cli_ok("weather", "season-review", plan.code)
        self.assertEqual(cli_review["plan"], "DIARY26")
        cli_section = self.cli_ok(
            "weather", "section-history", "ALP", "BRK", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(cli_section["section"], "ALP-BRK")
        cli_station = self.cli_ok(
            "weather", "station-history", "BRK", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(cli_station["station"], "BRK")


class SandStockTests(WeatherTestCase):
    def test_sand_ledger_reconciles_with_treatment(self) -> None:
        from railora import weather_sand as sand
        from railora.errors import ConflictError, ValidationError

        store_row = sand.register_store(self.store, "sam", "BRK", capacity_kg=5000, reorder_kg=1000)
        self.assertEqual(store_row.station_code, "BRK")
        with self.assertRaises(ConflictError):
            sand.register_store(self.store, "sam", "BRK", capacity_kg=4000, reorder_kg=500)
        delivery = sand.deliver(
            self.store, "sam", "BRK", quantity_kg=3000, moved_on=DAY, note="winter order"
        )
        self.assertEqual(delivery.kind, "delivery")
        self.assertEqual(sand.balance_kg(self.store, "BRK"), 3000)
        with self.assertRaises(ConflictError):
            sand.deliver(self.store, "sam", "BRK", quantity_kg=2500, moved_on=DAY)
        with self.assertRaises(ConflictError):
            sand.issue(self.store, "sam", "BRK", quantity_kg=3500, moved_on=DAY)
        run = self.completed_sanding(start="03:40", end="04:40", completed_end="04:25", sand_kg=620)
        with self.assertRaises(ValidationError):
            sand.issue(
                self.store,
                "sam",
                "BRK",
                quantity_kg=600,
                moved_on=DAY,
                run_reference=run.reference,
            )
        issued = sand.issue(
            self.store,
            "sam",
            "BRK",
            quantity_kg=620,
            moved_on=DAY,
            run_reference=run.reference,
        )
        self.assertEqual(issued.quantity_kg, -620)
        self.assertEqual(sand.balance_kg(self.store, "BRK"), 2380)
        with self.assertRaises(ConflictError):
            sand.issue(
                self.store,
                "sam",
                "BRK",
                quantity_kg=620,
                moved_on=DAY,
                run_reference=run.reference,
            )
        with self.assertRaises(ValidationError):
            sand.adjust(self.store, "sam", "BRK", quantity_kg=-80, moved_on=DAY, note="")
        sand.adjust(
            self.store,
            "sam",
            "BRK",
            quantity_kg=-80,
            moved_on=DAY,
            note="counted hopper, spillage swept",
        )
        self.assertEqual(sand.balance_kg(self.store, "BRK"), 2300)
        report = sand.stock_report(self.store, DAY)
        self.assertEqual(report["total_balance_kg"], 2300)
        self.assertEqual(report["stores_below_reorder"], [])
        self.assertEqual(report["stores"][0]["issued_last_14_days_kg"], 620)  # type: ignore[index]
        self.assertIsNotNone(report["stores"][0]["days_cover"])  # type: ignore[index]
        movements = sand.list_movements(self.store, station_code="BRK")
        self.assertEqual(len(movements), 3)
        cli_report = self.cli_ok("weather", "sand-report", "--on", DAY)
        self.assertEqual(cli_report["total_balance_kg"], 2300)

    def test_sand_cli_round_trip_and_low_stock(self) -> None:
        created = self.cli_ok(
            "weather", "sand-store", "ALP", "--capacity-kg", "2000", "--reorder-kg", "900"
        )
        self.assertEqual(created["station_code"], "ALP")
        delivered = self.cli_ok(
            "weather", "sand-deliver", "ALP", "--quantity-kg", "1200", "--on", DAY
        )
        self.assertEqual(delivered["quantity_kg"], 1200)
        issued = self.cli_ok("weather", "sand-issue", "ALP", "--quantity-kg", "500", "--on", DAY)
        self.assertEqual(issued["quantity_kg"], -500)
        report = self.cli_partial("weather", "sand-report", "--on", DAY)
        self.assertEqual(report["stores_below_reorder"], ["ALP"])
        stores = self.cli_ok("weather", "sand-stores")
        self.assertEqual(stores["stores"][0]["balance_kg"], 700)
        movements = self.cli_ok("weather", "sand-movements", "--station", "ALP")
        self.assertEqual(len(movements), 2)


class OutlookTests(WeatherTestCase):
    def seed_outlook_week(self) -> None:
        from railora import weather, weather_sand

        weather.record_reading(
            self.store,
            "sam",
            kind="forecast",
            phenomenon="leaf_fall",
            severity="critical",
            valid_on="2026-12-26",
            start_min=parse_clock("05:00"),
            end_min=parse_clock("11:00"),
            section_from="ALP",
            section_to="BRK",
            adhesion_risk=88,
        )
        weather.record_reading(
            self.store,
            "sam",
            kind="forecast",
            phenomenon="fog",
            severity="major",
            valid_on="2026-12-27",
            start_min=parse_clock("06:00"),
            end_min=parse_clock("09:00"),
            station_code="CRD",
            visibility_m=180,
        )
        weather_sand.register_store(self.store, "sam", "BRK", capacity_kg=6000, reorder_kg=800)
        weather_sand.deliver(self.store, "sam", "BRK", quantity_kg=2400, moved_on=DAY)

    def test_weekly_outlook_and_risk_register(self) -> None:
        from railora import weather_outlook as outlook

        self.seed_outlook_week()
        plan = self.plan_leaf_season("OUTLOOK26")
        week = outlook.weekly_outlook(self.store, DAY)
        self.assertEqual(week["from"], DAY)
        self.assertEqual(week["to"], "2026-12-30")
        self.assertEqual(week["forecasts_total"], 2)
        self.assertEqual(week["critical_forecasts"], 1)
        self.assertEqual(week["seasonal_plans_covering"], [plan.code])
        self.assertEqual(week["sand_total_balance_kg"], 2400)
        self.assertTrue(week["partial"])
        register = outlook.section_risk_register(self.store, DAY)
        self.assertEqual(register["sections"][0]["section"], "ALP-BRK")  # type: ignore[index]
        self.assertEqual(register["sections"][0]["critical_forecasts"], 1)  # type: ignore[index]
        self.assertIn("ALP-BRK", register["watch_list"])  # type: ignore[operator]
        cli_week = self.cli_partial("weather", "outlook", "--on", DAY)
        self.assertEqual(cli_week["forecasts_total"], 2)
        cli_register = self.cli_partial("weather", "risk-register", "--on", DAY)
        self.assertIn("ALP-BRK", cli_register["watch_list"])

    def test_sand_cover_against_forecast_demand(self) -> None:
        from railora import weather_outlook as outlook

        self.seed_outlook_week()
        cover = outlook.sand_cover_outlook(self.store, DAY)
        self.assertEqual(cover["major_adhesion_forecasts"], 1)
        self.assertEqual(cover["average_sand_load_kg"], 500)
        self.assertEqual(cover["forecast_demand_kg"], 500)
        self.assertEqual(cover["cover_after_demand_kg"], 1900)
        self.assertFalse(cover["partial"])
        cli_cover = self.cli_ok("weather", "sand-cover", "--on", DAY)
        self.assertEqual(cli_cover["forecast_demand_kg"], 500)

    def test_sand_health_and_metrics(self) -> None:
        from railora import observability, weather_sand

        weather_sand.register_store(self.store, "sam", "ALP", capacity_kg=3000, reorder_kg=900)
        weather_sand.deliver(self.store, "sam", "ALP", quantity_kg=700, moved_on=DAY)
        health = observability.health(self.store, on_date=DAY)
        self.assertEqual(health["warnings"]["sand_stores_below_reorder"], 1)
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_sand_movements_by_kind", metrics)


class ReviewTests(WeatherTestCase):
    def seed_review(self) -> None:
        leaf = self.reading(adhesion_risk=82)
        self.restrict(leaf, limit_kmh=55)
        self.report("weather", "major", 40, "slipping before treatment")

    def test_effectiveness_profiles_and_annual_review(self) -> None:
        from railora import weather_review as review

        self.seed_review()
        restriction = review.restriction_effectiveness(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(restriction["restrictions_judged"], 1)
        self.assertEqual(restriction["entries"][0]["phenomenon"], "leaf_fall")  # type: ignore[index]
        treatment = review.treatment_effectiveness(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(treatment["runs_judged"], 0)
        profile = review.phenomenon_profile(
            self.store, "leaf_fall", from_date="2026-12-01", to_date="2026-12-31"
        )
        self.assertEqual(profile["readings"], 1)
        self.assertEqual(profile["restrictions"], 1)
        self.assertEqual(profile["places_affected"], ["ALP-BRK"])
        annual = review.annual_review(self.store, 2022)
        self.assertEqual(annual["year"], 2022)
        self.assertEqual(annual["dominant_phenomenon"], "leaf_fall")
        self.assertEqual(annual["weather_delay_minutes"], 40)
        cli_profile = self.cli_ok(
            "weather",
            "phenomenon-profile",
            "leaf_fall",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(cli_profile["phenomenon"], "leaf_fall")
        cli_annual = self.cli_partial("weather", "annual-review", "--year", "2026")
        self.assertEqual(cli_annual["year"], 2022)
        cli_effect = self.cli_partial(
            "weather",
            "restriction-effectiveness",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        self.assertEqual(cli_effect["restrictions_judged"], 1)


class PlanningTests(WeatherTestCase):
    def test_rota_calendar_gate_and_digest(self) -> None:
        from railora import weather_planning as planning

        self.add_dmu()
        self.add_driver()
        leaf = self.reading(adhesion_risk=79)
        self.restrict(leaf, limit_kmh=55)
        plan = self.plan_leaf_season("PLAN26")
        rota = planning.treatment_rota(self.store, DAY, days=2)
        self.assertEqual(rota["days"], 2)
        self.assertGreaterEqual(rota["proposed"], 1)
        calendar = planning.restriction_calendar(self.store, DAY)
        self.assertEqual(len(calendar["entries"]), 1)  # type: ignore[arg-type]
        self.assertEqual(calendar["sections_affected"], ["ALP-BRK"])
        gate = planning.readiness_gate(self.store, plan.code, DAY)
        self.assertTrue(gate["ready"])
        self.assertEqual(gate["blockers"], [])
        digest = planning.planning_digest(self.store, DAY)
        self.assertEqual(digest["plans_ready"], 1)
        self.assertEqual(digest["restrictions_calendared"], 1)
        cli_rota = self.cli_ok("weather", "treatment-rota", "--on", DAY)
        self.assertGreaterEqual(cli_rota["proposed"], 1)
        cli_gate = self.cli_ok("weather", "readiness-gate", plan.code, "--on", DAY)
        self.assertTrue(cli_gate["ready"])
        cli_digest = self.cli_ok("weather", "planning", "--on", DAY)
        self.assertEqual(cli_digest["plans_ready"], 1)


class SandCsvTests(WeatherTestCase):
    def test_sand_ledger_csv_export(self) -> None:
        from railora import weather_sand as sand

        sand.register_store(self.store, "sam", "CRD", capacity_kg=4000, reorder_kg=700)
        sand.deliver(self.store, "sam", "CRD", quantity_kg=1800, moved_on=DAY)
        sand.issue(self.store, "sam", "CRD", quantity_kg=450, moved_on=DAY)
        text = sand.export_csv(self.store)
        lines = text.strip().splitlines()
        self.assertEqual(
            lines[0],
            "reference,station_code,kind,quantity_kg,run_reference,moved_on,note,created_by",
        )
        self.assertEqual(len(lines), 3)
        self.assertIn("delivery,1800", lines[1])
        self.assertIn("issue,-450", lines[2])
        exported = self.cli_ok("weather", "export-csv", "sand")
        self.assertIn("station_code", exported["csv"])


class AuditTests(WeatherTestCase):
    def test_audit_joins_name_the_gaps(self) -> None:
        from railora import weather_audit as audit

        critical = self.reading(
            phenomenon="wind", severity="critical", adhesion_risk=None, gust_kmh=118
        )
        leaf = self.reading(adhesion_risk=83)
        self.restrict(leaf, limit_kmh=55)
        flood = self.reading(
            phenomenon="flood",
            severity="critical",
            adhesion_risk=None,
            precip_tenths_mm=1600,
            section_from="BRK",
            section_to="CRD",
        )
        self.restrict(flood, closure=True, limit_kmh=None)
        unanswered = audit.unanswered_critical(self.store, "2026-12-01", DAY)
        self.assertEqual(unanswered["unanswered_total"], 1)
        self.assertEqual(unanswered["unanswered"][0]["reference"], critical.reference)  # type: ignore[index]
        untreated = audit.restrictions_without_treatment(self.store, "2026-12-01", DAY)
        self.assertEqual(untreated["untreated_total"], 1)
        closures = audit.closures_without_inspection(self.store, "2026-12-01", DAY)
        self.assertEqual(closures["closures_total"], 1)
        self.assertEqual(closures["without_possession"], 1)
        digest = audit.audit_digest(self.store, "2026-12-01", DAY)
        self.assertGreaterEqual(digest["findings_total"], 3)
        self.assertTrue(digest["partial"])
        cli_digest = self.cli_partial("weather", "audit", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(cli_digest["unanswered_critical"], 1)

    def test_sand_reconciliation_and_withdrawn(self) -> None:
        from railora import weather_audit as audit

        run = self.completed_sanding(start="02:50", end="03:50", completed_end="03:35", sand_kg=540)
        reconciliation = audit.sand_reconciliation(self.store, "2026-12-01", DAY)
        self.assertEqual(reconciliation["sand_laid_kg"], 540)
        self.assertEqual(reconciliation["sand_issued_kg"], 0)
        self.assertEqual(reconciliation["runs_without_issue"], [run.reference])
        withdrawn = audit.withdrawn_triggers(self.store)
        self.assertEqual(withdrawn["withdrawn_total"], 0)
        cli_sand = self.cli_partial("weather", "audit-sand", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(cli_sand["difference_kg"], 540)


class NoticeTests(WeatherTestCase):
    def test_notice_lifecycle_and_digest(self) -> None:
        from railora import weather_notices as notices
        from railora.errors import RailoraError

        leaf = self.reading(adhesion_risk=84)
        restriction = self.restrict(leaf, limit_kmh=55)
        notice = notices.draft_notice(
            self.store,
            "sam",
            headline="Slippery rails between Alpine and Brook",
            body="Trains are running at reduced speed; allow extra time.",
            channel="all",
            valid_from=DAY,
            valid_to=DAY,
            station_code="BRK",
            reading_reference=leaf.reference,
            restriction_reference=restriction.reference,
        )
        self.assertEqual(notice.status, "draft")
        published = notices.publish_notice(self.store, "sam", notice.reference, on_date=DAY)
        self.assertEqual(published.status, "published")
        digest = notices.notice_digest(self.store, DAY)
        self.assertEqual(digest["published_total"], 1)
        self.assertEqual(digest["by_channel"], {"all": 1})
        withdrawn = notices.withdraw_notice(
            self.store, "pat", notice.reference, reason="restriction lifted early"
        )
        self.assertEqual(withdrawn.status, "withdrawn")
        with self.assertRaises(RailoraError):
            notices.withdraw_notice(self.store, "pat", notice.reference, reason="again")
        cli_notice = self.cli_ok(
            "weather",
            "notice-draft",
            "--headline",
            "Fog at Crest",
            "--body",
            "Services may be delayed by fog.",
            "--channel",
            "station",
            "--valid-from",
            DAY,
            "--valid-to",
            DAY,
            "--station",
            "CRD",
        )
        self.assertEqual(cli_notice["status"], "draft")
        cli_digest = self.cli_partial("weather", "notice-digest", "--on", DAY)
        self.assertEqual(cli_digest["drafts_waiting"], [cli_notice["reference"]])

    def test_closure_notice_needs_second_person_and_expires(self) -> None:
        from railora import weather_notices as notices
        from railora.errors import RailoraError

        flood = self.flood()
        closure = self.restrict(flood, closure=True, limit_kmh=None)
        notice = notices.draft_notice(
            self.store,
            "sam",
            headline="Line closed by flooding",
            body="No trains between Alpine and Brook until inspection.",
            channel="website",
            valid_from=DAY,
            valid_to=DAY,
            restriction_reference=closure.reference,
        )
        with self.assertRaises(RailoraError):
            notices.publish_notice(self.store, "sam", notice.reference, on_date=DAY)
        published = notices.publish_notice(self.store, "pat", notice.reference, on_date=DAY)
        self.assertEqual(published.published_by, "pat")
        expired = notices.expire_notices(self.store, "sam", on_date="2026-12-26")
        self.assertEqual(expired["expired"], [notice.reference])
        self.assertEqual(notices.get_notice(self.store, notice.reference).status, "expired")

"""Weather depth: empty answers, refusals and boundary behaviour.

The happy paths live in the operations suites; this suite pins the
edges a controller meets on a quiet day or a bad one -- reports with
nothing to report, notices refused for the reasons stated, sand
stores at their limits, and audit joins with no findings.
"""

from __future__ import annotations

from railora import weather_audit as audit
from railora import weather_diary as diary
from railora import weather_notices as notices
from railora import weather_outlook as outlook
from railora import weather_planning as planning
from railora import weather_review as review
from railora import weather_sand as sand
from railora.errors import RailoraError
from railora.values import parse_clock
from railora_fixtures import DAY
from test_weather import WeatherTestCase

RANGE = ("2026-12-01", DAY)


class EmptyAnswerTests(WeatherTestCase):
    def test_diary_and_weekly_on_a_quiet_day(self) -> None:
        depth_entry = diary.daily_diary(self.store, DAY)
        self.assert_fields(depth_entry, readings=[], restrictions_imposed=[], sand_kg_laid=0)
        self.assertFalse(depth_entry["partial"])
        weekly = diary.weekly_summary(self.store, DAY)
        self.assertEqual(weekly["readings_total"], 0)
        self.assertIsNone(weekly["worst_day"])
        self.assertFalse(weekly["partial"])

    def test_outlook_and_register_without_forecasts(self) -> None:
        week = outlook.weekly_outlook(self.store, DAY)
        self.assertEqual(week["forecasts_total"], 0)
        self.assertEqual(week["critical_forecasts"], 0)
        register = outlook.section_risk_register(self.store, DAY)
        self.assertEqual(register["watch_list"], [])
        self.assertFalse(register["partial"])
        cover = outlook.sand_cover_outlook(self.store, DAY)
        self.assertEqual(cover["forecast_demand_kg"], 0)
        self.assertEqual(cover["total_balance_kg"], 0)

    def test_audit_with_no_findings(self) -> None:
        depth_digest = audit.audit_digest(self.store, *RANGE)
        self.assertEqual(depth_digest["findings_total"], 0)
        self.assertFalse(depth_digest["partial"])
        self.assertEqual(audit.unanswered_critical(self.store, *RANGE)["unanswered"], [])
        self.assertEqual(
            audit.restrictions_without_treatment(self.store, *RANGE)["untreated_total"], 0
        )
        self.assertEqual(audit.closures_without_inspection(self.store, *RANGE)["closures"], [])
        self.assertEqual(audit.unjustified_treatment(self.store, *RANGE)["unjustified"], [])
        self.assertEqual(audit.withdrawn_triggers(self.store)["withdrawn_total"], 0)

    def test_review_and_planning_without_history(self) -> None:
        annual = review.annual_review(self.store, 2022)
        self.assertEqual(annual["readings"], 0)
        self.assertIsNone(annual["dominant_phenomenon"])
        depth_profile = review.phenomenon_profile(
            self.store, "fog", from_date=RANGE[0], to_date=RANGE[1]
        )
        self.assertEqual(depth_profile["readings"], 0)
        self.assertEqual(depth_profile["places_affected"], [])
        depth_calendar = planning.restriction_calendar(self.store, DAY)
        self.assertEqual(depth_calendar["entries"], [])
        self.assertFalse(depth_calendar["partial"])


class NoticeRefusalTests(WeatherTestCase):
    def draft(self, **overrides: object) -> notices.WeatherNotice:
        options: dict[str, object] = {
            "headline": "Weather advice",
            "body": "Allow extra time for your journey.",
            "channel": "app",
            "valid_from": DAY,
            "valid_to": DAY,
            **overrides,
        }
        return notices.draft_notice(self.store, "sam", **options)  # type: ignore[arg-type]

    def test_notice_text_channel_and_validity_refusals(self) -> None:
        with self.assert_error("notice_text"):
            self.draft(headline="  ")
        with self.assert_error("notice_text"):
            self.draft(body="")
        with self.assertRaises(RailoraError):
            self.draft(channel="carrier_pigeon")
        with self.assert_error("notice_validity"):
            self.draft(valid_from="2026-12-25", valid_to=DAY)
        with self.assert_error("notice_validity"):
            self.draft(valid_from=DAY, valid_to="2027-02-15")

    def test_notice_state_refusals(self) -> None:
        depth_notice = self.draft()
        with self.assert_error("notice_state"):
            notices.withdraw_notice(self.store, "pat", depth_notice.reference, reason="early")
        notices.publish_notice(self.store, "sam", depth_notice.reference, on_date=DAY)
        with self.assert_error("notice_state"):
            notices.publish_notice(self.store, "pat", depth_notice.reference, on_date=DAY)
        with self.assert_error("notice_reason"):
            notices.withdraw_notice(self.store, "pat", depth_notice.reference, reason=" ")
        depth_stale = self.draft(valid_from="2026-12-20", valid_to="2026-12-21")
        with self.assert_error("notice_validity"):
            notices.publish_notice(self.store, "sam", depth_stale.reference, on_date=DAY)

    def test_notice_listing_filters(self) -> None:
        first = self.draft(channel="station", station_code="ALP")
        self.draft(channel="website", headline="Network advice")
        notices.publish_notice(self.store, "sam", first.reference, on_date=DAY)
        by_channel = notices.list_notices(self.store, channel="station")
        self.assertEqual([depth_notice.reference for depth_notice in by_channel], [first.reference])
        by_station = notices.list_notices(self.store, station_code="ALP")
        self.assertEqual(len(by_station), 1)
        depth_live = notices.list_notices(self.store, status="published", on_date=DAY)
        self.assertEqual(len(depth_live), 1)
        with self.assertRaises(RailoraError):
            notices.list_notices(self.store, status="archived")


class SandBoundaryTests(WeatherTestCase):
    def test_store_registration_refusals(self) -> None:
        with self.assert_error("sand_capacity"):
            sand.register_store(self.store, "sam", "ALP", capacity_kg=50, reorder_kg=10)
        with self.assert_error("sand_reorder"):
            sand.register_store(self.store, "sam", "ALP", capacity_kg=1000, reorder_kg=1000)
        with self.assertRaises(RailoraError):
            sand.register_store(self.store, "sam", "ZZZ", capacity_kg=1000, reorder_kg=100)
        with self.assertRaises(RailoraError):
            sand.get_store(self.store, "ALP")

    def test_movement_quantity_refusals(self) -> None:
        sand.register_store(self.store, "sam", "BRK", capacity_kg=2000, reorder_kg=300)
        with self.assert_error("sand_quantity"):
            sand.deliver(self.store, "sam", "BRK", quantity_kg=0, moved_on=DAY)
        with self.assert_error("sand_quantity"):
            sand.issue(self.store, "sam", "BRK", quantity_kg=-5, moved_on=DAY)
        with self.assert_error("sand_quantity"):
            sand.adjust(self.store, "sam", "BRK", quantity_kg=0, moved_on=DAY, note="count")
        with self.assert_error("sand_adjustment_note"):
            sand.adjust(self.store, "sam", "BRK", quantity_kg=10, moved_on=DAY, note="")
        with self.assertRaises(RailoraError):
            sand.list_movements(self.store, kind="theft")

    def test_stock_report_cover_without_issues(self) -> None:
        sand.register_store(self.store, "sam", "CRD", capacity_kg=3000, reorder_kg=500)
        sand.deliver(self.store, "sam", "CRD", quantity_kg=1500, moved_on=DAY)
        depth_report = sand.stock_report(self.store, DAY)
        self.assertEqual(depth_report["total_balance_kg"], 1500)
        self.assertIsNone(depth_report["stores"][0]["days_cover"])  # type: ignore[index]
        self.assertFalse(depth_report["partial"])


class GateBlockerTests(WeatherTestCase):
    def test_gate_names_each_blocker(self) -> None:
        depth_plan = self.draft_plan("GATE26")
        depth_gate = planning.readiness_gate(self.store, depth_plan.code, DAY)
        self.assertFalse(depth_gate["ready"])
        self.assertTrue(any("not approved" in blocker for blocker in depth_gate["blockers"]))  # type: ignore[union-attr]
        outside = planning.readiness_gate(self.store, depth_plan.code, "2027-06-01")
        self.assertTrue(any("outside validity" in b for b in outside["blockers"]))  # type: ignore[union-attr]

    def test_rota_without_unit_or_driver(self) -> None:
        depth_rota = planning.treatment_rota(self.store, DAY, days=1)
        self.assertEqual(depth_rota["proposed"], 0)
        self.assertTrue(depth_rota["partial"])
        self.assertTrue(depth_rota["unstaffed"])  # type: ignore[arg-type]


class DrillTests(WeatherTestCase):
    def test_drill_lifecycle_and_coverage(self) -> None:
        from railora import weather_drills as drills

        depth_drill = drills.schedule_drill(
            self.store,
            "sam",
            title="Leaf-fall morning peak tabletop",
            scenario="leaf_fall",
            kind="tabletop",
            scheduled_on=DAY,
            lead="pat",
        )
        self.assertEqual(depth_drill.status, "scheduled")
        completed = drills.complete_drill(
            self.store,
            "pat",
            depth_drill.reference,
            on_date=DAY,
            participants=14,
            findings="Rota staffing thin on Sundays; second driver to roster.",
        )
        self.assertEqual(completed.status, "completed")
        depth_coverage = drills.drill_coverage(self.store, DAY)
        self.assertEqual(depth_coverage["completed_total"], 1)
        self.assertIn("flood", depth_coverage["unrehearsed_scenarios"])  # type: ignore[operator]
        self.assertNotIn("leaf_fall", depth_coverage["unrehearsed_scenarios"])  # type: ignore[operator]
        cli_drill = self.cli_ok(
            "weather",
            "drill-schedule",
            "--title",
            "Flood closure live exercise",
            "--scenario",
            "flood",
            "--kind",
            "live",
            "--lead",
            "sam",
            "--on",
            "2027-01-15",
        )
        self.assertEqual(cli_drill["scenario"], "flood")
        cli_coverage = self.cli_partial("weather", "drill-coverage", "--on", DAY)
        self.assertEqual(cli_coverage["completed_total"], 1)

    def test_drill_refusals(self) -> None:
        from railora import weather_drills as drills

        with self.assert_error("drill_text"):
            drills.schedule_drill(
                self.store,
                "sam",
                title="",
                scenario="heat",
                kind="live",
                scheduled_on=DAY,
                lead="pat",
            )
        depth_drill = drills.schedule_drill(
            self.store,
            "sam",
            title="Heat afternoon",
            scenario="heat",
            kind="tabletop",
            scheduled_on="2027-01-10",
            lead="pat",
        )
        with self.assert_error("drill_date"):
            drills.complete_drill(
                self.store,
                "pat",
                depth_drill.reference,
                on_date=DAY,
                participants=5,
                findings="early",
            )
        with self.assert_error("drill_participants"):
            drills.complete_drill(
                self.store,
                "pat",
                depth_drill.reference,
                on_date="2027-01-10",
                participants=0,
                findings="nobody came",
            )
        cancelled = drills.cancel_drill(self.store, "sam", depth_drill.reference)
        self.assertEqual(cancelled.status, "cancelled")
        with self.assert_error("drill_state"):
            drills.cancel_drill(self.store, "sam", depth_drill.reference)


class NewLeafCliTests(WeatherTestCase):
    def test_audit_leaves(self) -> None:
        for leaf in (
            "audit-unanswered",
            "audit-untreated",
            "audit-closures",
            "audit-unjustified",
            "audit-sand",
            "audit",
        ):
            payload = self.cli_ok("weather", leaf, "--from", RANGE[0], "--to", DAY)
            self.assertIn("partial", payload)
        withdrawn = self.cli_ok("weather", "audit-withdrawn")
        self.assertEqual(withdrawn["withdrawn_total"], 0)

    def test_notice_and_drill_leaves(self) -> None:
        depth_notice = self.cli_ok(
            "weather",
            "notice-draft",
            "--headline",
            "Ice on the line",
            "--body",
            "Trains may run at reduced speed.",
            "--channel",
            "onboard",
            "--valid-from",
            DAY,
            "--valid-to",
            DAY,
        )
        published = self.cli_ok(
            "weather",
            "notice-publish",
            depth_notice["reference"],
            "--on",
            DAY,  # type: ignore[arg-type]
        )
        self.assertEqual(published["status"], "published")
        listed = self.cli_ok("weather", "notices", "--status", "published")
        self.assertEqual(len(listed), 1)  # type: ignore[arg-type]
        withdrawn = self.cli_ok(
            "weather",
            "notice-withdraw",
            depth_notice["reference"],  # type: ignore[arg-type]
            "--reason",
            "ice cleared",
        )
        self.assertEqual(withdrawn["status"], "withdrawn")
        expired = self.cli_ok("weather", "notice-expire", "--on", "2026-12-26")
        self.assertEqual(expired["expired_total"], 0)
        depth_drill = self.cli_ok(
            "weather",
            "drill-schedule",
            "--title",
            "Fog morning tabletop",
            "--scenario",
            "fog",
            "--kind",
            "tabletop",
            "--lead",
            "pat",
            "--on",
            DAY,
        )
        completed = self.cli_ok(
            "weather",
            "drill-complete",
            depth_drill["reference"],  # type: ignore[arg-type]
            "--on",
            DAY,
            "--participants",
            "9",
            "--findings",
            "Station digest needs a bigger screen.",
        )
        self.assertEqual(completed["status"], "completed")
        drills = self.cli_ok("weather", "drills", "--scenario", "fog")
        self.assertEqual(len(drills), 1)  # type: ignore[arg-type]
        second = self.cli_ok(
            "weather",
            "drill-schedule",
            "--title",
            "Wind gust live",
            "--scenario",
            "wind",
            "--kind",
            "live",
            "--lead",
            "sam",
            "--on",
            "2027-02-01",
        )
        cancelled = self.cli_ok("weather", "drill-cancel", second["reference"])  # type: ignore[arg-type]
        self.assertEqual(cancelled["status"], "cancelled")

    def test_sand_and_planning_leaves(self) -> None:
        self.cli_ok(
            "weather",
            "sand-store",
            "ALP",
            "--capacity-kg",
            "5000",
            "--reorder-kg",
            "1000",
        )
        self.cli_ok(
            "weather",
            "sand-deliver",
            "ALP",
            "--quantity-kg",
            "3000",
            "--on",
            DAY,
        )
        adjusted = self.cli_ok(
            "weather",
            "sand-adjust",
            "ALP",
            "--quantity-kg",
            "-100",
            "--on",
            DAY,
            "--note",
            "counted",
        )
        self.assertEqual(adjusted["quantity_kg"], -100)
        depth_rota = self.cli_partial("weather", "treatment-rota", "--on", DAY, "--days", "2")
        self.assertEqual(depth_rota["days"], 2)
        depth_calendar = self.cli_ok("weather", "restriction-calendar", "--on", DAY, "--days", "7")
        self.assertEqual(depth_calendar["entries"], [])
        depth_digest = self.cli_partial("weather", "planning", "--on", DAY)
        self.assertEqual(depth_digest["plans_ready"], 0)


class ObservabilityDepthTests(WeatherTestCase):
    def test_notice_and_drill_health_and_metrics(self) -> None:
        from railora import weather_drills, weather_notices

        depth_notice = weather_notices.draft_notice(
            self.store,
            "sam",
            headline="Heat advice",
            body="Carry water; trains may run slower.",
            channel="website",
            valid_from=DAY,
            valid_to=DAY,
        )
        weather_notices.publish_notice(self.store, "sam", depth_notice.reference, on_date=DAY)
        weather_drills.schedule_drill(
            self.store,
            "sam",
            title="Overdue winter drill",
            scenario="winter",
            kind="tabletop",
            scheduled_on="2026-12-20",
            lead="pat",
        )
        health, metrics = self.health_and_metrics()
        self.assertEqual(health["warnings"]["published_weather_notices"], 1)
        self.assertEqual(health["warnings"]["overdue_weather_drills"], 1)
        self.assertIn("railora_weather_notices_by_status", metrics)
        self.assertIn("railora_weather_drills_by_status", metrics)


class EquipmentTests(WeatherTestCase):
    def check_all_kinds(self, unit: str = "DMU1", checked_on: str = "2026-12-01") -> None:
        from railora import weather_equipment as equipment

        for equipment_kind in equipment.EQUIPMENT_KINDS:
            equipment.record_check(
                self.store,
                "sam",
                unit,
                kind=equipment_kind,
                result="pass",
                checked_on=checked_on,
                valid_days=120,
            )

    def test_fleet_readiness_names_failed_and_stale_kit(self) -> None:
        from railora import weather_equipment as equipment

        self.add_dmu()
        self.add_dmu("DMU2")
        self.check_all_kinds()
        equipment.record_check(
            self.store,
            "sam",
            "DMU2",
            kind="sander",
            result="fail",
            checked_on="2026-12-20",
            defect="sander pipe blocked with compacted sand",
        )
        equipment.record_check(
            self.store,
            "sam",
            "DMU2",
            kind="heating",
            result="conditional",
            checked_on="2026-12-20",
            defect="one saloon heater trips on full load",
        )
        fleet = equipment.fleet_readiness(self.store, DAY)
        self.assert_fields(fleet, powered_units=2, ready_units=1, unready_units=["DMU2"])
        self.assertTrue(fleet["partial"])
        depth_unit = equipment.unit_readiness(self.store, "DMU2", DAY)
        self.assertEqual(depth_unit["failed_kinds"], ["sander"])
        self.assertEqual(depth_unit["conditional_kinds"], ["heating"])
        self.assertEqual(depth_unit["stale_kinds"], ["wiper", "demister", "cooling", "de_icer"])
        health, metrics = self.health_and_metrics()
        self.assertEqual(health["warnings"]["failed_weather_equipment"], 1)
        self.assertIn("railora_weather_equipment_by_result", metrics)

    def test_equipment_check_refusals_and_expiry(self) -> None:
        from railora import stock
        from railora import weather_equipment as equipment

        self.add_dmu()
        stock.add_unit(
            self.store,
            "sam",
            "WAG9",
            kind="wagon",
            power="none",
            home_station="ALP",
            seats=0,
            max_speed_kmh=80,
        )
        with self.assertRaises(RailoraError):
            equipment.record_check(
                self.store, "sam", "WAG9", kind="sander", result="pass", checked_on=DAY
            )
        refusals = (
            {"result": "fail"},
            {"result": "pass", "defect": "looks fine"},
            {"result": "pass", "valid_days": 400},
            {"result": "pass", "kind": "umbrella"},
        )
        for refusal in refusals:
            options = {"kind": "sander", "checked_on": DAY, **refusal}
            with self.assertRaises(RailoraError):
                equipment.record_check(self.store, "sam", "DMU1", **options)  # type: ignore[arg-type]
        equipment.record_check(
            self.store,
            "sam",
            "DMU1",
            kind="wiper",
            result="pass",
            checked_on="2026-12-20",
            valid_days=10,
        )
        expiry = equipment.equipment_expiry(self.store, DAY, horizon_days=30)
        self.assertEqual(expiry["expiring_total"], 1)
        self.assertEqual(expiry["expiring"][0]["kind"], "wiper")
        depth_stale = equipment.unit_readiness(self.store, "DMU1", "2027-02-01")
        self.assertIn("wiper", depth_stale["stale_kinds"])

    def test_equipment_cli_round_trip(self) -> None:
        self.add_dmu()
        checked = self.cli_ok(
            "weather",
            "equipment-check",
            "DMU1",
            "--kind",
            "sander",
            "--result",
            "conditional",
            "--on",
            DAY,
            "--valid-days",
            "60",
            "--defect",
            "one sandbox lid stiff",
        )
        self.assertEqual(checked["result"], "conditional")
        listed = self.cli_ok("weather", "equipment-list", "--unit", "DMU1")
        self.assertEqual(len(listed), 1)
        depth_unit = self.cli_partial("weather", "unit-readiness", "DMU1", "--on", DAY)
        self.assertEqual(depth_unit["conditional_kinds"], ["sander"])
        fleet = self.cli_partial("weather", "fleet-readiness", "--on", DAY)
        self.assertEqual(fleet["unready_units"], ["DMU1"])
        expiry = self.cli_partial(
            "weather", "equipment-expiry", "--on", DAY, "--horizon-days", "90"
        )
        self.assertEqual(expiry["expiring_total"], 1)


class VerificationTests(WeatherTestCase):
    def seed_forecast_pairs(self) -> None:
        self.reading(kind="forecast", severity="critical", adhesion_risk=90, source="met office")
        self.reading(severity="major", adhesion_risk=75)
        self.reading(
            kind="forecast",
            phenomenon="wind",
            severity="major",
            adhesion_risk=None,
            gust_kmh=95,
            wind_kmh=70,
            source="lineside sensor",
            start_min=parse_clock("12:00"),
            end_min=parse_clock("18:00"),
        )
        self.reading(
            phenomenon="wind",
            severity="critical",
            adhesion_risk=None,
            gust_kmh=125,
            wind_kmh=90,
            start_min=parse_clock("12:00"),
            end_min=parse_clock("18:00"),
        )

    def test_calibration_and_bias(self) -> None:
        from railora import weather_verification as verification

        self.seed_forecast_pairs()
        calibrated = verification.calibration(self.store, *RANGE)
        self.assertEqual(calibrated["forecasts"], 2)
        critical = calibrated["calibration"][2]
        self.assertEqual(critical["observed"], {"minor": 0, "major": 1, "critical": 0})
        self.assertEqual(calibrated["critical_reliability_percent"], 0.0)
        self.assertTrue(calibrated["partial"])
        biased = verification.measure_bias(self.store, *RANGE)
        gust = next(
            depth_entry
            for depth_entry in biased["measures"]
            if depth_entry["measure"] == "gust_kmh"
        )
        self.assertEqual(gust["mean_bias"], -30.0)
        self.assertEqual(gust["forecast_low"], 1)

    def test_skill_by_phenomenon_place_and_source(self) -> None:
        from railora import weather_verification as verification

        self.seed_forecast_pairs()
        depth_phenomena = verification.phenomenon_skill(self.store, *RANGE)
        self.assertEqual(depth_phenomena["worst_phenomenon"], "leaf_fall")
        self.assertTrue(depth_phenomena["partial"])
        depth_places = verification.place_skill(self.store, *RANGE)
        self.assertEqual(depth_places["places"][0]["place"], "ALP-BRK")
        sources = verification.source_skill(self.store, *RANGE)
        self.assertEqual(len(sources["sources"]), 2)
        depth_digest = verification.verification_digest(self.store, *RANGE)
        self.assertEqual(depth_digest["forecasts"], 2)
        self.assertTrue(depth_digest["partial"])

    def test_verification_cli_and_empty_range(self) -> None:
        from railora import weather_verification as verification

        empty = verification.verification_digest(self.store, "2027-01-01", "2027-01-31")
        self.assert_fields(empty, forecasts=0, worst_phenomenon=None)
        self.assertFalse(empty["partial"])
        self.seed_forecast_pairs()
        payload = self.cli_partial("weather", "verification", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(payload["forecasts"], 2)
        calibrated = self.cli_partial("weather", "calibration", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(calibrated["critical_reliability_percent"], 0.0)


class ClimateTests(WeatherTestCase):
    def seed_climate(self) -> None:
        self.reading(
            phenomenon="ice",
            severity="major",
            adhesion_risk=None,
            temp_tenths_c=-50,
            valid_on="2026-12-20",
        )
        self.reading(
            phenomenon="heat",
            severity="major",
            adhesion_risk=None,
            temp_tenths_c=350,
            valid_on="2026-12-21",
            station_code="ALP",
            section_from=None,
            section_to=None,
        )
        self.reading(
            phenomenon="rain",
            severity="major",
            adhesion_risk=None,
            precip_tenths_mm=400,
            valid_on="2026-12-22",
        )
        self.reading(
            phenomenon="snow",
            severity="critical",
            adhesion_risk=None,
            snow_cm=25,
            temp_tenths_c=-20,
            valid_on="2026-12-23",
        )

    def test_degree_days_and_precipitation(self) -> None:
        from railora import weather_climate as climate

        self.seed_climate()
        degrees = climate.degree_days(self.store, *RANGE)
        self.assert_fields(degrees, frost_days=2, heat_days=1, coldest_tenths_c=-50)
        self.assertEqual(degrees["hottest_tenths_c"], 350)
        self.assertGreater(degrees["heating_degree_days"], 0)
        self.assertGreater(degrees["cooling_degree_days"], 0)
        precipitation = climate.precipitation_totals(self.store, *RANGE)
        self.assert_fields(precipitation, rainfall_tenths_mm=400, snowfall_cm=25, wet_days=1)
        self.assertEqual(precipitation["snow_days"], 1)

    def test_monthly_extremes_and_place_climate(self) -> None:
        from railora import weather_climate as climate

        self.seed_climate()
        monthly = climate.monthly_climate(self.store, 2022)
        self.assertEqual(len(monthly["months"]), 12)
        self.assertEqual(monthly["coldest_month"], "2026-12")
        extremes = climate.climate_extremes(self.store, *RANGE)
        self.assertEqual(extremes["deepest_snow"]["snow_cm"], 25)
        self.assertEqual(extremes["hottest"]["temp_tenths_c"], 350)
        self.assertTrue(extremes["partial"])
        depth_places = climate.place_climate(self.store, *RANGE)
        self.assertEqual(depth_places["hardest_worked_place"], "ALP-BRK")
        with self.assertRaises(RailoraError):
            climate.monthly_climate(self.store, 1999)

    def test_climate_cli_and_empty_range(self) -> None:
        from railora import weather_climate as climate

        empty = climate.degree_days(self.store, "2027-01-01", "2027-01-31")
        self.assert_fields(empty, days_with_temperature=0, frost_days=0)
        self.assertFalse(empty["partial"])
        self.seed_climate()
        degrees = self.cli_ok("weather", "degree-days", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(degrees["frost_days"], 2)
        monthly = self.cli_ok("weather", "monthly-climate", "--year", "2026")
        self.assertEqual(monthly["coldest_month"], "2026-12")
        extremes = self.cli_partial(
            "weather", "climate-extremes", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(extremes["observations"], 4)


class PassengerImpactTests(WeatherTestCase):
    def seed_tickets(self) -> None:
        from railora import stock, tickets

        self.add_dmu()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        tickets.add_fare(
            self.store,
            "sam",
            "STD",
            "Standard",
            base_cents=650,
            per_zone_cents=275,
            first_class_percent=150,
        )
        tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "CRD")
        tickets.sell_ticket(self.store, "sam", "IC1", DAY, "STD", "ALP", "BRK")

    def test_passenger_impact_joins_tickets_to_restrictions(self) -> None:
        from railora import weather_passengers as passengers

        self.seed_tickets()
        self.restricted_leaf(84)
        impact = passengers.passenger_impact(self.store, DAY)
        self.assertEqual(impact["services_caught"], 1)
        self.assertEqual(impact["passengers_affected"], 2)
        self.assertGreater(impact["revenue_at_risk_cents"], 0)
        depth_entry = impact["services"][0]
        self.assertEqual(depth_entry["service"], "IC1")
        self.assertEqual(depth_entry["tickets"], 2)
        exposure = passengers.station_passenger_exposure(self.store, DAY)
        self.assertEqual(exposure["passengers_booked"], 2)
        self.assertEqual(exposure["stations"][0]["station"], "ALP")

    def test_compensation_exposure_by_day(self) -> None:
        from railora import weather_passengers as passengers

        self.seed_tickets()
        self.report("weather", "major", 65, "leaf-fall slipping")
        exposure = passengers.compensation_exposure(self.store, *RANGE)
        self.assertEqual(exposure["delay_minutes"], 65)
        self.assertEqual(exposure["worst_day"], DAY)
        self.assertGreater(exposure["compensation_exposure_cents"], 0)
        self.assertTrue(exposure["partial"])
        quiet = passengers.compensation_exposure(self.store, "2027-01-01", "2027-01-31")
        self.assert_fields(quiet, delay_minutes=0, worst_day=None)
        self.assertFalse(quiet["partial"])

    def test_passenger_cli_round_trip(self) -> None:
        self.seed_tickets()
        self.restricted_leaf(84)
        impact = self.cli_ok("weather", "passenger-impact", "--on", DAY)
        self.assertEqual(impact["passengers_affected"], 2)
        exposure = self.cli_ok("weather", "station-exposure", "--on", DAY)
        self.assertEqual(exposure["passengers_booked"], 2)
        compensation = self.cli_ok(
            "weather", "compensation-exposure", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(compensation["delay_minutes"], 0)


class AssetWatchTests(WeatherTestCase):
    def seed_asset_weather(self) -> None:
        self.rail_asset("PTS1", "points", "poor", "2010-01-01")
        self.rail_asset("BAL1", "ballast", "critical", "2010-01-01")
        self.reading(
            phenomenon="ice",
            severity="critical",
            adhesion_risk=None,
            temp_tenths_c=-60,
        )
        self.flood()

    def test_phenomenon_watches_rank_inspect_first(self) -> None:
        from railora import weather_assets as asset_watch

        self.seed_asset_weather()
        frost = asset_watch.frost_watch(self.store, DAY)
        self.assertEqual(frost["inspect_first"], ["PTS1"])
        self.assertTrue(frost["partial"])
        flood = asset_watch.flood_watch(self.store, DAY)
        self.assertEqual(flood["inspect_first"], ["BAL1"])
        combined = asset_watch.asset_weather_watch(self.store, DAY)
        self.assertEqual(combined["inspect_first"], ["BAL1", "PTS1"])
        self.assertEqual(combined["phenomena_live"], ["ice", "flood"])
        wind = asset_watch.wind_watch(self.store, DAY)
        self.assert_fields(wind, readings=0, assets=[])
        self.assertFalse(wind["partial"])

    def test_asset_watch_cli(self) -> None:
        self.seed_asset_weather()
        combined = self.cli_partial("weather", "asset-watch", "--on", DAY)
        self.assertEqual(combined["assets_at_risk"], 2)
        frost = self.cli_partial("weather", "frost-watch", "--on", DAY)
        self.assertEqual(frost["phenomenon"], "ice")
        named = self.cli_partial("weather", "phenomenon-watch", "flood", "--on", DAY)
        self.assertEqual(named["inspect_first"], ["BAL1"])


class WeatherEnergyTests(WeatherTestCase):
    def seed_consumption(self) -> None:
        from railora import energy, stock

        self.add_dmu()
        stock.assign_unit(self.store, "sam", "IC1", DAY, "DMU1")
        energy.record_consumption(self.store, "sam", "IC1", DAY, "DMU1", quantity_milli=90000)

    def test_consumption_variance_and_slip_energy(self) -> None:
        from railora import weather_energy as weather_energy

        self.seed_consumption()
        self.reading(severity="major", adhesion_risk=84)
        variance = weather_energy.consumption_variance(self.store, *RANGE)
        self.assertEqual(variance["weather_days"], [DAY])
        self.assertEqual(variance["weather"]["records"], 1)
        self.assertEqual(variance["quiet"]["records"], 0)
        slip = weather_energy.slip_energy(self.store, *RANGE)
        self.assertEqual(slip["slip_days"], [DAY])
        self.assertEqual(slip["services"], ["IC1"])

    def test_degree_day_energy_and_preheat_plan(self) -> None:
        from railora import weather_energy as weather_energy

        self.add_dmu()
        self.reading(
            phenomenon="ice",
            severity="major",
            adhesion_risk=None,
            temp_tenths_c=-80,
        )
        priced = weather_energy.degree_day_energy(self.store, *RANGE)
        self.assertGreater(priced["heating_milli_kwh"], 0)
        self.assertGreater(priced["estimated_cost_cents"], 0)
        self.reading(
            kind="forecast",
            phenomenon="ice",
            severity="major",
            adhesion_risk=None,
            temp_tenths_c=-60,
            start_min=parse_clock("12:00"),
            end_min=parse_clock("18:00"),
        )
        depth_plan = weather_energy.preheat_plan(self.store, DAY)
        self.assert_fields(depth_plan, degrees_below_zero=6, preheat_minutes_per_unit=36)
        self.assertTrue(depth_plan["partial"])

    def test_weather_energy_cli(self) -> None:
        self.seed_consumption()
        self.reading(severity="major", adhesion_risk=84)
        variance = self.cli_partial(
            "weather", "consumption-variance", "--from", "2026-12-01", "--to", DAY
        )
        self.assertEqual(variance["weather"]["records"], 1)
        priced = self.cli_ok("weather", "degree-day-energy", "--from", "2026-12-01", "--to", DAY)
        self.assertEqual(priced["heating_milli_kwh"], 0)
        depth_plan = self.cli_ok("weather", "preheat-plan", "--on", DAY)
        self.assertEqual(depth_plan["preheat_minutes_per_unit"], 0)


class WeatherCrewTests(WeatherTestCase):
    def seed_crew_weather(self) -> None:
        self.add_driver()
        self.assign_crew()
        self.reading(severity="critical", adhesion_risk=90)
        self.reading(
            phenomenon="heat",
            severity="major",
            adhesion_risk=None,
            temp_tenths_c=360,
            station_code="ALP",
            section_from=None,
            section_to=None,
            start_min=parse_clock("12:00"),
            end_min=parse_clock("18:00"),
        )

    def test_crew_exposure_and_relief_watch(self) -> None:
        from railora import weather_crew

        self.seed_crew_weather()
        exposure = weather_crew.crew_exposure(self.store, DAY)
        self.assert_fields(exposure, crew_exposed=1, exposure_weight=9)
        self.assertEqual(exposure["relief_advised"], ["DRV1"])
        self.assertTrue(exposure["partial"])
        relief = weather_crew.relief_watch(self.store, DAY)
        self.assertTrue(relief["heat_relief"])
        self.assertEqual(relief["duties"][0]["crew"], "DRV1")
        self.assertTrue(relief["partial"])

    def test_season_and_phenomenon_exposure(self) -> None:
        from railora import weather_crew

        self.seed_crew_weather()
        season = weather_crew.season_exposure(self.store, "2026-12-24", DAY)
        self.assertEqual(season["most_exposed"], "DRV1")
        self.assertEqual(season["crew"][0]["exposure_weight"], 9)
        depth_phenomena = weather_crew.phenomenon_crew(self.store, "2026-12-24", DAY)
        self.assertEqual(depth_phenomena["hardest_phenomenon"], "leaf_fall")
        quiet = weather_crew.crew_exposure(self.store, "2026-12-25")
        self.assert_fields(quiet, readings=0, crew_exposed=0)
        self.assertFalse(quiet["partial"])

    def test_weather_crew_cli(self) -> None:
        self.seed_crew_weather()
        exposure = self.cli_partial("weather", "crew-exposure", "--on", DAY)
        self.assertEqual(exposure["crew_exposed"], 1)
        relief = self.cli_partial("weather", "relief-watch", "--on", DAY)
        self.assertTrue(relief["heat_relief"])
        season = self.cli_ok("weather", "season-exposure", "--from", DAY, "--to", DAY)
        self.assertEqual(season["most_exposed"], "DRV1")


class PatrolPlanTests(WeatherTestCase):
    def test_patrol_groups_inspect_first_assets_by_place(self) -> None:
        from railora import weather_assets as asset_watch

        self.rail_asset("PTS1", "points", "poor", "2010-01-01")
        self.rail_asset("BAL1", "ballast", "critical", "2010-01-01")
        self.reading(phenomenon="ice", severity="critical", adhesion_risk=None, temp_tenths_c=-60)
        self.flood()
        plan = asset_watch.patrol_plan(self.store, DAY)
        assert plan["places_to_patrol"] == 1 and plan["assets_to_inspect"] == 2
        assert plan["patrols"][0]["place"] == "ALP-BRK"  # type: ignore[index]
        assert plan["estimated_minutes_total"] == 90 and plan["partial"] is True
        quiet_day = asset_watch.patrol_plan(self.store, "2026-12-25")
        assert quiet_day["places_to_patrol"] == 0 and quiet_day["partial"] is False
        via_cli = self.cli_partial("weather", "patrol-plan", "--on", DAY)
        assert via_cli["assets_to_inspect"] == 2


class PatrolOrderingTests(WeatherTestCase):
    def test_worse_section_is_patrolled_first(self) -> None:
        from railora import weather_assets as asset_watch

        self.rail_asset("PTS1", "points", "poor", "2010-01-01")
        from railora import assets

        assets.register_asset(
            self.store,
            "sam",
            "OHL2",
            kind="overhead_line",
            name="overhead line OHL2",
            section_from="BRK",
            section_to="CRD",
            condition_grade="critical",
            installed_on="2010-01-01",
        )
        self.reading(phenomenon="ice", severity="critical", adhesion_risk=None, temp_tenths_c=-60)
        self.reading(
            phenomenon="wind",
            severity="critical",
            adhesion_risk=None,
            temp_tenths_c=None,
            gust_kmh=130,
            wind_kmh=90,
            section_from="BRK",
            section_to="CRD",
        )
        plan = asset_watch.patrol_plan(self.store, DAY)
        places = [row["place"] for row in plan["patrols"]]  # type: ignore[union-attr]
        assert set(places) == {"ALP-BRK", "BRK-CRD"}
        scores = [row["worst_risk_score"] for row in plan["patrols"]]  # type: ignore[union-attr]
        assert scores == sorted(scores, reverse=True)
        assert plan["estimated_minutes_total"] == 130
        assert plan["assets_to_inspect"] == 2

    def test_patrol_plan_rejects_a_malformed_day(self) -> None:
        from railora import weather_assets as asset_watch
        from railora.errors import ValidationError

        with self.assertRaises(ValidationError):
            asset_watch.patrol_plan(self.store, "24-12-2026")

"""Weather: readings, restrictions, closures, treatment, seasons."""

from __future__ import annotations

import unittest
from datetime import date

from railora import asset_restrictions as asset_limits
from railora import assets, disruptions, observability, possessions, weather
from railora import weather_activations as activations
from railora import weather_impact as impact
from railora import weather_reports as reports
from railora import weather_restrictions as restrictions
from railora import weather_scenarios as scenarios
from railora import weather_seasons as seasons
from railora import weather_treatment as treatment
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase


class WeatherTestCase(ServiceTestCase):
    def reading(self, **overrides: object) -> weather.WeatherReading:
        reading_options: dict[str, object] = {
            "kind": "observed",
            "phenomenon": "leaf_fall",
            "severity": "major",
            "valid_on": DAY,
            "start_min": parse_clock("06:00"),
            "end_min": parse_clock("18:00"),
            "section_from": "ALP",
            "section_to": "BRK",
            "adhesion_risk": 80,
            "source": "lineside sensor",
            **overrides,
        }
        return weather.record_reading(self.store, "sam", **reading_options)  # type: ignore[arg-type]

    def restrict(
        self, reading: weather.WeatherReading, **overrides: object
    ) -> restrictions.WeatherRestriction:
        restriction_options: dict[str, object] = {
            "imposed_on": DAY,
            "imposed_min": parse_clock("07:00"),
            "expires_on": DAY,
            "expires_min": parse_clock("17:00"),
            "reason": "leaf-fall adhesion",
            "limit_kmh": 55,
            **overrides,
        }
        return restrictions.impose_restriction(
            self.store,
            "sam",
            reading.reference,
            **restriction_options,  # type: ignore[arg-type]
        )

    def flood(self) -> weather.WeatherReading:
        return self.reading(
            phenomenon="flood",
            severity="critical",
            adhesion_risk=None,
            precip_tenths_mm=1600,
        )

    def plan_leaf_season(self, code: str = "LEAF26") -> seasons.SeasonalPlan:
        core_plan = seasons.create_plan(
            self.store,
            "sam",
            code,
            kind="leaf_fall",
            name="Leaf-fall 2022",
            valid_from="2026-10-01",
            valid_to="2026-12-31",
            trigger_phenomenon="leaf_fall",
            adhesion_risk_at_least=70,
            speed_cap_kmh=65,
            extra_minutes_per_leg=3,
            treatment_interval_days=2,
        )
        return seasons.transition_plan(self.store, "pat", core_plan.code, "active")

    def priced_impact(self, **overrides: object) -> dict[str, object]:
        impact_options: dict[str, object] = {
            "on_date": DAY,
            "start_min": parse_clock("08:00"),
            "end_min": parse_clock("10:00"),
            **overrides,
        }
        return impact.service_impact(self.store, "ALP", "BRK", **impact_options)  # type: ignore[arg-type]

    def draft_plan(self, code: str, **overrides: object) -> seasons.SeasonalPlan:
        plan_options: dict[str, object] = {
            "kind": "leaf_fall",
            "name": f"Plan {code}",
            "valid_from": "2026-10-01",
            "valid_to": "2026-12-31",
            "trigger_phenomenon": "leaf_fall",
            "adhesion_risk_at_least": 70,
            "speed_cap_kmh": 65,
            **overrides,
        }
        return seasons.create_plan(self.store, "sam", code, **plan_options)  # type: ignore[arg-type]

    def sand_item(
        self, plan: seasons.SeasonalPlan, **overrides: object
    ) -> seasons.ChecklistItem:
        item_options: dict[str, object] = {
            "title": "Stock sand at Alpine",
            "owner": "sam",
            "due_on": "2026-09-15",
            **overrides,
        }
        return seasons.add_checklist_item(self.store, "sam", plan.code, **item_options)  # type: ignore[arg-type]

    def activate(
        self, plan: seasons.SeasonalPlan, *, at: str = "06:00", **overrides: object
    ) -> activations.SeasonalActivation:
        """Activate a plan on DAY, manually unless a reading is given."""
        options: dict[str, object] = {
            "activated_on": DAY,
            "activated_min": parse_clock(at),
            **overrides,
        }
        if "reading_reference" not in options:
            options.setdefault("authorised_by", "pat")
            options.setdefault("reason", "season conditions met")
        return activations.activate_plan(self.store, "sam", plan.code, **options)  # type: ignore[arg-type]

    def completed_sanding(
        self,
        *,
        start: str,
        end: str,
        completed_end: str,
        sand_kg: int,
        actor: str = "sam",
    ) -> treatment.TreatmentRun:
        """A BRK-CRD sanding run planned, authorised and completed."""
        self.add_dmu()
        self.add_driver()
        core_run = treatment.plan_run(
            self.store,
            actor,
            "BRK",
            "CRD",
            kind="sanding",
            run_on=DAY,
            start_min=parse_clock(start),
            end_min=parse_clock(end),
            unit_code="DMU1",
            driver_code="DRV1",
        )
        treatment.transition_run(self.store, "pat", core_run.reference, "authorised")
        return treatment.transition_run(
            self.store,
            "pat",
            core_run.reference,
            "completed",
            completed_end_min=parse_clock(completed_end),
            sand_kg=sand_kg,
        )

    def rail_asset(
        self, code: str, kind: str, condition: str, installed: str
    ) -> assets.Asset:
        return assets.register_asset(
            self.store,
            "sam",
            code,
            kind=kind,
            name=f"{kind} {code}",
            section_from="ALP",
            section_to="BRK",
            condition_grade=condition,
            installed_on=installed,
        )

    def clone_next_year(
        self, plan: seasons.SeasonalPlan, new_code: str, *, copy_checklist: bool = True
    ) -> dict[str, object]:
        return seasons.clone_plan(
            self.store,
            "sam",
            plan.code,
            new_code,
            valid_from="2027-10-01",
            valid_to="2027-12-31",
            copy_checklist=copy_checklist,
        )

    def briefing_today(self) -> dict[str, object]:
        return scenarios.morning_briefing(self.store, DAY)

    def health_and_metrics(self) -> tuple[dict[str, object], str]:
        return observability.health(
            self.store, on_date=DAY
        ), observability.metrics_text(self.store)

    def settle_done(
        self, item: seasons.ChecklistItem, on_date: str = DAY
    ) -> seasons.ChecklistItem:
        return seasons.settle_checklist_item(
            self.store, "sam", item.reference, "done", on_date=on_date
        )

    def restricted_leaf(self, risk: int = 84) -> restrictions.WeatherRestriction:
        return self.restrict(self.reading(adhesion_risk=risk), limit_kmh=55)

    def flood_closure(self) -> restrictions.WeatherRestriction:
        return self.restrict(
            self.flood(),
            limit_kmh=None,
            closure=True,
            declare_disruption=True,
            propose_possession=True,
        )


class AssessmentTests(WeatherTestCase):
    def test_threshold_bands_and_severity_floor(self) -> None:
        gust = weather.assess("wind", "major", {"gust_kmh": 95})
        self.assertEqual(gust.limit_kmh, 60)
        fog = weather.assess("fog", "minor", {"visibility_m": 150})
        self.assertEqual(fog.limit_kmh, 50)
        heat = weather.assess("heat", "minor", {"temp_tenths_c": 410})
        self.assertEqual(heat.limit_kmh, 55)
        mild_rain = weather.assess("rain", "minor", {"precip_tenths_mm": 50})
        self.assertIsNone(mild_rain.limit_kmh)
        self.assertFalse(mild_rain.closure)
        critical_mild = weather.assess("rain", "critical", {"precip_tenths_mm": 50})
        self.assertEqual(critical_mild.limit_kmh, 60)
        flood = weather.assess("flood", "critical", {"precip_tenths_mm": 900})
        self.assertTrue(flood.closure)
        deep_snow = weather.assess("snow", "critical", {"snow_cm": 45})
        self.assertTrue(deep_snow.closure)

    def test_reading_coherence_refusals(self) -> None:
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="heat", adhesion_risk=None, temp_tenths_c=120)
        with self.assert_error("weather_measure"):
            self.reading(phenomenon="fog", adhesion_risk=None, visibility_m=5000)
        with self.assert_error("weather_measure"):
            self.reading(adhesion_risk=None)
        with self.assert_error("weather_measure"):
            self.reading(
                phenomenon="wind", adhesion_risk=None, wind_kmh=80, gust_kmh=70
            )
        with self.assert_error("weather_measure"):
            self.reading(
                phenomenon="snow", adhesion_risk=None, snow_cm=10, temp_tenths_c=90
            )
        with self.assert_error("weather_window"):
            self.reading(start_min=parse_clock("18:00"), end_min=parse_clock("06:00"))
        with self.assert_error("weather reading_location"):
            self.reading(station_code="ALP")

    def test_duplicate_supersede_and_withdraw(self) -> None:
        core_forecast = self.reading(kind="forecast")
        with self.assert_error("weather_duplicate"):
            self.reading(kind="forecast", adhesion_risk=85)
        revised = self.reading(
            kind="forecast", adhesion_risk=88, supersedes=core_forecast.reference
        )
        self.assertEqual(
            weather.get_reading(self.store, core_forecast.reference).status,
            "superseded",
        )
        self.assertEqual(revised.assessment.limit_kmh, 45)
        with self.assert_error("weather_supersede"):
            self.reading(supersedes=revised.reference)
        with self.assert_error("segregation_of_duties"):
            weather.withdraw_reading(
                self.store, "sam", revised.reference, note="wrong sensor"
            )
        withdrawn = weather.withdraw_reading(
            self.store, "pat", revised.reference, note="wrong sensor"
        )
        self.assertEqual(withdrawn.status, "withdrawn")
        detail = reports.reading_detail(self.store, withdrawn.reference)
        self.assertEqual(detail["restrictions"], [])


class RestrictionTests(WeatherTestCase):
    def test_impose_effective_and_lift(self) -> None:
        core_reading = self.reading(adhesion_risk=81)
        imposed = self.restrict(core_reading)
        self.assertEqual(imposed.limit_kmh, 55)
        effective = impact.effective_limit(
            self.store, "ALP", "BRK", on_date=DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(effective["effective_kmh"], 55)
        self.assertFalse(effective["closed"])
        with self.assert_error("weather_duplicate"):
            self.restrict(core_reading)
        with self.assert_error("weather_live_restriction"):
            weather.withdraw_reading(
                self.store, "pat", core_reading.reference, note="bad"
            )
        with self.assert_error("segregation_of_duties"):
            restrictions.lift_restriction(
                self.store,
                "sam",
                imposed.reference,
                on_date=DAY,
                at_min=parse_clock("12:00"),
            )
        lifted = restrictions.lift_restriction(
            self.store,
            "pat",
            imposed.reference,
            on_date=DAY,
            at_min=parse_clock("12:00"),
            note="railhead treated",
        )
        self.assertEqual(lifted.status, "lifted")
        self.assertEqual(lifted.to_dict()["duration_minutes"], 300)

    def test_restriction_refusals(self) -> None:
        core_reading = self.reading(adhesion_risk=82)
        with self.assert_error("weather_too_loose"):
            self.restrict(core_reading, limit_kmh=80)
        with self.assert_error("weather_not_slower"):
            self.restrict(core_reading, limit_kmh=120)
        with self.assert_error("weather_closure_unwarranted"):
            self.restrict(core_reading, limit_kmh=None, closure=True)
        with self.assert_error("weather_window"):
            self.restrict(
                core_reading, imposed_on="2026-12-25", expires_on="2026-12-25"
            )
        mild = self.reading(
            phenomenon="rain",
            severity="minor",
            adhesion_risk=None,
            precip_tenths_mm=50,
            section_from="BRK",
            section_to="CRD",
        )
        with self.assert_error("weather_unjustified"):
            self.restrict(mild, limit_kmh=50)
        with self.assert_error("weather_closure_required"):
            self.restrict(self.flood(), limit_kmh=30)

    def test_station_reading_acts_on_touching_section_only(self) -> None:
        station_reading = self.reading(
            section_from=None, section_to=None, station_code="BRK"
        )
        imposed = self.restrict(
            station_reading, section_from="BRK", section_to="CRD", limit_kmh=55
        )
        self.assertEqual(imposed.section, "BRK-CRD")
        other = self.reading(
            section_from=None,
            section_to=None,
            station_code="ALP",
            start_min=parse_clock("19:00"),
            end_min=parse_clock("23:00"),
        )
        with self.assert_error("weather_section"):
            self.restrict(
                other,
                section_from="BRK",
                section_to="CRD",
                imposed_min=parse_clock("20:00"),
                expires_min=parse_clock("22:00"),
            )

    def test_closure_declares_disruption_and_proposes_possession(self) -> None:
        closure = self.restrict(
            self.flood(),
            limit_kmh=None,
            closure=True,
            reason="washout at the culvert",
            declare_disruption=True,
            propose_possession=True,
        )
        self.assertEqual(closure.kind, "closure")
        self.assertIsNotNone(closure.disruption_reference)
        linked = disruptions.get_disruption(
            self.store, closure.disruption_reference or ""
        )
        self.assertEqual(
            (linked.cause, linked.severity, linked.live), ("weather", "severe", True)
        )
        proposed = possessions.get_possession(self.store, closure.possession_id or 0)
        self.assertEqual(proposed.status, "proposed")
        effective = impact.effective_limit(
            self.store, "ALP", "BRK", on_date=DAY, at_min=parse_clock("09:00")
        )
        self.assertTrue(effective["closed"])
        self.assertIsNone(effective["effective_kmh"])
        restrictions.lift_restriction(
            self.store,
            "pat",
            closure.reference,
            on_date=DAY,
            at_min=parse_clock("16:00"),
            note="inspected and sound",
            resolve_disruption=True,
        )
        resolved = disruptions.get_disruption(
            self.store, closure.disruption_reference or ""
        )
        self.assertEqual(resolved.status, "resolved")

    def test_service_impact_prices_the_timetable(self) -> None:
        priced = self.priced_impact(limit_kmh=55)
        self.assertEqual(priced["affected"], 1)
        self.assertEqual(priced["conflicts"], 1)
        self.assertTrue(priced["partial"])
        core_entry = priced["services"][0]  # type: ignore[index]
        self.assertEqual(core_entry["verdict"], "conflict")
        self.assertEqual(core_entry["extra_minutes"], 11)
        closed = self.priced_impact(closure=True)
        self.assertEqual(closed["services"][0]["verdict"], "must_cancel_or_divert")  # type: ignore[index]
        gentle = self.priced_impact(limit_kmh=110)
        self.assertEqual(gentle["services"][0]["verdict"], "ok")  # type: ignore[index]

    def test_effective_combines_asset_and_weather_limits(self) -> None:
        self.rail_asset("RAIL1", "rail", "poor", "2010-01-01")
        asset_limits.impose_restriction(
            self.store,
            "sam",
            "RAIL1",
            limit_kmh=70,
            imposed_on=DAY,
            expires_on="2027-01-24",
            reason="rail head wear",
        )
        self.restrict(self.reading())
        effective = impact.effective_limit(
            self.store, "ALP", "BRK", on_date=DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(effective["effective_kmh"], 55)
        self.assertEqual(len(effective["asset_restrictions"]), 1)  # type: ignore[arg-type]


class TreatmentTests(WeatherTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_dmu()
        self.add_driver()

    def plan(self, **overrides: object) -> treatment.TreatmentRun:
        run_options: dict[str, object] = {
            "kind": "railhead_treatment",
            "run_on": DAY,
            "start_min": parse_clock("05:00"),
            "end_min": parse_clock("06:30"),
            "unit_code": "DMU1",
            "driver_code": "DRV1",
            **overrides,
        }
        return treatment.plan_run(self.store, "sam", "ALP", "BRK", **run_options)  # type: ignore[arg-type]

    def test_plan_authorise_complete_and_residual_risk(self) -> None:
        core_reading = self.reading(start_min=parse_clock("04:00"))
        core_run = self.plan(reading_reference=core_reading.reference)
        with self.assert_error("segregation_of_duties"):
            treatment.transition_run(
                self.store, "sam", core_run.reference, "authorised"
            )
        treatment.transition_run(self.store, "pat", core_run.reference, "authorised")
        with self.assert_error("treatment_material"):
            treatment.transition_run(
                self.store,
                "pat",
                core_run.reference,
                "completed",
                completed_end_min=parse_clock("06:20"),
            )
        completed = treatment.transition_run(
            self.store,
            "pat",
            core_run.reference,
            "completed",
            completed_end_min=parse_clock("06:20"),
            sand_kg=420,
        )
        self.assertEqual(completed.sand_kg, 420)
        core_state = treatment.adhesion_state(
            self.store, "ALP", "BRK", on_date=DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(core_state["base_risk"], 80)
        self.assertEqual(core_state["residual_risk"], 40)
        self.assertTrue(core_state["treated"])
        core_stale = treatment.adhesion_state(
            self.store, "ALP", "BRK", on_date=DAY, at_min=parse_clock("23:00")
        )
        self.assertEqual(core_stale["residual_risk"], 80)

    def test_treatment_conflicts(self) -> None:
        core_reading = self.reading(adhesion_risk=83)
        with self.assert_error("treatment_phenomenon"):
            self.plan(kind="snow_clearing", reading_reference=core_reading.reference)
        self.plan()
        with self.assert_error("treatment_unit_busy"):
            self.plan(start_min=parse_clock("06:00"), end_min=parse_clock("07:00"))
        self.assign_unit()
        with self.assert_error("treatment_committed"):
            self.plan(start_min=parse_clock("08:45"), end_min=parse_clock("09:45"))
        night = self.propose_possession("22:00", "23:30")
        possessions.transition_possession(self.store, "pat", night.id, "approved")
        with self.assert_error("treatment_possession"):
            self.plan(start_min=parse_clock("22:15"), end_min=parse_clock("23:00"))

    def test_treatment_refuses_closed_section_and_unqualified_driver(self) -> None:
        self.restrict(self.flood(), limit_kmh=None, closure=True, reason="washout")
        with self.assert_error("treatment_closed"):
            self.plan(start_min=parse_clock("08:00"), end_min=parse_clock("09:00"))
        self.add_crew("DRV2", "driver", qualify_all=False)
        with self.assert_error("treatment_driver"):
            treatment.plan_run(
                self.store,
                "sam",
                "BRK",
                "CRD",
                kind="sanding",
                run_on=DAY,
                start_min=parse_clock("05:00"),
                end_min=parse_clock("06:00"),
                unit_code="DMU1",
                driver_code="DRV2",
            )


class SeasonTests(WeatherTestCase):
    def test_plan_coherence_and_approval(self) -> None:
        with self.assert_error("season_trigger"):
            self.draft_plan(
                "BAD1",
                kind="heat",
                valid_from="2026-06-01",
                valid_to="2026-08-31",
                temp_at_least_tenths=350,
            )
        with self.assert_error("season_threshold"):
            self.draft_plan("BAD2", adhesion_risk_at_least=None)
        with self.assert_error("season_response"):
            self.draft_plan("BAD3", speed_cap_kmh=None)
        draft = self.draft_plan("LEAF26", name="Leaf-fall 2022")
        with self.assert_error("segregation_of_duties"):
            seasons.transition_plan(self.store, "sam", draft.code, "active")
        approved = seasons.transition_plan(self.store, "pat", draft.code, "active")
        self.assertEqual(approved.approved_by, "pat")

    def test_checklist_done_waive_and_overdue(self) -> None:
        core_plan = self.plan_leaf_season("LEAF26")
        core_item = self.sand_item(core_plan, title="Stock sand at Alpine")
        with self.assert_error("season_checklist_duplicate"):
            self.sand_item(core_plan, owner="pat", due_on="2026-09-20")
        with self.assert_error("segregation_of_duties"):
            seasons.settle_checklist_item(
                self.store,
                "sam",
                core_item.reference,
                "waived",
                on_date="2026-09-10",
                note="no sand",
            )
        waived = seasons.settle_checklist_item(
            self.store,
            "pat",
            core_item.reference,
            "waived",
            on_date="2026-09-10",
            note="supplier failed",
        )
        self.assertEqual(waived.status, "waived")
        late = seasons.add_checklist_item(
            self.store,
            "sam",
            core_plan.code,
            title="Brief drivers",
            owner="pat",
            due_on="2026-09-20",
        )
        self.assertTrue(late.dated_dict(date(2026, 10, 1))["overdue"])
        done = seasons.settle_checklist_item(
            self.store, "pat", late.reference, "done", on_date="2026-10-02"
        )
        self.assertEqual(done.status, "done")
        refreshed = seasons.get_plan(self.store, core_plan.code)
        self.assertEqual(refreshed.to_dict()["readiness_percent"], 100.0)

    def test_activation_by_reading_and_by_hand(self) -> None:
        core_plan = self.plan_leaf_season("WINT26")
        weak = self.reading(adhesion_risk=50)
        with self.assert_error("season_threshold"):
            self.activate(core_plan, at="06:00", reading_reference=weak.reference)
        strong = self.reading(adhesion_risk=85, section_from="BRK", section_to="CRD")
        core_live = self.activate(
            core_plan, at="06:00", reading_reference=strong.reference
        )
        self.assertEqual(core_live.plan_kind, "leaf_fall")
        with self.assert_error("season_already_active"):
            self.activate(core_plan, at="07:00", reason="still slippery")
        effective = impact.effective_limit(
            self.store, "BRK", "CRD", on_date=DAY, at_min=parse_clock("09:00")
        )
        self.assertEqual(effective["seasonal_cap_kmh"], 65)
        self.assertEqual(effective["effective_kmh"], 65)
        priced = activations.seasonal_impact(self.store, DAY)
        self.assertEqual(priced["extra_minutes_per_leg"], 3)
        self.assertEqual(priced["extra_minutes_total"], 6)
        ended = activations.end_activation(
            self.store,
            "pat",
            core_live.reference,
            ended_on=DAY,
            ended_min=parse_clock("20:00"),
        )
        self.assertEqual(ended.status, "ended")
        manual = self.activate(core_plan, at="21:00", reason="drivers report slipping")
        self.assertTrue(manual.to_dict()["manual"])
        with self.assert_error("season_live"):
            seasons.transition_plan(self.store, "pat", core_plan.code, "retired")


if __name__ == "__main__":
    unittest.main()

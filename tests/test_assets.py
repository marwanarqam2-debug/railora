"""Infrastructure assets: register, inspections, work orders, restrictions."""

from __future__ import annotations

import io
import json
import unittest
from datetime import date

from tests.railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store

from railora import (
    asset_inspections,
    asset_reports,
    asset_restrictions,
    assets,
    observability,
    possessions,
    safety,
    safety_actions,
)
from railora.cli import main


class AssetTestCase(ServiceTestCase):
    def add_asset(self, code: str = "RAIL1", **overrides: object) -> assets.Asset:
        options: dict[str, object] = {
            "kind": "rail",
            "name": f"Asset {code}",
            "section_from": "ALP",
            "section_to": "BRK",
            "installed_on": "2001-05-01",
        }
        options.update(overrides)
        return assets.register_asset(self.store, "sam", code, **options)  # type: ignore[arg-type]

    def inspect(self, code: str = "RAIL1", **overrides: object) -> dict[str, object]:
        options: dict[str, object] = {
            "inspected_on": DAY,
            "inspector": "ivy",
            "condition_grade": "poor",
        }
        options.update(overrides)
        return asset_inspections.record_inspection(
            self.store,
            "sam",
            code,
            **options,  # type: ignore[arg-type]
        )


class RegisterTests(AssetTestCase):
    def test_defaults_by_kind_and_derived_dates(self) -> None:
        rail = self.add_asset(renewal_cost_cents=85000000)
        self.assertEqual((rail.inspection_interval_days, rail.expected_life_years), (90, 30))
        self.assertEqual(rail.life_expires_on.isoformat(), "2031-05-01")
        self.assertEqual(rail.next_inspection_due_on.isoformat(), "2001-07-30")
        signal = self.add_asset(
            "SIG1",
            kind="signalling",
            section_from=None,
            section_to=None,
            station_code="ALP",
            installed_on="2018-03-01",
        )
        self.assertEqual((signal.inspection_interval_days, signal.expected_life_years), (30, 25))
        bridge = self.add_asset("BRG1", kind="bridge", installed_on="1960-06-15")
        self.assertEqual(bridge.life_expires_on.year, 2060)
        dated = rail.dated_dict(date(2026, 12, 24))
        self.assertTrue(dated["inspection_overdue"])
        self.assertFalse(dated["past_life"])
        self.assertEqual(dated["renewal_cost"], "850000.00")

    def test_location_and_validation_rules(self) -> None:
        with self.assert_error("asset_location"):
            self.add_asset(station_code="ALP")
        with self.assert_error("asset_location"):
            self.add_asset(section_from=None, section_to=None)
        with self.assert_error("no_section"):
            self.add_asset(section_from="ALP", section_to="CRD")
        with self.assert_error("validation_error"):
            self.add_asset(kind="crane")
        with self.assert_error("renewal_before_install"):
            self.add_asset(last_renewed_on="2000-01-01")
        self.add_asset()
        with self.assert_error("asset_exists"):
            self.add_asset()
        with self.assert_error("asset_not_found"):
            assets.get_asset(self.store, "NOPE1")

    def test_list_filters_worst_first_and_renew_retire(self) -> None:
        self.add_asset(condition_grade="good")
        self.add_asset("PTS1", kind="points", condition_grade="critical")
        self.add_asset(
            "LC1",
            kind="level_crossing",
            section_from=None,
            section_to=None,
            station_code="BRK",
            condition_grade="poor",
        )
        ordered = [a.code for a in assets.list_assets(self.store)]
        self.assertEqual(ordered, ["PTS1", "LC1", "RAIL1"])
        self.assertEqual(
            [a.code for a in assets.list_assets(self.store, station_code="BRK")], ["LC1"]
        )
        sectioned = assets.list_assets(self.store, section_from="BRK", section_to="ALP")
        self.assertEqual({a.code for a in sectioned}, {"RAIL1", "PTS1"})
        renewed = assets.renew_asset(
            self.store, "sam", "PTS1", on_date=DAY, renewal_cost_cents=12300
        )
        self.assertEqual((renewed.condition_grade, renewed.renewal_cost_cents), ("good", 12300))
        self.assertEqual(renewed.life_expires_on.year, 2046)
        with self.assert_error("renewal_not_later"):
            assets.renew_asset(self.store, "sam", "PTS1", on_date=DAY)
        retired = assets.retire_asset(self.store, "sam", "LC1")
        self.assertEqual(retired.status, "retired")
        with self.assert_error("asset_retired"):
            self.inspect("LC1")


class InspectionTests(AssetTestCase):
    def test_minor_finding_restates_condition_without_work(self) -> None:
        self.add_asset(condition_grade="good")
        result = self.inspect(severity="minor", findings="surface rust")
        self.assertIsNone(result["work_order"])
        self.assertEqual(assets.get_asset(self.store, "RAIL1").condition_grade, "poor")
        self.assertEqual(
            assets.get_asset(self.store, "RAIL1").next_inspection_due_on.isoformat(),
            "2027-03-24",
        )
        with self.assert_error("inspection_backdated"):
            self.inspect(inspected_on="2026-12-01")
        with self.assert_error("findings_required"):
            self.inspect(inspected_on="2026-12-25", severity="major")

    def test_major_finding_raises_work_order_only(self) -> None:
        self.add_asset()
        result = self.inspect(severity="major", findings="head wear beyond limit")
        self.assertIsNone(result["hazard"])
        order = asset_inspections.get_work_order(self.store, str(result["work_order"]))
        self.assertEqual(
            (order.severity, order.due_on, order.status), ("major", "2027-01-23", "open")
        )
        self.assertEqual(order.inspection_id, 1)

    def test_critical_finding_hazard_action_and_possession_gate(self) -> None:
        self.add_asset()
        result = self.inspect(
            condition_grade="critical", severity="critical", findings="rail head cracking"
        )
        hazard = safety.get_hazard(self.store, str(result["hazard"]))
        self.assertEqual((hazard.scope, hazard.residual_score), ("section", 20))
        action = safety_actions.get_action(self.store, str(result["safety_action"]))
        self.assertEqual((action.hazard_reference, action.due_on), (hazard.reference, "2027-01-07"))
        order = asset_inspections.get_work_order(self.store, str(result["work_order"]))
        self.assertEqual((order.due_on, order.hazard_reference), ("2026-12-31", hazard.reference))
        possession = self.propose_possession()
        with self.assert_error("safety_hazard_blocking"):
            possessions.transition_possession(self.store, "pat", possession.id, "approved")

    def test_critical_crossing_hazard_is_station_scoped(self) -> None:
        self.add_asset(
            "LC1", kind="level_crossing", section_from=None, section_to=None, station_code="BRK"
        )
        result = self.inspect(
            "LC1", condition_grade="critical", severity="critical", findings="barrier failed"
        )
        hazard = safety.get_hazard(self.store, str(result["hazard"]))
        self.assertEqual((hazard.category, hazard.station_code), ("level_crossing", "BRK"))


class WorkOrderTests(AssetTestCase):
    def test_plan_complete_with_renewal_and_state_guards(self) -> None:
        self.add_asset()
        result = self.inspect(severity="major", findings="worn rail head")
        reference = str(result["work_order"])
        wrong = self.propose_possession(from_code="BRK", to_code="CRD")
        with self.assert_error("work_order_possession_mismatch"):
            asset_inspections.plan_work_order(self.store, "sam", reference, possession_id=wrong.id)
        right = self.propose_possession()
        planned = asset_inspections.plan_work_order(
            self.store, "sam", reference, possession_id=right.id
        )
        self.assertEqual((planned.status, planned.possession_id), ("planned", right.id))
        done = asset_inspections.complete_work_order(
            self.store, "sam", reference, on_date="2026-12-26", note="rail replaced", renew=True
        )
        self.assertEqual(done.status, "completed")
        asset = assets.get_asset(self.store, "RAIL1")
        self.assertEqual((asset.last_renewed_on, asset.condition_grade), ("2026-12-26", "good"))
        with self.assert_error("work_order_state"):
            asset_inspections.cancel_work_order(self.store, "sam", reference)
        listed = asset_inspections.list_work_orders(self.store, possession_id=right.id)
        self.assertEqual([o.reference for o in listed], [reference])

    def test_manual_order_cancel_and_retire_guard(self) -> None:
        self.add_asset()
        order = asset_inspections.create_work_order(
            self.store,
            "sam",
            "RAIL1",
            title="Grind rail head",
            severity="minor",
            due_on="2027-02-01",
            estimated_cost_cents=45000,
        )
        self.assertEqual(order.to_dict()["estimated_cost"], "450.00")
        with self.assert_error("asset_live_work"):
            assets.retire_asset(self.store, "sam", "RAIL1")
        cancelled = asset_inspections.cancel_work_order(
            self.store, "sam", order.reference, note="deferred to renewal"
        )
        self.assertEqual(cancelled.completion_note, "deferred to renewal")
        self.assertEqual(assets.retire_asset(self.store, "sam", "RAIL1").status, "retired")


class RestrictionTests(AssetTestCase):
    def test_impose_expire_lift_and_effective_speed(self) -> None:
        self.add_asset(condition_grade="poor")
        restriction = asset_restrictions.impose_restriction(
            self.store,
            "sam",
            "RAIL1",
            limit_kmh=60,
            imposed_on=DAY,
            expires_on="2027-01-31",
            reason="worn rail head",
        )
        speed = asset_restrictions.effective_speed_limit(self.store, "ALP", "BRK", on_date=DAY)
        self.assertEqual((speed["line_speed_kmh"], speed["effective_kmh"]), (120, 60))
        later = asset_restrictions.effective_speed_limit(
            self.store, "BRK", "ALP", on_date="2027-02-01"
        )
        self.assertEqual(later["effective_kmh"], 120)
        with self.assert_error("segregation_of_duties"):
            asset_restrictions.lift_restriction(
                self.store, "sam", restriction.reference, on_date="2026-12-27"
            )
        lifted = asset_restrictions.lift_restriction(
            self.store, "pat", restriction.reference, on_date="2026-12-27", note="ground smooth"
        )
        self.assertEqual(lifted.status, "lifted")
        in_force = asset_restrictions.list_restrictions(self.store, on_date=DAY)
        self.assertEqual(in_force, [])

    def test_justification_and_station_asset_section(self) -> None:
        self.add_asset(condition_grade="good")
        with self.assert_error("restriction_unjustified"):
            asset_restrictions.impose_restriction(
                self.store,
                "sam",
                "RAIL1",
                limit_kmh=60,
                imposed_on=DAY,
                expires_on="2027-01-31",
                reason="just in case",
            )
        result = self.inspect(
            severity="major", findings="cracked fishplate", restrict_kmh=40, restrict_days=10
        )
        restriction = asset_restrictions.get_restriction(
            self.store, str(result["speed_restriction"])
        )
        self.assertEqual((restriction.limit_kmh, restriction.expires_on), (40, "2027-01-03"))
        self.add_asset(
            "SIG1",
            kind="signalling",
            section_from=None,
            section_to=None,
            station_code="ALP",
            condition_grade="critical",
        )
        with self.assert_error("restriction_section"):
            asset_restrictions.impose_restriction(
                self.store,
                "sam",
                "SIG1",
                limit_kmh=50,
                imposed_on=DAY,
                expires_on="2027-01-31",
                reason="interlocking fault",
            )
        named = asset_restrictions.impose_restriction(
            self.store,
            "sam",
            "SIG1",
            limit_kmh=50,
            imposed_on=DAY,
            expires_on="2027-01-31",
            reason="interlocking fault",
            section_from="ALP",
            section_to="BRK",
        )
        self.assertEqual(named.section, "ALP-BRK")
        with self.assert_error("restriction_not_slower"):
            asset_restrictions.impose_restriction(
                self.store,
                "sam",
                "SIG1",
                limit_kmh=120,
                imposed_on=DAY,
                expires_on="2027-01-31",
                reason="no effect",
                section_from="ALP",
                section_to="BRK",
            )


class ReportTests(AssetTestCase):
    def test_inspection_and_renewal_plans(self) -> None:
        self.add_asset(
            installed_on="1990-01-01", condition_grade="critical", renewal_cost_cents=90000
        )
        self.add_asset(
            "SIG1",
            kind="signalling",
            section_from=None,
            section_to=None,
            station_code="ALP",
            installed_on="2026-12-01",
            condition_grade="good",
            renewal_cost_cents=5000,
        )
        self.inspect("SIG1", inspected_on="2026-12-20", condition_grade="good")
        plan = asset_reports.inspection_plan(self.store, on_date=DAY, horizon_days=30)
        self.assertEqual([a["code"] for a in plan["overdue"]], ["RAIL1"])  # type: ignore[union-attr]
        self.assertEqual(plan["due_soon_count"], 1)
        renewal = asset_reports.renewal_plan(self.store, on_date=DAY)
        self.assertEqual(renewal["past_life_count"], 1)
        self.assertEqual(renewal["past_life_renewal_cost_cents"], 90000)
        self.assertEqual(renewal["by_kind"], {"rail": {"assets": 1, "renewal_cost_cents": 90000}})
        detail = asset_reports.asset_detail(self.store, "RAIL1", on_date=DAY)
        self.assertTrue(detail["past_life"])
        warnings = observability.health(self.store, on_date=DAY)["warnings"]
        self.assertEqual(warnings["overdue_asset_inspections"], 1)  # type: ignore[index]

    def test_cli_round_trip_and_upgrade_from_v45(self) -> None:
        db = str(self.store.path)
        out, err = io.StringIO(), io.StringIO()
        code = main(
            [
                "--db",
                db,
                "--actor",
                "sam",
                "--json",
                "asset",
                "add",
                "RAIL1",
                "--kind",
                "rail",
                "--name",
                "Up rail",
                "--section-from",
                "ALP",
                "--section-to",
                "BRK",
                "--installed",
                "2001-05-01",
                "--condition",
                "poor",
            ],
            out=out,
            err=err,
        )
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["code"], "RAIL1")
        out = io.StringIO()
        code = main(["--db", db, "asset", "speed", "ALP", "BRK", "--on", DAY], out=out, err=err)
        self.assertEqual(code, 0, err.getvalue())
        upgraded = upgraded_store(self.tmp.name, upto=45)
        try:
            self.assertGreaterEqual(upgraded.schema_version, 46)
            self.assertTrue(
                {
                    "infrastructure_assets",
                    "asset_inspections",
                    "asset_work_orders",
                    "speed_restrictions",
                }
                <= table_names(upgraded)
            )
        finally:
            upgraded.close()


if __name__ == "__main__":
    unittest.main()

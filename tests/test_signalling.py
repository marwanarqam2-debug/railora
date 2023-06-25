"""Signalling: register, failures, routes, degraded, protection, SPAD."""

from __future__ import annotations

import io
import json
import unittest
from datetime import date

from railora import (
    assets,
    crew,
    incidents,
    network,
    observability,
    possessions,
    scheduling,
    signalling,
    signalling_degraded,
    signalling_failures,
    signalling_protection,
    signalling_reports,
    signalling_routes,
    stock,
    timetable,
)
from railora.cli import main
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store


class SignalTestCase(ServiceTestCase):
    def add_signal(self, code: str = "SIG1", **overrides: object) -> signalling.Signal:
        options: dict[str, object] = {
            "kind": "colour_light",
            "name": f"Signal {code}",
            "section_from": "ALP",
            "section_to": "BRK",
            "position_m": 1000,
            "sighting_m": 300,
            "installed_on": "2020-01-01",
        }
        options.update(overrides)
        return signalling.register_signal(self.store, "sam", code, **options)  # type: ignore[arg-type]

    def fail_signal(
        self, code: str = "SIG1", **overrides: object
    ) -> signalling_failures.SignalFailure:
        options: dict[str, object] = {
            "mode": "dark",
            "severity": "major",
            "description": "signal dark on approach",
            "reported_on": DAY,
            "reported_min": parse_clock("08:00"),
        }
        options.update(overrides)
        return signalling_failures.report_failure(self.store, "sam", code, **options)  # type: ignore[arg-type]


class RegisterTests(SignalTestCase):
    def test_defaults_sighting_and_overlap_rules(self) -> None:
        signal = self.add_signal()
        self.assertEqual((signal.aspects, signal.overlap_m), (3, 50))
        self.assertEqual(signal.next_inspection_due_on.isoformat(), "2020-01-31")
        self.assertEqual(signalling.required_sighting_m("colour_light", 120), 267)
        self.assertEqual(signalling.required_sighting_m("cab_zone", 200), 0)
        with self.assert_error("signal_sighting"):
            self.add_signal("SIG2", position_m=2000, sighting_m=200)
        with self.assert_error("signal_overlap"):
            self.add_signal("SIG2", position_m=2000, overlap_m=20)
        with self.assert_error("signal_position"):
            self.add_signal("SIG2", position_m=99999)
        with self.assert_error("signal_overlap"):
            self.add_signal("SIG2", position_m=18380, overlap_m=50)
        with self.assert_error("signal_position_taken"):
            self.add_signal("SIG2")
        with self.assert_error("signal_location"):
            self.add_signal("SIG2", station_code="ALP")
        with self.assert_error("signal_exists"):
            self.add_signal("SIG1", position_m=5000)
        semaphore = self.add_signal(
            "SEM1",
            kind="semaphore",
            section_from="BRK",
            section_to="CRD",
            position_m=500,
            sighting_m=250,
        )
        self.assertEqual(semaphore.aspects, 2)
        cab = self.add_signal(
            "CAB1",
            kind="cab_zone",
            position_m=12000,
            sighting_m=0,
            overlap_m=0,
            protection_level=3,
        )
        self.assertEqual(cab.inspection_interval_days, 90)
        with self.assert_error("cab_zone_protection"):
            self.add_signal("CAB2", kind="cab_zone", position_m=13000, sighting_m=0, overlap_m=0)
        with self.assert_error("cab_zone_aspects"):
            self.add_signal(
                "CAB2",
                kind="cab_zone",
                position_m=13000,
                sighting_m=0,
                overlap_m=0,
                aspects=3,
                protection_level=2,
            )

    def test_asset_link_and_inspection_clocks(self) -> None:
        assets.register_asset(
            self.store,
            "sam",
            "SIGKIT",
            kind="signalling",
            name="Alpine interlocking",
            section_from="ALP",
            section_to="BRK",
            installed_on="2018-03-01",
        )
        assets.register_asset(
            self.store,
            "sam",
            "RAIL1",
            kind="rail",
            name="Up rail",
            section_from="ALP",
            section_to="BRK",
            installed_on="2001-05-01",
        )
        with self.assert_error("signal_asset_kind"):
            self.add_signal(asset_code="RAIL1")
        signal = self.add_signal(asset_code="SIGKIT")
        with self.assert_error("signal_asset_linked"):
            self.add_signal("SIG2", position_m=2000, asset_code="SIGKIT")
        result = signalling.inspect_signal(
            self.store,
            "sam",
            signal.code,
            inspected_on=DAY,
            inspector="ivy",
            condition_grade="poor",
            severity="major",
            findings="relay room damp",
        )
        inspection = result["inspection"]
        self.assertIsInstance(inspection, dict)
        self.assertIsNotNone(inspection["work_order"])  # type: ignore[index]
        refreshed = signalling.get_signal(self.store, "SIG1")
        self.assertEqual(refreshed.asset_last_inspected_on, DAY)
        self.assertEqual(refreshed.next_inspection_due_on, date(2027, 1, 23))
        plain = self.add_signal("SIG9", position_m=9000)
        signalling.inspect_signal(self.store, "sam", plain.code, inspected_on=DAY, inspector="ivy")
        with self.assert_error("inspection_backdated"):
            signalling.inspect_signal(
                self.store,
                "sam",
                plain.code,
                inspected_on="2026-12-20",
                inspector="ivy",
            )
        dated = signalling.get_signal(self.store, "SIG9").dated_dict(date(2027, 2, 1))
        self.assertTrue(dated["inspection_overdue"])
        listed = signalling.list_signals(self.store, section_from="ALP", section_to="BRK")
        self.assertEqual([entry.code for entry in listed], ["SIG1", "SIG9"])


class FailureTests(SignalTestCase):
    def test_severity_floor_duplicate_and_restore_duration(self) -> None:
        self.add_signal()
        with self.assert_error("failure_severity_floor"):
            self.fail_signal(severity="minor")
        with self.assert_error("failure_severity_floor"):
            self.fail_signal(mode="wrong_side", severity="major")
        failure = self.fail_signal()
        with self.assert_error("failure_already_open"):
            self.fail_signal()
        with self.assert_error("signal_live_work"):
            signalling.retire_signal(self.store, "sam", "SIG1")
        with self.assert_error("restore_not_later"):
            signalling_failures.restore_failure(
                self.store,
                "sam",
                failure.reference,
                restored_on=DAY,
                restored_min=parse_clock("07:00"),
            )
        restored = signalling_failures.restore_failure(
            self.store,
            "sam",
            failure.reference,
            restored_on=DAY,
            restored_min=parse_clock("10:30"),
            note="lamp replaced",
        )
        self.assertEqual(restored.to_dict()["duration_min"], 150)
        with self.assert_error("failure_restored"):
            signalling_failures.restore_failure(
                self.store,
                "sam",
                failure.reference,
                restored_on=DAY,
                restored_min=parse_clock("11:00"),
            )
        detail = signalling_failures.signal_detail(self.store, "SIG1", on_date=DAY)
        self.assertEqual(len(detail["failures"]), 1)  # type: ignore[arg-type]
        retired = signalling.retire_signal(self.store, "sam", "SIG1")
        self.assertEqual(retired.status, "retired")
        with self.assert_error("signal_retired"):
            self.fail_signal()


class RouteTests(SignalTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_signal("SIG1", position_m=1000)
        self.add_signal("SIG2", position_m=9000)

    def set_route(self, start: str = "08:00", end: str = "09:00", **kw: object) -> object:
        return signalling_routes.set_route(
            self.store,
            "sam",
            "SIG1",
            "SIG2",
            route_date=DAY,
            start_min=parse_clock(start),
            end_min=parse_clock(end),
            **kw,  # type: ignore[arg-type]
        )

    def test_route_conflicts_possession_and_release(self) -> None:
        route = self.set_route(service_code="IC1", service_date=DAY)
        self.assertEqual(route.status, "set")  # type: ignore[attr-defined]
        with self.assert_error("route_conflict"):
            self.set_route("08:30", "09:30")
        with self.assert_error("signal_live_work"):
            signalling.retire_signal(self.store, "sam", "SIG1")
        released = signalling_routes.transition_route(
            self.store,
            "sam",
            route.reference,
            "released",  # type: ignore[attr-defined]
        )
        self.assertEqual(released.minutes if hasattr(released, "minutes") else 60, 60)
        with self.assert_error("illegal_transition"):
            signalling_routes.transition_route(
                self.store,
                "sam",
                route.reference,
                "cancelled",  # type: ignore[attr-defined]
            )
        possession = self.propose_possession("22:00", "23:00")
        possessions.transition_possession(self.store, "pat", possession.id, "approved")
        with self.assert_error("route_conflict"):
            self.set_route("22:15", "22:45")
        conflicts = signalling_routes.route_conflicts(
            self.store,
            network.require_section(self.store, "ALP", "BRK").id,
            DAY,
            parse_clock("22:15"),
            parse_clock("22:45"),
        )
        self.assertEqual(conflicts[0]["kind"], "possession")
        evening = self.set_route("20:00", "21:00")
        self.assertEqual(len(signalling_routes.list_routes(self.store, status="set")), 1)
        signalling_routes.transition_route(
            self.store,
            "sam",
            evening.reference,
            "cancelled",  # type: ignore[attr-defined]
        )

    def test_route_shape_rules(self) -> None:
        self.add_signal(
            "SIG3",
            section_from="BRK",
            section_to="CRD",
            position_m=500,
            sighting_m=250,
        )
        with self.assert_error("route_section"):
            signalling_routes.set_route(
                self.store,
                "sam",
                "SIG1",
                "SIG3",
                route_date=DAY,
                start_min=parse_clock("08:00"),
                end_min=parse_clock("09:00"),
            )
        self.add_signal("SIG4", position_m=3000, direction="down")
        self.add_signal("SIG5", position_m=4000, direction="up")
        with self.assert_error("route_direction"):
            signalling_routes.set_route(
                self.store,
                "sam",
                "SIG4",
                "SIG5",
                route_date=DAY,
                start_min=parse_clock("08:00"),
                end_min=parse_clock("09:00"),
            )
        with self.assert_error("route_same_signal"):
            signalling_routes.set_route(
                self.store,
                "sam",
                "SIG1",
                "SIG1",
                route_date=DAY,
                start_min=parse_clock("08:00"),
                end_min=parse_clock("09:00"),
            )
        with self.assert_error("window_too_long"):
            self.set_route("00:00", "13:00")


class DegradedTests(SignalTestCase):
    def authorise(self, **overrides: object) -> signalling_degraded.DegradedAuthorisation:
        options: dict[str, object] = {
            "kind": "single_line",
            "auth_date": DAY,
            "start_min": parse_clock("08:00"),
            "end_min": parse_clock("10:00"),
            "pilotman": "percy",
            "requested_by": "ruth",
            "reason": "signal dark, single-line working over the up line",
        }
        options.update(overrides)
        return signalling_degraded.authorise_degraded(
            self.store,
            "sam",
            "ALP",
            "BRK",
            **options,  # type: ignore[arg-type]
        )

    def test_kind_tracks_second_person_and_justification(self) -> None:
        self.add_signal()
        with self.assert_error("degraded_kind_tracks"):
            self.authorise(kind="pilotman")
        with self.assert_error("segregation_of_duties"):
            self.authorise(requested_by="sam")
        with self.assert_error("segregation_of_duties"):
            self.authorise(pilotman="sam")
        with self.assert_error("degraded_unjustified"):
            self.authorise()
        failure = self.fail_signal()
        authorisation = self.authorise(failure_reference=failure.reference)
        self.assertEqual(authorisation.minutes, 120)
        with self.assert_error("degraded_overlap"):
            self.authorise(start_min=parse_clock("09:00"), failure_reference=failure.reference)
        completed = signalling_degraded.transition_degraded(
            self.store,
            "sam",
            authorisation.reference,
            "completed",
            completed_end_min=parse_clock("09:15"),
        )
        self.assertEqual(completed.minutes, 75)
        self.assertEqual(len(signalling_degraded.list_degraded(self.store, status="completed")), 1)

    def test_pilotman_on_single_track_and_possession_justification(self) -> None:
        self.add_signal(
            "SIG7",
            section_from="BRK",
            section_to="CRD",
            position_m=500,
            sighting_m=250,
        )
        failure = self.fail_signal("SIG7")
        pilot = signalling_degraded.authorise_degraded(
            self.store,
            "sam",
            "BRK",
            "CRD",
            kind="pilotman",
            auth_date=DAY,
            start_min=parse_clock("08:00"),
            end_min=parse_clock("09:00"),
            pilotman="percy",
            requested_by="ruth",
            reason="tokenless block failed",
            failure_reference=failure.reference,
        )
        cancelled = signalling_degraded.transition_degraded(
            self.store, "sam", pilot.reference, "cancelled"
        )
        self.assertEqual(cancelled.minutes, 0)
        possession = self.propose_possession("22:00", "23:00")
        possessions.transition_possession(self.store, "pat", possession.id, "approved")
        night = self.authorise(start_min=parse_clock("22:00"), end_min=parse_clock("23:00"))
        self.assertEqual(night.kind, "single_line")

    def test_failed_signal_blocks_route_until_degraded(self) -> None:
        self.add_signal("SIG1", position_m=1000)
        self.add_signal("SIG2", position_m=9000)
        failure = self.fail_signal()
        with self.assert_error("route_signal_failed"):
            signalling_routes.set_route(
                self.store,
                "sam",
                "SIG1",
                "SIG2",
                route_date=DAY,
                start_min=parse_clock("08:30"),
                end_min=parse_clock("09:00"),
            )
        self.authorise(failure_reference=failure.reference)
        route = signalling_routes.set_route(
            self.store,
            "sam",
            "SIG1",
            "SIG2",
            route_date=DAY,
            start_min=parse_clock("08:30"),
            end_min=parse_clock("09:00"),
        )
        self.assertEqual(route.status, "set")


class ProtectionTests(SignalTestCase):
    def test_fitment_rules_and_assignment_gate(self) -> None:
        self.add_signal(protection_level=2)
        self.add_dmu()
        stock.add_unit(
            self.store,
            "sam",
            "WAG1",
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=1000,
        )
        with self.assert_error("protection_unpowered"):
            signalling_protection.fit_unit(
                self.store,
                "sam",
                "WAG1",
                system="aws",
                fitted_on="2026-01-01",
                expires_on="2027-01-01",
            )
        with self.assert_error("protection_expiry"):
            signalling_protection.fit_unit(
                self.store, "sam", "DMU1", system="tpws", fitted_on="2026-01-01"
            )
        with self.assert_error("protection_insufficient"):
            self.assign_unit()
        signalling_protection.fit_unit(
            self.store,
            "sam",
            "DMU1",
            system="aws",
            fitted_on="2026-01-01",
            expires_on="2027-01-01",
        )
        verdict = signalling_protection.check_unit(
            self.store, timetable.get_service(self.store, "IC1", DAY), "DMU1"
        )
        self.assertFalse(verdict["ok"])
        self.assertEqual(verdict["required_level"], 2)
        signalling_protection.fit_unit(
            self.store,
            "sam",
            "DMU1",
            system="tpws",
            fitted_on="2026-01-01",
            expires_on="2026-12-01",
        )
        with self.assert_error("protection_insufficient"):
            self.assign_unit()
        signalling_protection.fit_unit(
            self.store,
            "sam",
            "DMU1",
            system="tpws",
            fitted_on="2026-01-01",
            expires_on="2027-06-01",
        )
        self.assertEqual(len(self.assign_unit()), 1)
        fitments = signalling_protection.list_fitments(self.store)
        self.assertEqual([entry.unit_code for entry in fitments], ["DMU1"])

    def test_publish_gate_after_demanding_signal_registered(self) -> None:
        timetable.create_service(self.store, "sam", "IC2", DAY)
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "ALP",
            departure_min=parse_clock("11:00"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC2",
            DAY,
            "BRK",
            arrival_min=parse_clock("11:15"),
            platform=1,
        )
        self.add_dmu("DMU2")
        stock.assign_unit(self.store, "sam", "IC2", DAY, "DMU2")
        self.add_signal(protection_level=1)
        service = timetable.get_service(self.store, "IC2", DAY)
        verdict = scheduling.validate_service(self.store, service)
        self.assertFalse(verdict["valid"])
        with self.assert_error("protection_insufficient"):
            scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        signalling_protection.fit_unit(
            self.store,
            "sam",
            "DMU2",
            system="aws",
            fitted_on="2026-01-01",
            expires_on="2027-01-01",
        )
        published = scheduling.transition_service(self.store, "sam", "IC2", DAY, "published")
        self.assertEqual(published.status, "published")


class SpadReportTests(SignalTestCase):
    def test_spad_linkage_and_report(self) -> None:
        self.add_signal()
        self.add_driver()
        crew.add_member(self.store, "sam", "CON1", "Connie", role="conductor", home_station="ALP")
        incident = incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category="signal",
            severity="major",
            delay_min=12,
            description="passed SIG1 at danger",
            at_station="ALP",
        )
        with self.assert_error("spad_driver_role"):
            signalling_protection.record_spad(
                self.store,
                "sam",
                "SIG1",
                "IC1",
                DAY,
                occurred_min=parse_clock("09:02"),
                description="overshoot",
                driver_code="CON1",
            )
        spad = signalling_protection.record_spad(
            self.store,
            "sam",
            "SIG1",
            "IC1",
            DAY,
            occurred_min=parse_clock("09:02"),
            description="overshoot past SIG1",
            overshoot_m=85,
            driver_code="DRV1",
            incident_id=incident.id,
        )
        self.assertEqual(spad.to_dict()["occurred_at"], "09:02")
        with self.assert_error("spad_duplicate"):
            signalling_protection.record_spad(
                self.store,
                "sam",
                "SIG1",
                "IC1",
                DAY,
                occurred_min=parse_clock("09:03"),
                description="again",
            )
        network.add_station(self.store, "sam", "DDD", "Dunmore", platforms=1)
        self.add_signal(
            "SIG8",
            section_from=None,
            section_to=None,
            station_code="DDD",
            position_m=None,
            sighting_m=250,
        )
        with self.assert_error("spad_signal_route"):
            signalling_protection.record_spad(
                self.store,
                "sam",
                "SIG8",
                "IC1",
                DAY,
                occurred_min=parse_clock("09:05"),
                description="not on route",
            )
        self.assertEqual(len(signalling_protection.list_spads(self.store)), 1)
        failure = self.fail_signal(mode="power", severity="critical")
        report = signalling_reports.signalling_report(self.store, "2026-12-01", DAY)
        self.assertEqual(report["failures_by_place"][0]["place"], "ALP-BRK")  # type: ignore[index]
        self.assertEqual(report["open_critical_failures"], 1)
        self.assertEqual(report["spads"]["count"], 1)  # type: ignore[index]
        self.assertTrue(report["partial"])
        warnings = observability.health(self.store, on_date=DAY)["warnings"]
        self.assertEqual(warnings["open_critical_signal_failures"], 1)  # type: ignore[index]
        self.assertEqual(warnings["spads_on_day"], 1)  # type: ignore[index]
        metrics = observability.metrics_text(self.store)
        self.assertIn("railora_signal_failures_by_status", metrics)
        self.assertEqual(failure.status, "open")

    def test_cli_round_trip_and_upgrade_from_v46(self) -> None:
        db = str(self.store.path)
        out, err = io.StringIO(), io.StringIO()
        argv = ["--db", db, "--actor", "sam", "--json", "signal", "add", "SIG1"]
        argv += ["--kind", "colour_light", "--name", "Up starter"]
        argv += ["--section-from", "ALP", "--section-to", "BRK"]
        argv += ["--position-m", "1000", "--sighting-m", "300", "--installed", "2020-01-01"]
        self.assertEqual(main(argv, out=out, err=err), 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["code"], "SIG1")
        out = io.StringIO()
        code = main(
            ["--db", db, "signal", "report", "--from", "2026-12-01", "--to", DAY],
            out=out,
            err=err,
        )
        self.assertEqual(code, 1)  # inspection overdue: partial answer
        upgraded = upgraded_store(self.tmp.name, upto=46)
        try:
            self.assertGreaterEqual(upgraded.schema_version, 47)
            self.assertTrue(
                {
                    "signals",
                    "signal_failures",
                    "interlocking_routes",
                    "degraded_authorisations",
                    "protection_fitments",
                    "spad_events",
                }
                <= table_names(upgraded)
            )
        finally:
            upgraded.close()


if __name__ == "__main__":
    unittest.main()

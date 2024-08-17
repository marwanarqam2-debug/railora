"""Depot operations: roads, stabling, shunt moves, report, CLI, upgrade."""

from __future__ import annotations

import json
import unittest

from railora import (
    crew,
    depot_reports,
    depots,
    maintenance,
    shunt_moves,
    stabling,
    stabling_departures,
    stock,
)
from railora.values import parse_clock
from railora_fixtures import DAY, ServiceTestCase, table_names, upgraded_store

NEXT = "2026-12-25"


class DepotTestCase(ServiceTestCase):
    """IC1 published ALP-BRK-CRD; depot ALPD at ALP with two roads."""

    def setUp(self) -> None:
        super().setUp()
        depots.add_depot(
            self.store, "sam", "ALPD", station_code="ALP", name="Alpine Depot"
        )
        depots.add_road(self.store, "sam", "ALPD", "RD1", kind="stabling", length_m=100)
        depots.add_road(
            self.store,
            "sam",
            "ALPD",
            "RD2",
            kind="maintenance",
            length_m=60,
            road_electrified=True,
        )

    def stable(
        self, unit: str = "DMU1", road: str = "RD1", depot: str = "ALPD", **kw: object
    ) -> stabling.Stabling:
        args: dict[str, object] = {
            "starts_on": NEXT,
            "starts_min": parse_clock("22:00"),
        }
        args.update(kw)
        return stabling.stable_unit(self.store, "sam", depot, road, unit, **args)  # type: ignore[arg-type]

    def add_carden_depot(self, road_length_m: int = 100) -> None:
        depots.add_depot(
            self.store, "sam", "CRDD", station_code="CRD", name="Carden Depot"
        )
        depots.add_road(
            self.store, "sam", "CRDD", "RD1", kind="stabling", length_m=road_length_m
        )

    def add_shunter(self, code: str = "SHU1") -> crew.CrewMember:
        return self.add_crew(code, "shunter")


class DepotRoadTests(DepotTestCase):
    def test_add_list_show_and_duplicates(self) -> None:
        self.assertEqual([d.code for d in depots.list_depots(self.store)], ["ALPD"])
        self.assertEqual(depots.list_depots(self.store, station_code="BRK"), [])
        with self.assert_error("depot_exists"):
            depots.add_depot(
                self.store, "sam", "ALPD", station_code="ALP", name="Again"
            )
        with self.assert_error("station_not_found"):
            depots.add_depot(
                self.store, "sam", "XXXX", station_code="ZZZ", name="Nowhere"
            )
        with self.assert_error("road_exists"):
            depots.add_road(self.store, "sam", "ALPD", "RD1", kind="wash", length_m=50)
        with self.assert_error("road_not_found"):
            depots.get_road(self.store, "ALPD", "RD9")
        roads = depots.list_roads(self.store, "ALPD")
        self.assertEqual(
            [(r.code, r.length_m, r.electrified) for r in roads],
            [("RD1", 100, False), ("RD2", 60, True)],
        )

    def test_close_road_and_depot_guards(self) -> None:
        self.add_dmu()
        self.stable()
        with self.assert_error("road_not_empty"):
            depots.set_road_status(self.store, "sam", "ALPD", "RD1", "closed")
        with self.assert_error("depot_not_empty"):
            depots.close_depot(self.store, "sam", "ALPD")
        closed = depots.set_road_status(self.store, "sam", "ALPD", "RD2", "closed")
        self.assertEqual((closed.code, closed.status), ("RD2", "closed"))
        with self.assert_error("road_closed"):
            self.stable(road="RD2")
        depots.set_road_status(self.store, "sam", "ALPD", "RD2", "open")
        alloc = stabling.list_stabling(self.store, depot="ALPD")[0]
        stabling_departures.depart_unit(
            self.store,
            "sam",
            alloc.reference,
            departed_on=NEXT,
            departed_min=parse_clock("23:00"),
        )
        self.assertEqual(depots.close_depot(self.store, "sam", "ALPD").status, "closed")
        with self.assert_error("depot_closed"):
            depots.close_depot(self.store, "sam", "ALPD")
        with self.assert_error("depot_closed"):
            depots.add_road(self.store, "sam", "ALPD", "RD3", kind="wash", length_m=50)


class StablingTests(DepotTestCase):
    def test_length_capacity_and_electrification(self) -> None:
        self.add_dmu()
        stock.add_unit(
            self.store,
            "sam",
            "DMU2",
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=90,
            length_m=85,
        )
        stock.add_unit(
            self.store,
            "sam",
            "EMU1",
            kind="emu",
            power="electric",
            home_station="ALP",
            seats=90,
            length_m=40,
        )
        self.stable("DMU1")  # default 20 m of 100 m
        with self.assert_error("road_full"):
            self.stable("DMU2")
        with self.assert_error("road_not_electrified"):
            self.stable("EMU1")
        emu_alloc = self.stable("EMU1", road="RD2")
        self.assertEqual(emu_alloc.to_dict()["starts"], "22:00")
        with self.assert_error("unit_already_stabled"):
            self.stable("EMU1", road="RD2")

    def test_unit_in_service_cannot_be_stabled(self) -> None:
        self.add_dmu()
        self.assign_unit()  # IC1 on DAY 09:00-09:30
        with self.assert_error("unit_in_service"):
            self.stable(starts_on=DAY, starts_min=parse_clock("08:00"))
        # Planned out before the service starts is fine.
        overnight_alloc = self.stable(
            starts_on=DAY,
            starts_min=parse_clock("06:00"),
            planned_out_on=DAY,
            planned_out_min=parse_clock("08:30"),
        )
        self.assertEqual(overnight_alloc.planned_out_on, DAY)
        with self.assert_error("depot_window"):
            self.stable(starts_min=600, planned_out_on=NEXT, planned_out_min=600)

    def test_arrival_and_departure_services(self) -> None:
        # Depot at CRD, IC1's destination; DMU1 in its formation.
        self.add_carden_depot(road_length_m=80)
        self.add_dmu()
        self.assign_unit()
        with self.assert_error("depot_arrival_early"):
            self.stable(
                depot="CRDD",
                starts_on=DAY,
                starts_min=parse_clock("09:10"),
                arrival_code="IC1",
                arrival_date=DAY,
            )
        with self.assert_error("depot_arrival_station"):
            self.stable(
                starts_on=DAY,
                starts_min=parse_clock("10:00"),
                arrival_code="IC1",
                arrival_date=DAY,
            )
        alloc = self.stable(
            depot="CRDD",
            starts_on=DAY,
            starts_min=parse_clock("09:45"),
            arrival_code="IC1",
            arrival_date=DAY,
        )
        self.assertEqual(alloc.arrival_service, "IC1")
        with self.assert_error("depot_departure_station"):
            stabling_departures.depart_unit(
                self.store,
                "sam",
                alloc.reference,
                departed_on=DAY,
                departed_min=parse_clock("10:00"),
                departure_code="IC1",
                departure_date=DAY,
            )
        departed = stabling_departures.depart_unit(
            self.store,
            "sam",
            alloc.reference,
            departed_on=DAY,
            departed_min=parse_clock("10:00"),
        )
        self.assertEqual((departed.status, departed.unit_code), ("departed", "DMU1"))
        with self.assert_error("stabling_departed"):
            stabling_departures.depart_unit(
                self.store,
                "sam",
                alloc.reference,
                departed_on=DAY,
                departed_min=parse_clock("11:00"),
            )

    def test_formation_stable_and_depart_together(self) -> None:
        self.add_carden_depot()
        self.add_dmu()
        self.add_dmu("DMU2")
        self.assign_unit("DMU1")
        self.assign_unit("DMU2")
        allocs = stabling.stable_formation(
            self.store,
            "sam",
            "CRDD",
            "RD1",
            "IC1",
            DAY,
            starts_min=parse_clock("09:45"),
        )
        self.assertEqual([a.unit_code for a in allocs], ["DMU1", "DMU2"])
        # Next-day return service from CRD with both units formed.
        from railora import scheduling, timetable

        timetable.create_service(self.store, "sam", "IC9", NEXT)
        timetable.add_stop(
            self.store,
            "sam",
            "IC9",
            NEXT,
            "CRD",
            departure_min=parse_clock("07:00"),
            platform=1,
        )
        timetable.add_stop(
            self.store,
            "sam",
            "IC9",
            NEXT,
            "BRK",
            arrival_min=parse_clock("07:15"),
            platform=1,
        )
        scheduling.transition_service(self.store, "sam", "IC9", NEXT, "published")
        stock.assign_unit(self.store, "sam", "IC9", NEXT, "DMU1")
        with self.assert_error("unit_not_stabled"):
            stabling_departures.depart_formation(
                self.store,
                "sam",
                "ALPD",
                "IC9",
                NEXT,
                departed_min=parse_clock("06:30"),
            )
        stock.assign_unit(self.store, "sam", "IC9", NEXT, "DMU2")
        gone = stabling_departures.depart_formation(
            self.store, "sam", "CRDD", "IC9", NEXT, departed_min=parse_clock("06:30")
        )
        self.assertEqual([a.departure_service for a in gone], ["IC9", "IC9"])
        self.assertEqual(
            stabling.list_stabling(self.store, stabling_status="stabled"), []
        )


class ShuntMoveTests(DepotTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_dmu()
        self.add_driver()
        self.add_shunter()
        self.stable()

    def plan(self, **kw: object) -> shunt_moves.ShuntMove:
        args: dict[str, object] = {
            "from_road": "RD1",
            "to_road": "RD2",
            "move_date": NEXT,
            "starts_min": parse_clock("23:00"),
            "ends_min": parse_clock("23:20"),
            "driver_code": "DRV1",
            "shunter_code": "SHU1",
        }
        args.update(kw)
        return shunt_moves.plan_move(self.store, "sam", "ALPD", "DMU1", **args)  # type: ignore[arg-type]

    def test_lifecycle_moves_allocation(self) -> None:
        move = self.plan(reason="maintenance road")
        with self.assert_error("segregation_of_duties"):
            shunt_moves.transition_move(self.store, "sam", move.reference, "authorised")
        with self.assert_error("illegal_transition"):
            shunt_moves.transition_move(self.store, "jo", move.reference, "completed")
        shunt_moves.transition_move(self.store, "jo", move.reference, "authorised")
        done = shunt_moves.transition_move(
            self.store, "sam", move.reference, "completed"
        )
        self.assertEqual((done.status, done.to_road), ("completed", "RD2"))
        self.assertEqual(done.to_dict()["minutes"], 20)
        live = stabling.list_stabling(self.store, stabling_status="stabled")
        self.assertEqual([(a.unit_code, a.road_code) for a in live], [("DMU1", "RD2")])

    def test_conflicts_crew_and_roads(self) -> None:
        self.plan()
        with self.assert_error("shunt_conflict"):
            self.plan(starts_min=parse_clock("23:10"), ends_min=parse_clock("23:30"))
        # Back-to-back on the same road is allowed.
        self.add_dmu("DMU8")
        stabling.stable_unit(
            self.store,
            "sam",
            "ALPD",
            "RD1",
            "DMU8",
            starts_on=NEXT,
            starts_min=parse_clock("21:00"),
        )
        shunt_moves.plan_move(
            self.store,
            "sam",
            "ALPD",
            "DMU8",
            from_road="RD1",
            to_road="RD2",
            move_date=NEXT,
            starts_min=parse_clock("23:20"),
            ends_min=parse_clock("23:40"),
            driver_code="DRV1",
            shunter_code="SHU1",
        )
        with self.assert_error("shunt_crew_role"):
            self.plan(driver_code="SHU1", starts_min=60, ends_min=80)
        unqualified = self.add_crew("DRV2", "driver", qualify_all=False)
        with self.assert_error("shunt_crew_unqualified"):
            self.plan(driver_code=unqualified.code, starts_min=60, ends_min=80)
        with self.assert_error("shunt_same_road"):
            self.plan(to_road="RD1", starts_min=60, ends_min=80)
        with self.assert_error("unit_not_on_road"):
            self.plan(from_road="RD2", to_road="RD1", starts_min=60, ends_min=80)
        with self.assert_error("shunt_window"):
            self.plan(starts_min=60, ends_min=62)
        moves = shunt_moves.list_moves(self.store, depot="ALPD", move_on=NEXT)
        self.assertEqual(len(moves), 2)
        cancelled = shunt_moves.transition_move(
            self.store, "sam", moves[0].reference, "cancelled"
        )
        self.assertEqual((cancelled.status, cancelled.unit_code), ("cancelled", "DMU1"))


class ReportTests(DepotTestCase):
    def test_occupancy_due_maintenance_and_forecast(self) -> None:
        self.add_dmu()
        self.add_dmu("DMU9")
        self.stable(
            "DMU1", planned_out_on="2026-12-27", planned_out_min=parse_clock("06:00")
        )
        self.stable("DMU9", road="RD2")
        maintenance.schedule_maintenance(
            self.store,
            "sam",
            "DMU9",
            kind="scheduled",
            description="brake exam",
            due_date="2026-12-23",
        )
        report = depot_reports.stabling_report(self.store, depot="ALPD", on=NEXT)
        self.assertTrue(report["partial"])  # overdue maintenance stabled
        depot = report["depots"][0]  # type: ignore[index]
        self.assertEqual(
            (depot["capacity_m"], depot["used_m"], depot["free_m"]), (160, 40, 120)
        )
        self.assertEqual(depot["occupancy_percent"], 25.0)
        self.assertEqual(depot["roads"][0]["units"], ["DMU1"])
        due = depot["maintenance_due"]
        self.assertEqual([(d["unit"], d["overdue"]) for d in due], [("DMU9", True)])
        forecast = depot["forecast"]
        self.assertEqual(len(forecast), 7)
        self.assertEqual(forecast[0]["projected_used_m"], 40)
        self.assertEqual(forecast[2]["date"], "2026-12-27")
        self.assertEqual(forecast[2]["projected_used_m"], 20)
        empty = depot_reports.stabling_report(self.store, on=NEXT)
        self.assertEqual(empty["stabled_units"], 2)


class CliAndUpgradeTests(DepotTestCase):
    def cli_ok(self, *argv: str) -> str:
        code, out, err = self.run_cli_text(*argv, json_output=True)
        self.assertEqual(code, 0, err)
        return out

    def test_cli_round_trip(self) -> None:
        self.add_dmu()
        self.add_driver()
        self.add_shunter()
        out = self.cli_ok(
            "--actor",
            "sam",
            "depot",
            "stable",
            "ALPD",
            "RD1",
            "DMU1",
            "--on",
            NEXT,
            "--at",
            "22:00",
        )
        self.assertEqual(json.loads(out)["road_code"], "RD1")
        out = self.cli_ok(
            "--actor",
            "sam",
            "depot",
            "shunt-plan",
            "ALPD",
            "DMU1",
            "--from-road",
            "RD1",
            "--to-road",
            "RD2",
            "--on",
            NEXT,
            "--start",
            "23:00",
            "--end",
            "23:20",
            "--driver",
            "DRV1",
            "--shunter",
            "SHU1",
        )
        reference = json.loads(out)["reference"]
        code, _, err = self.run_cli_text(
            "--actor", "sam", "depot", "shunt-authorise", reference, json_output=True
        )
        self.assertEqual(code, 1)
        self.assertIn("segregation_of_duties", err)
        self.cli_ok("--actor", "jo", "depot", "shunt-authorise", reference)
        out = self.cli_ok("depot", "report", "--depot", "ALPD", "--on", NEXT)
        self.assertEqual(json.loads(out)["stabled_units"], 1)
        out = self.cli_ok("depot", "show", "ALPD")
        self.assertEqual(len(json.loads(out)["roads"]), 2)

    def test_upgrade_from_v44(self) -> None:
        with upgraded_store(self.tmp.name, upto=44) as store:
            self.assertGreaterEqual(store.schema_version, 45)
            depot_tables = {
                "depots",
                "depot_roads",
                "stabling_allocations",
                "shunt_moves",
            }
            self.assertTrue(depot_tables <= table_names(store))


if __name__ == "__main__":
    unittest.main()

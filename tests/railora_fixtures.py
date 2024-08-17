"""Shared seeding through domain functions, never raw inserts."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from io import StringIO
from json import loads as json_loads
from pathlib import Path

from railora import (
    assets,
    capital,
    capital_candidates,
    capital_delivery,
    capital_funding,
    capital_scoring,
    crew,
    crew_reports,
    crew_roster,
    crossings,
    defects,
    disruption_alterations,
    disruptions,
    freight,
    freight_loads,
    freight_terminals,
    incidents,
    invoicing_customers,
    network,
    passenger_notices,
    possessions,
    predictions,
    running,
    scheduling,
    stock,
    terminal_ops,
    tickets,
    timetable,
    wagon_cycles,
    wagon_inspections,
    wagons,
)
from railora.cli import main as cli_main
from railora.errors import RailoraError
from railora.migrations import MIGRATIONS
from railora.reports import daily_summary, revenue_by_fare
from railora.store import Store
from railora.values import parse_clock

DAY = "2026-12-24"
# IC1 departs ALP at 09:00 UTC on DAY; refund/check-in/exchange ladders
# are all measured against this instant.
IC1_DEPARTURE = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)


def build_network(store: Store) -> None:
    """ALP-BRK electrified double track, BRK-CRD non-electrified single track."""
    network.add_station(store, "sam", "ALP", "Alpine Central", platforms=4, zone=1)
    network.add_station(store, "sam", "BRK", "Brookfield", platforms=2, zone=1)
    network.add_station(store, "sam", "CRD", "Carden", platforms=3, zone=2)
    network.add_section(
        store,
        "sam",
        "ALP",
        "BRK",
        length_m=18400,
        tracks=2,
        max_speed_kmh=120,
        electrified=True,
    )
    network.add_section(
        store, "sam", "BRK", "CRD", length_m=12000, tracks=1, max_speed_kmh=100
    )


def build_crossing(store: Store, code: str = "LC1", position_m: int = 3000) -> None:
    """Mill Lane passive crossing on ALP-BRK, shared by crossing suites."""
    crossings.register_crossing(
        store,
        "sam",
        code,
        name="Mill Lane",
        section_from="ALP",
        section_to="BRK",
        position_m=position_m,
        installed_on="2020-01-01",
    )


def build_service(
    store: Store,
    code: str = "IC1",
    dep: str = "09:00",
    day: str = DAY,
    publish: bool = False,
) -> timetable.Service:
    timetable.create_service(store, "sam", code, day)
    timetable.add_stop(
        store, "sam", code, day, "ALP", departure_min=parse_clock(dep), platform=1
    )
    timetable.add_stop(
        store,
        "sam",
        code,
        day,
        "BRK",
        arrival_min=parse_clock(dep) + 15,
        departure_min=parse_clock(dep) + 17,
        platform=1,
    )
    service = timetable.add_stop(
        store, "sam", code, day, "CRD", arrival_min=parse_clock(dep) + 30, platform=2
    )
    if publish:
        service = scheduling.transition_service(store, "sam", code, day, "published")
    return service


def build_ticketing(store: Store, *, seats: int = 2) -> None:
    """Network, published IC1, a seated unit in its formation, fare STD.

    Shared by the ticket/freight and season-pass suites so their setup
    cannot drift apart.
    """
    build_network(store)
    build_service(store, "IC1", dep="09:00", publish=True)
    stock.add_unit(
        store,
        "sam",
        "DMU1",
        kind="dmu",
        power="diesel",
        home_station="ALP",
        seats=seats,
    )
    stock.assign_unit(store, "sam", "IC1", DAY, "DMU1")
    tickets.add_fare(
        store,
        "sam",
        "STD",
        "Standard",
        base_cents=500,
        per_zone_cents=300,
        first_class_percent=150,
    )


class RailoraTestCase(unittest.TestCase):
    """Base case giving each test a fresh migrated database."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "network.db")

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def corrupt(self) -> None:
        """Drop the guards a hand-edited database would not have.

        Coherence suites write rows no domain path produces; foreign
        keys off and check constraints ignored is exactly the state
        an external editor or a damaged restore leaves behind.
        """
        self.store.execute("PRAGMA foreign_keys = OFF")
        self.store.execute("PRAGMA ignore_check_constraints = ON")

    def propose_possession(
        self,
        start: str = "22:00",
        end: str = "23:30",
        *,
        day: str = DAY,
        actor: str = "sam",
        from_code: str = "ALP",
        to_code: str = "BRK",
        reason: str = "rail grinding",
    ) -> possessions.Possession:
        return possessions.propose_possession(
            self.store,
            actor,
            from_code,
            to_code,
            day,
            start_min=parse_clock(start),
            end_min=parse_clock(end),
            reason=reason,
        )

    def run_cli(
        self, *argv: str, actor: str | None = "sam"
    ) -> tuple[int, dict[str, object]]:
        """One CLI invocation against this case's database, JSON parsed.

        Every suite that drives the CLI was restating the StringIO
        pair, the --db/--json framing and the payload parse; the
        framing lives here so a CLI change lands once.
        """
        out, err = StringIO(), StringIO()
        framing = ["--db", str(self.store.path), "--json"]
        if actor is not None:
            framing += ["--actor", actor]
        code = cli_main([*framing, *argv], out=out, err=err)
        payload = json_loads(out.getvalue()) if out.getvalue().strip() else {}
        return code, payload

    def cli_ok(self, *argv: str) -> dict[str, object]:
        """One CLI invocation that must succeed cleanly, payload only."""
        code, payload = self.run_cli(*argv)
        self.assertEqual(code, 0, payload)
        return payload

    def cli_list(self, *argv: str) -> list[dict[str, object]]:
        """One CLI invocation that must answer a list of rows."""
        code, payload = self.run_cli(*argv)
        self.assertEqual(code, 0, payload)
        self.assertIsInstance(payload, list)
        return payload  # type: ignore[return-value]

    def cli_partial(self, *argv: str) -> dict[str, object]:
        """One CLI invocation that must answer partial, payload only."""
        code, payload = self.run_cli(*argv)
        self.assertEqual(code, 1, payload)
        return payload

    def assert_fields(self, payload: dict[str, object], **expected: object) -> None:
        """Assert named payload fields at once, naming the field that differs."""
        for field, value in expected.items():
            self.assertEqual(payload[field], value, field)

    def run_cli_text(
        self, *argv: str, json_output: bool = False
    ) -> tuple[int, str, str]:
        """One CLI invocation as raw text, for suites asserting on output."""
        out, err = StringIO(), StringIO()
        framing = ["--db", str(self.store.path)]
        if json_output:
            framing.append("--json")
        code = cli_main([*framing, *argv], out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def assert_refused(self, code: str, call: Callable[[], object]) -> None:
        """Assert one call is refused with exactly this error code."""
        with self.assert_error(code):
            call()

    @contextmanager
    def assert_error(self, code: str) -> Iterator[None]:
        """Assert the enclosed call raises a RailoraError with exactly this code."""
        with self.assertRaises(RailoraError) as caught:
            yield
        self.assertEqual(caught.exception.code, code)


class ServiceTestCase(RailoraTestCase):
    """Network plus published IC1 (09:00 ALP-BRK-CRD), the common stage."""

    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        build_service(self.store, "IC1", dep="09:00", publish=True)

    def add_dmu(self, code: str = "DMU1", seats: int = 120) -> stock.StockUnit:
        return stock.add_unit(
            self.store,
            "sam",
            code,
            kind="dmu",
            power="diesel",
            home_station="ALP",
            seats=seats,
            max_speed_kmh=120,
        )

    def add_driver(self, code: str = "DRV1") -> crew.CrewMember:
        return self.add_crew(code, "driver")

    def _ic1_stop(self, seq: int, event: str) -> running.StopEvent:
        """The IC1 stop-event address passenger suites share."""
        return running.StopEvent("IC1", DAY, seq, event)

    def record_actual(
        self, seq: int, event: str, actual: str, **kwargs: object
    ) -> running.RunningRecord:
        """One IC1 running record at a clock time, shared by passenger suites."""
        report = running.ActualReport(parse_clock(actual), **kwargs)  # type: ignore[arg-type]
        return running.record_actual(
            self.store, "sam", self._ic1_stop(seq, event), report
        )

    def issue_prediction(
        self, seq: int, event: str, predicted: str, issued: str, **kwargs: object
    ) -> predictions.Prediction:
        """One manual IC1 prediction at clock times, shared likewise."""
        return predictions.issue_prediction(
            self.store,
            "sam",
            self._ic1_stop(seq, event),
            predicted_min=parse_clock(predicted),
            issued_min=parse_clock(issued),
            **kwargs,  # type: ignore[arg-type]
        )

    def declare_disruption(
        self, cause: str, severity: str, title: str, station: str
    ) -> disruptions.Disruption:
        """One DAY disruption at 08:00, shared by passenger suites."""
        return disruptions.declare_disruption(
            self.store,
            "sam",
            cause=cause,
            severity=severity,
            title=title,
            declared_on=DAY,
            declared_min=parse_clock("08:00"),
            station=station,
        )

    def add_alteration(
        self, disruption: disruptions.Disruption, kind: str, **kwargs: object
    ) -> object:
        """One IC1 alteration under a disruption, shared likewise."""
        return disruption_alterations.add_alteration(
            self.store,
            "sam",
            disruption.reference,
            "IC1",
            DAY,
            kind=kind,
            **kwargs,  # type: ignore[arg-type]
        )

    def seed_passenger(self) -> None:
        """A published notice and a late departure, the feed stage."""
        self.publish_notice(headline="=Delays at Brookfield")
        self.record_actual(1, "departure", "09:07", reason="crew")

    def publish_notice(self, **kwargs: object) -> passenger_notices.PassengerNotice:
        """A published online notice for DAY, shared by passenger suites."""
        defaults: dict[str, object] = {
            "headline": "Delays at Brookfield",
            "channel": "online",
            "valid_on": DAY,
            "body": "Signal failure; trains may be delayed.",
            "valid_from_min": parse_clock("09:00"),
            "valid_to_min": parse_clock("12:00"),
        }
        notice = passenger_notices.create_notice(
            self.store,
            "sam",
            passenger_notices.NoticeDraft(**{**defaults, **kwargs}),  # type: ignore[arg-type]
        )
        return passenger_notices.transition_notice(
            self.store,
            "sam",
            notice.reference,
            "published",
            at_min=parse_clock("09:05"),
        )

    def ic1_readiness(self) -> dict[str, object]:
        service = timetable.get_service(self.store, "IC1", DAY)
        return crew_reports.readiness(self.store, service)

    def report_defect(
        self, severity: str, description: str, code: str = "DMU1"
    ) -> defects.UnitDefect:
        return defects.report_defect(
            self.store, "sam", code, severity=severity, description=description
        )

    def assign_unit(self, code: str = "DMU1") -> list[stock.StockUnit]:
        return stock.assign_unit(self.store, "sam", "IC1", DAY, code)

    def add_crew(
        self, code: str, role: str, qualify_all: bool = True
    ) -> crew.CrewMember:
        member = crew.add_member(
            self.store, "sam", code, f"Name {code}", role=role, home_station="ALP"
        )
        if qualify_all:
            for station in ("ALP", "BRK", "CRD"):
                member = crew.qualify(self.store, "sam", code, station)
        return member

    def assign_crew(self, code: str = "DRV1") -> list[crew.CrewMember]:
        return crew_roster.assign_crew(self.store, "sam", "IC1", DAY, code)

    def add_duty(
        self,
        code: str,
        day: str,
        start: str,
        end_min: int,
        crew_code: str = "DRV1",
        publish: bool = False,
    ) -> None:
        """One ALP-BRK-CRD duty from a clock start to an end minute, rostered."""
        timetable.create_service(self.store, "sam", code, day)
        start_min = parse_clock(start)
        timetable.add_stop(
            self.store, "sam", code, day, "ALP", departure_min=start_min, platform=1
        )
        midpoint = (start_min + end_min) // 2
        timetable.add_stop(
            self.store,
            "sam",
            code,
            day,
            "BRK",
            arrival_min=midpoint,
            departure_min=midpoint + 2,
            platform=1,
        )
        timetable.add_stop(
            self.store, "sam", code, day, "CRD", arrival_min=end_min, platform=2
        )
        if publish:
            scheduling.transition_service(self.store, "sam", code, day, "published")
        crew_roster.assign_crew(self.store, "sam", code, day, crew_code)

    def report(
        self,
        category: str,
        severity: str,
        delay_min: int,
        description: str,
        at_station: str | None = None,
    ) -> incidents.Incident:
        return incidents.report_incident(
            self.store,
            "sam",
            "IC1",
            DAY,
            category=category,
            severity=severity,
            delay_min=delay_min,
            description=description,
            at_station=at_station,
        )


class TicketingTestCase(ServiceTestCase):
    """ServiceTestCase stage plus formation seats and fare STD."""

    seats = 2

    def setUp(self) -> None:
        # build_ticketing includes the network/service stage, so skip
        # ServiceTestCase.setUp and start from the bare database.
        RailoraTestCase.setUp(self)
        build_ticketing(self.store, seats=self.seats)

    def assert_ticket_revenue(self, cents: int) -> None:
        """Fare revenue and the daily summary must agree on ticket money."""
        revenue = revenue_by_fare(self.store, service_date=DAY)
        self.assertEqual(revenue[0]["net_cents"], cents)
        daily = daily_summary(self.store, DAY)
        self.assertEqual(daily["ticket_revenue_cents"], cents)

    def sell(self, origin: str = "ALP", destination: str = "CRD") -> tickets.Ticket:
        return tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, "STD", origin, destination
        )

    def book_freight(
        self, *, weight_kg: int = 6000, commodity: str = "timber", rate: int = 12
    ) -> freight.Consignment:
        return freight.book_consignment(
            self.store,
            "sam",
            "FR1",
            DAY,
            "ALP",
            "CRD",
            commodity=commodity,
            weight_kg=weight_kg,
            rate_cents_per_kg=rate,
        )


class FreightTestCase(TicketingTestCase):
    """Ticketing stage plus published FR1 freight through to CRD."""

    def setUp(self) -> None:
        super().setUp()
        build_freight_service(self.store, through_to_crd=True)


def build_freight_service(store: Store, *, through_to_crd: bool = False) -> None:
    """Published FR1 freight service with a 10t wagon in its formation."""
    timetable.create_service(store, "sam", "FR1", DAY, kind="freight")
    stops = [
        ("ALP", None, "20:00", 3),
        ("BRK", "20:20", "20:30" if through_to_crd else None, 2),
    ]
    if through_to_crd:
        stops.append(("CRD", "20:50", None, 1))
    for station, arrival, departure, platform in stops:
        timetable.add_stop(
            store,
            "sam",
            "FR1",
            DAY,
            station,
            arrival_min=parse_clock(arrival) if arrival else None,
            departure_min=parse_clock(departure) if departure else None,
            platform=platform,
        )
    scheduling.transition_service(store, "sam", "FR1", DAY, "published")
    stock.add_unit(
        store,
        "sam",
        "WAG1",
        kind="wagon",
        power="none",
        home_station="ALP",
        capacity_kg=10000,
    )
    stock.assign_unit(store, "sam", "FR1", DAY, "WAG1")


def build_wagon_fleet(store: Store) -> None:
    """Terminals, a customer and three profiled, inspected wagons.

    WAG1 is a flammable-permitted tank, WAG2 a covered wagon and
    WAG3 an open wagon; all inspected 2022-12-01 so fitness holds
    across the December test window.
    """
    build_network(store)
    for terminal, station, name in (
        ("ALPT", "ALP", "Alpine Freight"),
        ("CRDT", "CRD", "Carden Freight"),
    ):
        freight_terminals.add_terminal(
            store,
            "sam",
            terminal,
            station,
            name,
            handling_capacity_kg=5000000,
            handling_fee_cents_per_tonne=250,
            dwell_fee_cents_per_tonne_day=100,
        )
    invoicing_customers.add_customer(
        store, "sam", "ACME", "Acme Chemicals", credit_limit_cents=10000000
    )
    fleet = (
        ("WAG1", "tank", 60000, "none,flammable,corrosive"),
        ("WAG2", "covered", 40000, "none,flammable"),
        ("WAG3", "open", 50000, "none"),
    )
    for code, wagon_type, capacity, hazards in fleet:
        stock.add_unit(
            store,
            "sam",
            code,
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=capacity,
            length_m=16,
        )
        wagons.register_wagon(
            store,
            "sam",
            code,
            wagons.ProfileDraft(
                wagon_type=wagon_type,
                tare_kg=20000,
                volume_litres=60000 if wagon_type in ("tank", "covered") else 0,
                owner_code="ACME" if code == "WAG1" else None,
                permitted_hazards=hazards,
                built_year=2015,
            ),
        )
        wagon_inspections.record_inspection(
            store,
            "sam",
            code,
            wagon_inspections.InspectionDraft(
                kind="periodic",
                inspected_on="2026-12-01",
                inspector="pat",
                result="pass",
            ),
        )


class WagonTestCase(RailoraTestCase):
    """The wagon fleet stage: terminals, customer, three wagons."""

    def setUp(self) -> None:
        super().setUp()
        build_wagon_fleet(self.store)

    def assign(
        self,
        unit: str = "WAG1",
        *,
        load_state: str = "loaded",
        depart: str = "2026-12-24",
        arrive: str = "2026-12-25",
        origin: str = "ALPT",
        destination: str = "CRDT",
        **kwargs: object,
    ) -> wagon_cycles.WagonAssignment:
        defaults: dict[str, object] = {
            "commodity": "diesel" if load_state == "loaded" else "",
            "hazard_class": "flammable" if load_state == "loaded" else "none",
            "weight_kg": 40000 if load_state == "loaded" else 0,
            "customer_code": "ACME" if load_state == "loaded" else None,
        }
        draft = wagon_cycles.AssignmentDraft(
            unit_code=unit,
            origin_terminal=origin,
            destination_terminal=destination,
            load_state=load_state,
            planned_depart_on=depart,
            planned_arrive_on=arrive,
            **{**defaults, **kwargs},  # type: ignore[arg-type]
        )
        return wagon_cycles.plan_assignment(self.store, "sam", draft)

    def slot(
        self,
        terminal: str = "ALPT",
        *,
        kind: str = "loading",
        starts: str = "08:00",
        ends: str = "12:00",
        capacity: int = 2,
        day: str = "2026-12-24",
    ) -> terminal_ops.HandlingSlot:
        """One handling slot on the fixture diary, stated whole."""
        return terminal_ops.create_slot(
            self.store,
            "sam",
            terminal,
            slot_date=day,
            starts_min=parse_clock(starts),
            ends_min=parse_clock(ends),
            kind=kind,
            capacity_wagons=capacity,
        )

    def inspection(
        self, unit: str = "WAG1", **kwargs: object
    ) -> wagon_inspections.WagonInspection:
        """One inspection record, brake test on WAG1 unless restated."""
        defaults: dict[str, object] = {
            "kind": "brake_test",
            "inspected_on": "2026-12-20",
            "inspector": "pat",
            "result": "pass",
        }
        draft = wagon_inspections.InspectionDraft(**{**defaults, **kwargs})  # type: ignore[arg-type]
        return wagon_inspections.record_inspection(self.store, "sam", unit, draft)

    def detention(
        self, unit: str = "WAG1", **kwargs: object
    ) -> wagon_inspections.WagonDetention:
        """One customs detention, restated by keyword where a test differs."""
        defaults: dict[str, object] = {
            "reason": "customs",
            "authority": "border agency",
            "detained_on": "2026-12-24",
        }
        draft = wagon_inspections.DetentionDraft(**{**defaults, **kwargs})  # type: ignore[arg-type]
        return wagon_inspections.detain_wagon(self.store, "sam", unit, draft)

    def load(self) -> freight_loads.FreightLoad:
        """One ALPT-CRDT load ready for flows to consolidate into."""
        return freight_loads.create_load(
            self.store,
            "sam",
            "ALPT",
            "CRDT",
            planned_on="2026-12-24",
            capacity_kg=100000,
        )

    def goods_leg(self, *, arrive: str, release: str) -> wagon_cycles.WagonAssignment:
        """WAG2's plain goods leg, the second sample SLA tests measure."""
        return self.run_assignment(
            "WAG2",
            commodity="goods",
            hazard_class="none",
            weight_kg=10000,
            depart="2026-12-24",
            arrive=arrive,
            release=release,
        )

    def add_wagon(self, code: str, capacity_kg: int = 30000) -> stock.StockUnit:
        """One unprofiled wagon unit at ALP, for register refusals."""
        return stock.add_unit(
            self.store,
            "sam",
            code,
            kind="wagon",
            power="none",
            home_station="ALP",
            capacity_kg=capacity_kg,
        )

    def run_assignment(
        self,
        unit: str = "WAG1",
        *,
        depart: str = "2026-12-24",
        arrive: str = "2026-12-25",
        release: str = "2026-12-28",
        **kwargs: object,
    ) -> wagon_cycles.WagonAssignment:
        """One assignment taken planned to released on stated dates."""
        leg = self.assign(unit, depart=depart, arrive=arrive, **kwargs)
        wagon_cycles.transition_assignment(
            self.store, "sam", leg.reference, "in_transit", on_date=depart
        )
        wagon_cycles.transition_assignment(
            self.store, "sam", leg.reference, "arrived", on_date=arrive
        )
        return wagon_cycles.transition_assignment(
            self.store, "sam", leg.reference, "released", on_date=release
        )


def upgraded_store(directory: str, *, upto: int) -> Store:
    """A database built at schema ``upto``, reopened so migrations run."""
    path = Path(directory) / "old.db"
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA foreign_keys = ON")
    for version, statements in MIGRATIONS:
        if version > upto:
            break
        for statement in statements:
            connection.execute(statement)
        connection.execute(f"PRAGMA user_version = {version}")
    connection.commit()
    connection.close()
    return Store(path)


def table_names(store: Store) -> set[str]:
    return {
        row["name"]
        for row in store.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def build_capital_stage(store: Store) -> None:
    """Network, three assets of differing age, an approved programme.

    RAIL1 is critical and past its 30-year life, PTS1 poor and
    near expiry, SIG1 good and young; CP27 budgets 2027-2028 at
    five million a year with a confirmed grant tranche in 2027,
    so candidate, scoring and allocation suites share one stage.
    """
    build_network(store)
    assets.register_asset(
        store,
        "sam",
        "RAIL1",
        kind="rail",
        name="Up line rail",
        section_from="ALP",
        section_to="BRK",
        condition_grade="critical",
        installed_on="1990-01-01",
        renewal_cost_cents=100_000_00,
    )
    assets.register_asset(
        store,
        "sam",
        "PTS1",
        kind="points",
        name="Alpine points",
        station_code="ALP",
        condition_grade="poor",
        installed_on="2010-01-01",
        renewal_cost_cents=40_000_00,
    )
    assets.register_asset(
        store,
        "sam",
        "SIG1",
        kind="signalling",
        name="Alpine signalling",
        station_code="ALP",
        condition_grade="good",
        installed_on="2024-01-01",
        renewal_cost_cents=60_000_00,
    )
    capital.create_programme(
        store,
        "sam",
        "CP27",
        name="Renewals 2027-2028",
        starts_year=2027,
        ends_year=2028,
    )
    capital.set_year_budget(store, "sam", "CP27", 2027, budget_cents=500_000_00)
    capital.set_year_budget(store, "sam", "CP27", 2028, budget_cents=500_000_00)
    capital.set_programme_status(store, "pat", "CP27", "active")
    tranche = capital_funding.pledge_tranche(
        store,
        "sam",
        capital_funding.TrancheDraft(
            "CP27", 2027, "grant", 400_000_00, expires_on="2027-12-31"
        ),
    )
    capital_funding.set_tranche_status(store, "pat", tranche.reference, "confirmed")


class CapitalTestCase(RailoraTestCase):
    """The capital stage: assets, programme, confirmed grant."""

    def setUp(self) -> None:
        super().setUp()
        build_capital_stage(self.store)

    def second_section_asset(self) -> None:
        """A second rail asset on ALP-BRK, for bundle judgement."""
        assets.register_asset(
            self.store,
            "sam",
            "RAIL2",
            kind="rail",
            name="Down line rail",
            section_from="ALP",
            section_to="BRK",
            condition_grade="poor",
            installed_on="1995-06-01",
            renewal_cost_cents=50_000_00,
        )

    def tranche(self) -> capital_funding.FundingTranche:
        return capital_funding.list_tranches(self.store, status="confirmed")[0]

    def candidate(
        self, asset_code: str = "RAIL1", **kwargs: object
    ) -> capital_candidates.Candidate:
        defaults: dict[str, object] = {
            "title": f"Renew {asset_code}",
            "reason": "life_expired",
            "annual_benefit_cents": 20_000_00,
            "safety_points": 80,
            "reliability_points": 60,
            "capacity_points": 20,
            "target_year": 2027,
            "programme_code": "CP27",
        }
        draft = capital_candidates.CandidateDraft(
            asset_code=asset_code,
            **{**defaults, **kwargs},  # type: ignore[arg-type]
        )
        return capital_candidates.propose_candidate(self.store, "sam", draft)

    def approved_candidate(
        self, asset_code: str = "RAIL1", **kwargs: object
    ) -> capital_candidates.Candidate:
        candidate = self.candidate(asset_code, **kwargs)
        capital_scoring.assess_candidate(
            self.store, "sam", candidate.reference, on_date=DAY
        )
        return capital_candidates.set_candidate_status(
            self.store, "pat", candidate.reference, "approved"
        )

    def defer_verdict_candidate(self) -> capital_candidates.Candidate:
        """A young, good asset proposed with no benefit or points."""
        return self.candidate(
            "SIG1",
            reason="obsolescence",
            annual_benefit_cents=0,
            safety_points=0,
            reliability_points=0,
            capacity_points=0,
        )

    def defer(
        self, candidate: capital_candidates.Candidate, *, to_year: int = 2028
    ) -> capital_candidates.Candidate:
        draft = capital_candidates.DeferralDraft(
            to_year=to_year, on_date=DAY, reason="grant reprofiled", risk_points=45
        )
        return capital_candidates.defer_candidate(
            self.store, "pat", candidate.reference, draft
        )

    def allocate(
        self, candidate: capital_candidates.Candidate, amount_cents: int
    ) -> capital_delivery.Allocation:
        return capital_delivery.allocate(
            self.store,
            "sam",
            candidate.reference,
            self.tranche().reference,
            amount_cents=amount_cents,
        )

    def allocate_from(
        self,
        candidate: capital_candidates.Candidate,
        tranche: capital_funding.FundingTranche,
        amount_cents: int,
    ) -> capital_delivery.Allocation:
        return capital_delivery.allocate(
            self.store,
            "sam",
            candidate.reference,
            tranche.reference,
            amount_cents=amount_cents,
        )

    def link(
        self, candidate: capital_candidates.Candidate, possession_id: int, **kwargs: str
    ) -> capital_delivery.PossessionLink:
        return capital_delivery.link_possession(
            self.store, "sam", candidate.reference, possession_id, **kwargs
        )

    def spend(
        self,
        candidate: capital_candidates.Candidate,
        draft: capital_delivery.SpendDraft,
    ) -> capital_delivery.Spend:
        return capital_delivery.record_spend(
            self.store, "sam", candidate.reference, draft
        )


def build_revenue_stage(store: Store) -> None:
    """Ticketing stage plus a live catalogue, policy and account.

    FLEX refunds 90% at 48h and nothing inside it for a 5.00
    exchange fee; ADV21 offers STD online at a 20% discount with
    21 days of notice against that policy; ACME travels on account
    at 10% inside a 1000.00 limit. Pricing, quota, corporate and
    board suites share the stage so their figures agree.
    """
    from railora import revenue, revenue_corporate

    build_ticketing(store, seats=10)
    revenue.create_policy(store, "sam", "FLEX", name="Flexible advance")
    revenue.add_tier(store, "sam", "FLEX", min_hours=48, refund_bp=9000)
    revenue.add_tier(
        store, "sam", "FLEX", min_hours=0, refund_bp=0, exchange_fee_cents=500
    )
    revenue.set_policy_status(store, "pat", "FLEX", "active")
    revenue.create_entry(
        store,
        "sam",
        revenue.CatalogueDraft(
            code="ADV21",
            fare_code="STD",
            title="Advance 21",
            valid_from="2026-01-01",
            valid_to="2027-12-31",
            channel="online",
            advance_min_days=21,
            discount_bp=2000,
            refund_policy_code="FLEX",
        ),
    )
    revenue.set_entry_status(store, "pat", "ADV21", "active", on_date=DAY)
    revenue_corporate.create_account(
        store,
        "sam",
        revenue_corporate.AccountDraft(
            code="ACME",
            name="Acme Ltd",
            credit_limit_cents=1000_00,
            discount_bp=1000,
            terms_days=30,
        ),
    )


class RevenueTestCase(RailoraTestCase):
    """The revenue stage: ticketing, live entry and policy, account."""

    def setUp(self) -> None:
        super().setUp()
        build_revenue_stage(self.store)

    def sell(self, origin: str = "ALP", destination: str = "CRD") -> tickets.Ticket:
        return tickets.sell_ticket(
            self.store, "sam", "IC1", DAY, "STD", origin, destination
        )

    def add_rule(self, **kwargs: object) -> object:
        from railora import revenue_pricing

        defaults: dict[str, object] = {
            "catalogue_code": "ADV21",
            "name": "Filling fast",
            "kind": "demand",
            "threshold_bp": 5000,
            "adjustment_bp": 1000,
            "priority": 10,
        }
        rule = revenue_pricing.create_rule(
            self.store,
            "sam",
            revenue_pricing.RuleDraft(**{**defaults, **kwargs}),  # type: ignore[arg-type]
        )
        return revenue_pricing.set_rule_status(
            self.store, "pat", rule.reference, "active"
        )

    def add_operators(self) -> None:
        """HOME 70% and NEIGH 30% network-wide through 2027."""
        from railora import revenue_allocation

        for code, share in (("HOME", 7000), ("NEIGH", 3000)):
            revenue_allocation.create_operator(self.store, "sam", code, name=code)
            agreement = revenue_allocation.create_agreement(
                self.store,
                "sam",
                revenue_allocation.AgreementDraft(
                    operator_code=code,
                    share_bp=share,
                    valid_from="2026-01-01",
                    valid_to="2027-12-31",
                ),
            )
            revenue_allocation.set_agreement_status(
                self.store, "pat", agreement.reference, "active"
            )

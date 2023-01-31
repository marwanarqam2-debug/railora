"""Freight terminals: handling capacity, fees and section capacity.

A terminal is a station's freight face -- one per station -- capping
the tonnage it handles per day and charging handling per tonne and
dwell per tonne-day. Sections likewise carry a daily freight
capacity; setting it to zero closes the section to flow routing
without touching the passenger network. Flow planning in
:mod:`railora.freight_flows` enforces both caps.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

TERMINAL_STATUSES = ("active", "closed")


@dataclass(frozen=True)
class FreightTerminal(records.Record):
    code: str
    station_code: str
    name: str
    handling_capacity_kg: int
    handling_fee_cents_per_tonne: int
    dwell_fee_cents_per_tonne_day: int
    status: str


_terminal_from_row = records.row_factory(FreightTerminal)


def get_terminal(store: Store, code: str) -> FreightTerminal:
    wanted = values.require_code(code, field="terminal code")
    return get_one(
        store,
        "SELECT * FROM freight_terminals WHERE code = ?",
        wanted,
        _terminal_from_row,
        "freight terminal",
        "terminal_not_found",
    )


def active_terminal(store: Store, code: str, role: str) -> FreightTerminal:
    terminal = get_terminal(store, code)
    if terminal.status != "active":
        raise StateError(f"{role} terminal {terminal.code} is closed", code="terminal_closed")
    return terminal


def terminals_by_station(store: Store) -> dict[str, FreightTerminal]:
    return {terminal.station_code: terminal for terminal in list_terminals(store)}


def add_terminal(
    store: Store,
    actor: str | None,
    code: str,
    station_code: str,
    name: str,
    *,
    handling_capacity_kg: int,
    handling_fee_cents_per_tonne: int = 0,
    dwell_fee_cents_per_tonne_day: int = 0,
) -> FreightTerminal:
    """Open a freight terminal at a station; one terminal per station."""
    terminal_code = values.require_code(code, field="terminal code")
    terminal_name = values.require_text(name, field="terminal name", max_length=120)
    capacity = values.int_range(handling_capacity_kg, "handling_capacity_kg", 1, 100000000)
    handling_fee = values.int_range(
        handling_fee_cents_per_tonne, "handling_fee_cents_per_tonne", 0, 1000000
    )
    dwell_fee = values.int_range(
        dwell_fee_cents_per_tonne_day, "dwell_fee_cents_per_tonne_day", 0, 1000000
    )
    with store.mutation(actor) as who:
        host = network.get_station(store, station_code)
        if store.fetchone("SELECT code FROM freight_terminals WHERE code = ?", (terminal_code,)):
            raise ConflictError(
                f"freight terminal {terminal_code} already exists", code="terminal_exists"
            )
        host_clash = store.fetchone(
            "SELECT code FROM freight_terminals WHERE station_code = ?", (host.code,)
        )
        if host_clash is not None:
            raise ConflictError(
                f"station {host.code} already hosts terminal {host_clash['code']}",
                code="station_has_terminal",
            )
        store.execute(
            "INSERT INTO freight_terminals(code, station_code, name, handling_capacity_kg, "
            "handling_fee_cents_per_tonne, dwell_fee_cents_per_tonne_day, status, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                terminal_code,
                host.code,
                terminal_name,
                capacity,
                handling_fee,
                dwell_fee,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "freight.terminal_add", "freight_terminal", terminal_code, host.code)
    return get_terminal(store, terminal_code)


def set_terminal_status(store: Store, actor: str | None, code: str, status: str) -> FreightTerminal:
    wanted = values.require_choice(status, TERMINAL_STATUSES, field="status")
    with store.mutation(actor) as who:
        terminal = get_terminal(store, code)
        if terminal.status == wanted:
            raise StateError(
                f"terminal {terminal.code} is already {wanted}", code="terminal_status_unchanged"
            )
        store.execute(
            "UPDATE freight_terminals SET status = ? WHERE code = ?", (wanted, terminal.code)
        )
        store.audit(who, f"freight.terminal_{wanted}", "freight_terminal", terminal.code, wanted)
    return get_terminal(store, code)


def list_terminals(store: Store, *, status: str | None = None) -> list[FreightTerminal]:
    wanted = values.choice_or_none(status, TERMINAL_STATUSES, field="status")
    return store.query(
        "SELECT * FROM freight_terminals WHERE (? IS NULL OR status = ?) ORDER BY code",
        (wanted, wanted),
        _terminal_from_row,
    )


def set_section_capacity(
    store: Store, actor: str | None, from_code: str, to_code: str, *, capacity_kg: int
) -> dict[str, object]:
    """Set a section's daily freight capacity; zero closes it to flows."""
    capacity = values.int_range(capacity_kg, "capacity_kg", 0, 100000000)
    with store.mutation(actor) as who:
        origin_station = network.get_station(store, from_code)
        destination_station = network.get_station(store, to_code)
        leg_section = network.section_between(store, origin_station.code, destination_station.code)
        if leg_section is None:
            raise ConflictError(
                f"no track section connects {origin_station.code} and {destination_station.code}",
                code="no_section",
            )
        store.execute(
            "UPDATE sections SET freight_capacity_kg = ? WHERE id = ?", (capacity, leg_section.id)
        )
        store.audit(
            who,
            "freight.section_capacity",
            "section",
            str(leg_section.id),
            f"{origin_station.code}-{destination_station.code} {capacity}kg/day",
        )
        updated = network.get_section(store, leg_section.id)
    return updated.to_dict()


def terminal_corridor(
    store: Store, origin_code: str, destination_code: str
) -> tuple[FreightTerminal, FreightTerminal]:
    """An active origin/destination terminal pair on distinct stations."""
    origin = active_terminal(store, origin_code, "origin")
    destination = active_terminal(store, destination_code, "destination")
    if origin.code == destination.code:
        raise ValidationError("origin and destination terminals are the same")
    values.require_distinct_stations(origin.station_code, destination.station_code)
    return origin, destination

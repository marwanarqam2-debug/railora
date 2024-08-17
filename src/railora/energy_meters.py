"""Traction energy meters and their cumulative readings.

Split from :mod:`railora.energy` at the metering seam: rates and
per-service consumption stay there, while the installed meters --
one active per electrified section or electric unit -- and the
monotonic cumulative readings taken from them live here. Usage over
a range is the counter delta between bracketing readings, priced at
the electric rate from :mod:`railora.energy`; without both brackets
the honest answer is an error, not an interpolation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import energy, network, records, stock, values
from railora.errors import ConflictError, IntegrityConflictError, StateError
from railora.store import Store, utc_now_iso

METER_KINDS = ("section", "unit")
METER_STATUSES = ("active", "retired")


@dataclass(frozen=True)
class EnergyMeter(records.Record):
    code: str
    kind: str
    section_id: int | None
    unit_id: int | None
    installed_on: str
    status: str
    section: str | None = None
    unit_code: str | None = None

    presentation_drop: ClassVar[tuple[str, ...]] = ("section_id", "unit_id")


_meter_from_row = records.row_factory(EnergyMeter)

_METER_SELECT = (
    "SELECT m.*, CASE WHEN s.id IS NULL THEN NULL "
    "ELSE s.from_code || '-' || s.to_code END AS section, u.code AS unit_code "
    "FROM energy_meters m LEFT JOIN sections s ON s.id = m.section_id "
    "LEFT JOIN stock_units u ON u.id = m.unit_id "
)


def add_meter(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    installed_on: str,
    section_from: str | None = None,
    section_to: str | None = None,
    unit_code: str | None = None,
) -> EnergyMeter:
    meter_code = values.require_code(code, field="meter code")
    meter_kind = values.require_choice(kind, METER_KINDS, field="kind")
    installed = values.parse_date(installed_on, field="installed_on").isoformat()
    with store.mutation(actor) as who:
        if store.fetchone(
            "SELECT code FROM energy_meters WHERE code = ?", (meter_code,)
        ):
            raise ConflictError(
                f"meter {meter_code} already exists", code="meter_exists"
            )
        section_id = unit_id = None
        if meter_kind == "section":
            if not section_from or not section_to or unit_code:
                raise ConflictError(
                    "a section meter needs --section-from/--section-to and no unit",
                    code="meter_target",
                )
            section = network.section_between(store, section_from, section_to)
            if section is None:
                raise ConflictError(
                    f"no section between {section_from} and {section_to}",
                    code="section_not_found",
                )
            if not section.electrified:
                raise ConflictError(
                    "a traction meter on a non-electrified section measures nothing",
                    code="section_not_electrified",
                )
            section_id = section.id
        else:
            if not unit_code or section_from or section_to:
                raise ConflictError(
                    "a unit meter needs a unit and no section", code="meter_target"
                )
            add_unit = stock.get_unit(store, unit_code)
            if add_unit.power != "electric":
                raise ConflictError(
                    f"unit {add_unit.code} is {add_unit.power}; a kWh meter needs an electric unit",
                    code="meter_unit_not_electric",
                )
            unit_id = add_unit.id
        try:
            store.execute(
                "INSERT INTO energy_meters(code, kind, section_id, unit_id, installed_on, "
                "status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    meter_code,
                    meter_kind,
                    section_id,
                    unit_id,
                    installed,
                    who,
                    utc_now_iso(),
                ),
            )
        except IntegrityConflictError as exc:
            raise ConflictError(
                "that section or unit already has an active meter",
                code="meter_duplicate",
            ) from exc
        store.audit(who, "energy.meter_add", "energy_meter", meter_code, meter_kind)
    return get_meter(store, meter_code)


get_meter = records.key_getter(
    _METER_SELECT + "WHERE m.code = ?",
    _meter_from_row,
    "meter",
    "meter_not_found",
    prepare=lambda code: values.require_code(str(code), field="meter code"),
)


list_meters = records.list_factory(
    _METER_SELECT,
    _meter_from_row,
    "m.code",
    (records.choice_filter("status", "m.status", METER_STATUSES, field="status"),),
)


def retire_meter(store: Store, actor: str | None, code: str) -> EnergyMeter:
    with store.mutation(actor) as who:
        meter = get_meter(store, code)
        if meter.status != "active":
            raise StateError(
                f"meter {meter.code} is already retired", code="meter_retired"
            )
        store.execute(
            "UPDATE energy_meters SET status = 'retired' WHERE code = ?", (meter.code,)
        )
        store.audit(who, "energy.meter_retire", "energy_meter", meter.code, meter.kind)
    return get_meter(store, code)


def record_reading(
    store: Store,
    actor: str | None,
    meter_code: str,
    *,
    read_on: str,
    cumulative_milli_kwh: int,
    regenerated_milli_kwh: int = 0,
) -> values.Report:
    """Append a cumulative reading; both counters only move forward.

    A reading is checked against its neighbours on both sides, so a
    backdated entry cannot quietly break monotonicity either.
    """
    day = values.parse_date(read_on, field="read_on").isoformat()
    cumulative = values.require_int_range(
        cumulative_milli_kwh, field="cumulative_milli_kwh", minimum=0, maximum=10**12
    )
    regenerated = values.require_int_range(
        regenerated_milli_kwh, field="regenerated_milli_kwh", minimum=0, maximum=10**12
    )
    with store.mutation(actor) as who:
        meter = get_meter(store, meter_code)
        if meter.status != "active":
            raise StateError(f"meter {meter.code} is retired", code="meter_retired")
        if day < meter.installed_on:
            raise ConflictError(
                f"reading predates meter installation {meter.installed_on}",
                code="reading_before_install",
            )
        neighbours = store.fetchall(
            "SELECT read_on, cumulative_milli_kwh, regenerated_milli_kwh FROM energy_readings "
            "WHERE meter_code = ? AND read_on <> ? ORDER BY read_on",
            (meter.code, day),
        )
        for row in neighbours:
            before = row["read_on"] < day
            for field, value in (
                ("cumulative_milli_kwh", cumulative),
                ("regenerated_milli_kwh", regenerated),
            ):
                if (before and row[field] > value) or (
                    not before and row[field] < value
                ):
                    raise ConflictError(
                        f"{field} would move backwards against the {row['read_on']} reading",
                        code="reading_not_monotonic",
                    )
        try:
            store.execute(
                "INSERT INTO energy_readings(meter_code, read_on, cumulative_milli_kwh, "
                "regenerated_milli_kwh, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (meter.code, day, cumulative, regenerated, who, utc_now_iso()),
            )
        except IntegrityConflictError as exc:
            raise ConflictError(
                f"meter {meter.code} already has a reading on {day}",
                code="reading_exists",
            ) from exc
        store.audit(who, "energy.reading", "energy_meter", meter.code, day)
    return reading_entry(store, meter.code, day)


def reading_entry(store: Store, meter_code: str, read_on: str) -> values.Report:
    reading_row = store.fetchone(
        "SELECT meter_code, read_on, cumulative_milli_kwh, regenerated_milli_kwh, created_by "
        "FROM energy_readings WHERE meter_code = ? AND read_on = ?",
        (meter_code, read_on),
    )
    entry = dict(records.require_row(reading_row, "reading"))
    entry["cumulative_kwh"] = values.format_milli(int(entry["cumulative_milli_kwh"]))
    entry["regenerated_kwh"] = values.format_milli(int(entry["regenerated_milli_kwh"]))
    return entry


def list_readings(store: Store, meter_code: str) -> list[values.Report]:
    meter = get_meter(store, meter_code)
    reading_rows = store.fetchall(
        "SELECT read_on FROM energy_readings WHERE meter_code = ? ORDER BY read_on",
        (meter.code,),
    )
    return [
        reading_entry(store, meter.code, str(row["read_on"])) for row in reading_rows
    ]


def meter_usage(
    store: Store, meter_code: str, from_date: str, to_date: str
) -> values.Report:
    """Net kWh between the readings bracketing a range, priced at the rate.

    Usage is the counter delta between the last reading on or before
    ``from_date`` and the last on or before ``to_date``; without both
    brackets the honest answer is an error, not an interpolation.
    """
    start, end = values.parse_date_range(from_date, to_date, max_days=3660)
    meter = get_meter(store, meter_code)
    brackets = []
    for bound in (start, end):
        bracket_row = store.fetchone(
            "SELECT read_on, cumulative_milli_kwh, regenerated_milli_kwh FROM energy_readings "
            "WHERE meter_code = ? AND read_on <= ? ORDER BY read_on DESC LIMIT 1",
            (meter.code, bound.isoformat()),
        )
        if bracket_row is None:
            raise ConflictError(
                f"meter {meter.code} has no reading on or before {bound.isoformat()}",
                code="reading_missing",
            )
        brackets.append(bracket_row)
    gross = int(brackets[1]["cumulative_milli_kwh"]) - int(
        brackets[0]["cumulative_milli_kwh"]
    )
    regen = int(brackets[1]["regenerated_milli_kwh"]) - int(
        brackets[0]["regenerated_milli_kwh"]
    )
    rate = energy.get_rate(store, "electric")
    net = gross - regen
    return values.range_entry(
        start,
        end,
        meter=meter.code,
        from_reading=brackets[0]["read_on"],
        to_reading=brackets[1]["read_on"],
        gross_kwh=values.format_milli(gross),
        regenerated_kwh=values.format_milli(regen),
        net_milli_kwh=net,
        net_kwh=values.format_milli(net),
        cost_cents=(net * rate.price_cents_per_unit + 500) // 1000,
        carbon_grams=(net * rate.carbon_grams_per_unit + 500) // 1000,
    )

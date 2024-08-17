"""Train protection fitment, SPAD events and the signalling report.

Protection is a ladder -- none, AWS-style warning, TPWS-style
intervention, ETCS-style continuous supervision -- and every signal
states the level a train passing it must carry. A unit's fitment is
checked against the highest level on the sections and stations a
service traverses, expiry judged on the service date, when stock is
assigned and again when the service is published, so registering a
demanding signal after formation cannot slip a train through. A
SPAD (signal passed at danger) is recorded against the signal, the
service and optionally the incident it raised, never twice for the
same signal and service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from railora import crew, records, signalling, timetable, values
from railora.errors import ConflictError, ValidationError
from railora.store import Store, utc_now_iso

PROTECTION_SYSTEMS = ("none", "aws", "tpws", "etcs")
SYSTEM_LEVELS = {"none": 0, "aws": 1, "tpws": 2, "etcs": 3}
_POWERED_KINDS = ("locomotive", "dmu", "emu")


@dataclass(frozen=True)
class ProtectionFitment(records.Record):
    unit_code: str
    system: str
    level: int
    fitted_on: str
    expires_on: str | None
    fitted_by: str
    unit_kind: str | None = None
    unit_status: str | None = None


_FITMENT_SELECT = (
    "SELECT p.*, u.kind AS unit_kind, u.status AS unit_status "
    "FROM protection_fitments p JOIN stock_units u ON u.code = p.unit_code "
)
_fitment_from_row = records.row_factory(ProtectionFitment)


def _fitment_entry(fitment: ProtectionFitment, **extra: object) -> values.Report:
    """One fitment as a report entry, shared by check and expiry."""
    return {
        "unit": fitment.unit_code,
        "system": fitment.system,
        "level": fitment.level,
        "expires_on": fitment.expires_on,
        **extra,
    }


def _expiry_error(message: str) -> ValidationError:
    """A protection-expiry validation error, code stated once."""
    return ValidationError(message, code="protection_expiry")


def _unit_row(store: Store, unit_code: str) -> values.Report:
    code = values.require_code(unit_code, field="unit code")
    row = store.fetchone(
        "SELECT code, kind, status FROM stock_units WHERE code = ?", (code,)
    )
    if row is None:
        raise ConflictError(f"unit {code} does not exist", code="unit_not_found")
    return dict(row)


def fit_unit(
    store: Store,
    actor: str | None,
    unit_code: str,
    *,
    system: str,
    fitted_on: str,
    expires_on: str | None = None,
) -> ProtectionFitment:
    """Fit (or refit) a powered unit's train protection, with expiry."""
    fitted_system = values.require_choice(system, PROTECTION_SYSTEMS, field="system")
    fitted = values.parse_date(fitted_on, field="fitted_on")
    expires = values.parse_date(expires_on, field="expires_on") if expires_on else None
    if fitted_system == "none" and expires is not None:
        raise _expiry_error("an unfitted unit has no protection expiry to state")
    if fitted_system != "none" and expires is None:
        raise _expiry_error(
            f"{fitted_system} fitment needs a certification expiry date"
        )
    if expires is not None and expires <= fitted:
        raise _expiry_error("protection expiry must be after the fitting date")
    with store.mutation(actor) as who:
        unit = _unit_row(store, unit_code)
        if unit["kind"] not in _POWERED_KINDS:
            raise ConflictError(
                f"unit {unit['code']} is a {unit['kind']}; only powered units "
                "carry train protection",
                code="protection_unpowered",
            )
        store.execute(
            "INSERT INTO protection_fitments(unit_code, system, level, fitted_on, "
            "expires_on, fitted_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(unit_code) DO UPDATE SET system = excluded.system, "
            "level = excluded.level, fitted_on = excluded.fitted_on, "
            "expires_on = excluded.expires_on, fitted_by = excluded.fitted_by, "
            "updated_at = excluded.updated_at",
            (
                unit["code"],
                fitted_system,
                SYSTEM_LEVELS[fitted_system],
                fitted.isoformat(),
                expires.isoformat() if expires else None,
                who,
                utc_now_iso(),
            ),
        )
        detail = f"{fitted_system} level {SYSTEM_LEVELS[fitted_system]}"
        store.audit(
            who, "signal.protection_fit", "stock_unit", str(unit["code"]), detail
        )
    return get_fitment(store, str(unit["code"]))


def get_fitment(store: Store, unit_code: str) -> ProtectionFitment:
    """One unit's fitment; a unit never fitted reads as level none."""
    unit = _unit_row(store, unit_code)
    row = store.fetchone(_FITMENT_SELECT + "WHERE p.unit_code = ?", (unit["code"],))
    if row is not None:
        return _fitment_from_row(row)
    return ProtectionFitment(
        unit_code=str(unit["code"]),
        system="none",
        level=0,
        fitted_on="",
        expires_on=None,
        fitted_by="",
        unit_kind=str(unit["kind"]),
        unit_status=str(unit["status"]),
    )


def list_fitments(
    store: Store, *, system: str | None = None
) -> list[ProtectionFitment]:
    """Every powered unit with its fitment, unfitted ones included."""
    wanted = values.choice_or_none(system, PROTECTION_SYSTEMS, field="system")
    unit_rows = store.fetchall(
        "SELECT u.code AS unit_code, COALESCE(p.system, 'none') AS system, "
        "COALESCE(p.level, 0) AS level, COALESCE(p.fitted_on, '') AS fitted_on, "
        "p.expires_on AS expires_on, COALESCE(p.fitted_by, '') AS fitted_by, "
        "u.kind AS unit_kind, u.status AS unit_status FROM stock_units u "
        "LEFT JOIN protection_fitments p ON p.unit_code = u.code "
        "WHERE u.kind IN ('locomotive', 'dmu', 'emu') "
        "AND (? IS NULL OR COALESCE(p.system, 'none') = ?) ORDER BY u.code",
        (wanted, wanted),
    )
    return [_fitment_from_row(unit_row) for unit_row in unit_rows]


def _route_section_ids(store: Store, service: timetable.Service) -> list[int]:
    pairs = [
        (first.station_code, second.station_code)
        for first, second in zip(service.stops, service.stops[1:], strict=False)
    ]
    if not pairs:
        return []
    sections = {
        frozenset((row["from_code"], row["to_code"])): int(row["id"])
        for row in store.fetchall("SELECT id, from_code, to_code FROM sections")
    }
    return [sections[frozenset(pair)] for pair in pairs if frozenset(pair) in sections]


def required_level(store: Store, service: timetable.Service) -> values.Report:
    """The highest protection level signals on this service's route demand."""
    section_ids = _route_section_ids(store, service)
    stations = [stop.station_code for stop in service.stops]
    demanding_rows = store.fetchall(
        "SELECT code, kind, protection_level, section_id, station_code "
        "FROM signals WHERE status = 'active' AND protection_level > 0 "
        "ORDER BY protection_level DESC, code"
    )
    demanding = [
        {
            "code": row["code"],
            "kind": row["kind"],
            "protection_level": row["protection_level"],
            "station_code": row["station_code"],
        }
        for row in demanding_rows
        if row["section_id"] in section_ids or row["station_code"] in stations
    ]
    level = max((int(row["protection_level"]) for row in demanding), default=0)
    return {"required_level": level, "demanding_signals": demanding}


def check_unit(
    store: Store, service: timetable.Service, unit_code: str
) -> values.Report:
    """Whether one unit may work a service, protection-wise, and why not."""
    fitment = get_fitment(store, unit_code)
    requirement = required_level(store, service)
    needed = cast(int, requirement["required_level"])
    problems: list[str] = []
    if fitment.level < needed:
        problems.append(
            f"unit {fitment.unit_code} carries {fitment.system} (level "
            f"{fitment.level}) but the route requires level {needed}"
        )
    if (
        needed > 0
        and fitment.expires_on is not None
        and fitment.expires_on < service.service_date
    ):
        problems.append(
            f"unit {fitment.unit_code} {fitment.system} certification expired "
            f"{fitment.expires_on}, before {service.service_date}"
        )
    return _fitment_entry(
        fitment,
        required_level=needed,
        demanding_signals=requirement["demanding_signals"],
        ok=not problems,
        problems=problems,
    )


def formation_problems(store: Store, service: timetable.Service) -> list[str]:
    """Protection problems across a service's whole formation."""
    units = store.fetchall(
        "SELECT u.code AS code FROM formations f "
        "JOIN stock_units u ON u.id = f.unit_id WHERE f.service_id = ? "
        "AND u.kind IN ('locomotive', 'dmu', 'emu') ORDER BY u.code",
        (service.id,),
    )
    formation: list[str] = []
    for row in units:
        verdict = check_unit(store, service, str(row["code"]))
        formation.extend(cast(list[str], verdict["problems"]))
    return formation


def require_unit_protection(
    store: Store, service: timetable.Service, unit_code: str
) -> None:
    """Refuse an assignment the unit's protection cannot cover."""
    verdict = check_unit(store, service, unit_code)
    if not verdict["ok"]:
        problems = cast(list[str], verdict["problems"])
        raise ConflictError(problems[0], code="protection_insufficient")


@dataclass(frozen=True)
class SpadEvent(records.ReferencedRecord):
    id: int
    reference: str
    signal_code: str
    service_id: int
    incident_id: int | None
    driver_code: str | None
    occurred_on: str
    occurred_min: int
    overshoot_m: int
    description: str
    reported_by: str
    service: str | None = None
    section: str | None = None

    presentation_drop_extra = ("service_id", "occurred_min")

    presentation_clocks = (("occurred_at", "occurred_min"),)


_SPAD_SELECT = (
    "SELECT e.*, svc.code || ' ' || svc.service_date AS service, "
    "CASE WHEN sec.id IS NULL THEN NULL "
    "ELSE sec.from_code || '-' || sec.to_code END AS section "
    "FROM spad_events e JOIN services svc ON svc.id = e.service_id "
    "JOIN signals s ON s.code = e.signal_code "
    "LEFT JOIN sections sec ON sec.id = s.section_id "
)
_spad_from_row = records.row_factory(SpadEvent)

get_spad = records.reference_getter(
    _SPAD_SELECT + "WHERE e.reference = ?", _spad_from_row, "SPAD event"
)


def _signal_on_service(
    store: Store, signal: signalling.Signal, service: timetable.Service
) -> bool:
    if signal.station_code is not None:
        return signal.station_code in {stop.station_code for stop in service.stops}
    return signal.section_id in _route_section_ids(store, service)


def record_spad(
    store: Store,
    actor: str | None,
    signal_code: str,
    service_code: str,
    service_date: str,
    *,
    occurred_min: int,
    description: str,
    overshoot_m: int = 0,
    driver_code: str | None = None,
    incident_id: int | None = None,
) -> SpadEvent:
    """Record a signal passed at danger, tied to signal and service."""
    minute = values.int_range(occurred_min, "occurred_min", 0, 1439)
    overshoot = values.int_range(overshoot_m, "overshoot_m", 0, 10000)
    spad_text = values.require_text(description, field="description", max_length=500)
    with store.mutation(actor) as who:
        signal = signalling.live_signal(store, signal_code, "passed at danger")
        service = timetable.get_service(store, service_code, service_date)
        if not _signal_on_service(store, signal, service):
            raise ConflictError(
                f"signal {signal.code} is not on the route of {service.ref}",
                code="spad_signal_route",
            )
        driver: str | None = None
        if driver_code:
            member = crew.get_member(store, driver_code)
            if member.role != "driver":
                raise ConflictError(
                    f"{member.code} is a {member.role}, not the driver",
                    code="spad_driver_role",
                )
            driver = member.code
        if incident_id is not None:
            incident = store.fetchone(
                "SELECT service_id, category FROM incidents WHERE id = ?",
                (incident_id,),
            )
            if incident is None:
                raise ConflictError(
                    f"incident {incident_id} does not exist",
                    code="incident_not_found",
                )
            if incident["service_id"] != service.id or incident["category"] != "signal":
                raise ConflictError(
                    f"incident {incident_id} is not a signal incident on {service.ref}",
                    code="spad_incident_mismatch",
                )
            incident_spad = store.fetchone(
                "SELECT reference FROM spad_events WHERE incident_id = ?",
                (incident_id,),
            )
            if incident_spad is not None:
                raise ConflictError(
                    f"incident {incident_id} already carries SPAD {incident_spad['reference']}",
                    code="spad_incident_linked",
                )
        prior_spad = store.fetchone(
            "SELECT reference FROM spad_events WHERE signal_code = ? AND service_id = ?",
            (signal.code, service.id),
        )
        if prior_spad is not None:
            raise ConflictError(
                f"{service.ref} already has SPAD {prior_spad['reference']} at signal {signal.code}",
                code="spad_duplicate",
            )
        reference = records.new_reference(store, "spad_events", "SP")
        store.execute(
            "INSERT INTO spad_events(reference, signal_code, service_id, "
            "incident_id, driver_code, occurred_on, occurred_min, overshoot_m, "
            "description, reported_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                signal.code,
                service.id,
                incident_id,
                driver,
                service.service_date,
                minute,
                overshoot,
                spad_text,
                who,
                utc_now_iso(),
            ),
        )
        spad_detail = f"{reference} {service.ref} overshoot {overshoot}m"
        store.audit(who, "signal.spad", "signal", signal.code, spad_detail)
    return get_spad(store, reference)


def list_spads(
    store: Store,
    *,
    signal_code: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> list[SpadEvent]:
    """SPAD events, newest first, optionally filtered."""
    signal = signalling.signal_code_or_none(store, signal_code)
    filters = (
        signal,
        values.date_or_none(from_date, field="from"),
        values.date_or_none(to_date, field="to"),
    )
    return store.query(
        _SPAD_SELECT + "WHERE (? IS NULL OR e.signal_code = ?) "
        "AND (? IS NULL OR e.occurred_on >= ?) AND (? IS NULL OR e.occurred_on <= ?) "
        "ORDER BY e.occurred_on DESC, e.occurred_min DESC, e.id DESC",
        records.nullable_params(*filters),
        _spad_from_row,
    )


def expiry_plan(store: Store, *, on_date: str, horizon_days: int = 90) -> values.Report:
    """Protection certifications expired or expiring inside the horizon."""
    day, horizon = values.plan_window(on_date, horizon_days)
    expired: list[values.Report] = []
    expiring: list[values.Report] = []
    for fitment in list_fitments(store):
        if fitment.expires_on is None:
            continue
        expires_in = (
            values.parse_date(fitment.expires_on, field="expires_on") - day
        ).days
        entry = _fitment_entry(fitment, expires_in_days=expires_in)
        if expires_in < 0:
            expired.append(entry)
        elif expires_in <= horizon:
            expiring.append(entry)
    records.sort_entries_by_int(expired, "expires_in_days")
    records.sort_entries_by_int(expiring, "expires_in_days")
    return values.plan_fields(
        day, horizon, expired=expired, expiring=expiring, partial=bool(expired)
    )

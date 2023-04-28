"""Validator, gate and handheld faults found during revenue work.

A broken device is logged against its station -- optionally against
the shift that found it, on that shift's date and at its station --
so the checks a device could not make are visible beside the ones
inspectors made by hand. One open fault per device: a second report
is the same fault, not a new one, until repair closes it.

Device faults are part of revenue protection rather than a separate
maintenance log because a dead validator changes what inspection
can prove: passengers who could not tap in look exactly like
passengers who chose not to, and the fault record is what lets a
later appeal, audit or coverage review tell those cases apart.
Linking a fault to the shift that found it, on that shift's date
and at its station, keeps the evidence attached to the people who
saw the device fail.

Repair closes the fault but never deletes it, and a device can be
reported again once repaired, so a validator that fails every
Monday builds a visible history of separate open-and-repair cycles
instead of one endless fault. The daily board ages open faults so
a reader left broken at a busy station is escalated by age, not
rediscovered by the next inspector who tries to use it.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import inspections, network, records, values
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso

FAULT_KINDS = ("validator", "gate", "handheld")
FAULT_STATUSES = ("open", "repaired")


@dataclass(frozen=True)
class ValidatorFault(records.Record):
    id: int
    reference: str
    station_code: str
    device_code: str
    kind: str
    fault: str
    status: str
    reported_on: str
    reported_by: str
    shift_reference: str | None
    repaired_on: str | None
    repaired_by: str | None
    repair_note: str


_fault_from_row = records.row_factory(ValidatorFault)
_FAULT_SELECT = (
    "SELECT f.*, h.reference AS shift_reference FROM validator_faults f "
    "LEFT JOIN inspection_shifts h ON h.id = f.shift_id "
)


get_fault = records.reference_getter(
    _FAULT_SELECT + "WHERE f.reference = ?", _fault_from_row, "fault"
)


def report_fault(
    store: Store,
    actor: str | None,
    station_code: str,
    device_code: str,
    *,
    kind: str,
    fault: str,
    reported_on: str,
    shift_reference: str | None = None,
) -> ValidatorFault:
    """Log a validator/gate/handheld fault; one open fault per device."""
    device = values.require_code(device_code, field="device code")
    device_kind = values.require_choice(kind, FAULT_KINDS, field="kind")
    description = values.require_text(fault, field="fault", max_length=500)
    day = values.parse_date(reported_on, field="reported date")
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        shift_id: int | None = None
        if shift_reference:
            shift = inspections.get_shift(store, shift_reference)
            shift_id = shift.id
            if shift.station_code and shift.station_code != station:
                raise ConflictError(
                    f"shift {shift.reference} works {shift.station_code}, not {station}",
                    code="inspection_fault_station",
                )
            if day.isoformat() != shift.shift_date:
                raise ConflictError(
                    "a fault found on a shift is reported on its date",
                    code="inspection_fault_date",
                )
        open_already = store.scalar_int(
            "SELECT COUNT(*) AS n FROM validator_faults WHERE station_code = ? "
            "AND device_code = ? AND status = 'open'",
            (station, device),
            "n",
        )
        if open_already:
            raise ConflictError(
                f"{device} at {station} already has an open fault",
                code="inspection_fault_open",
            )
        reference = records.new_reference(store, "validator_faults", "FLT")
        store.execute(
            "INSERT INTO validator_faults(reference, station_code, device_code, kind, fault, "
            "reported_on, reported_by, shift_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                device,
                device_kind,
                description,
                day.isoformat(),
                who,
                shift_id,
                utc_now_iso(),
            ),
        )
        inspections.audit_inspection(
            store, who, "fault_report", "validator_fault", reference, f"{station} {device}"
        )
    return get_fault(store, reference)


def repair_fault(
    store: Store, actor: str | None, reference: str, *, on_date: str, note: str = ""
) -> ValidatorFault:
    day = values.parse_date(on_date, field="repair date")
    remark = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        fault = get_fault(store, reference)
        if fault.status != "open":
            raise StateError(
                f"fault {fault.reference} is already {fault.status}",
                code="inspection_fault_not_open",
            )
        if day.isoformat() < fault.reported_on:
            raise ConflictError(
                "a fault cannot be repaired before it was reported",
                code="inspection_fault_date_order",
            )
        store.execute(
            "UPDATE validator_faults SET status = 'repaired', repaired_on = ?, "
            "repaired_by = ?, repair_note = ? WHERE id = ?",
            (day.isoformat(), who, remark, fault.id),
        )
        inspections.audit_inspection(
            store, who, "fault_repair", "validator_fault", fault.reference, remark
        )
    return get_fault(store, reference)


def list_faults(
    store: Store, *, status: str | None = None, station_code: str | None = None
) -> list[ValidatorFault]:
    wanted = values.choice_or_none(status, FAULT_STATUSES, field="status")
    station = network.station_code_or_none(store, station_code)
    return store.query(
        _FAULT_SELECT + "WHERE (? IS NULL OR f.status = ?) AND (? IS NULL OR f.station_code = ?) "
        "ORDER BY f.status, f.reported_on, f.reference",
        records.nullable_params(wanted, station),
        _fault_from_row,
    )

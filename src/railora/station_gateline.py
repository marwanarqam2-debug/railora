"""Gateline throughput and gate failures.

Throughput is counted per gate over a stated window -- entries,
exits and rejections -- with passengers-per-minute and rejection
rate derived, so a gate that rejects one valid ticket in five is a
number, not an anecdote. A failure records how many passengers it
affected and whether staff opened a manual gate, and links the
revenue-protection fault record and inspection shift where they
exist; a stuck-closed gate at peak with no manual gate opened is a
crowd-safety event and the report says so.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values
from railora.errors import ConflictError
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, parse_date, require_choice, require_int_range

FAILURE_KINDS = (
    "stuck_closed",
    "stuck_open",
    "rejecting_valid",
    "power_loss",
    "reader_fault",
    "alarm",
)
FAILURE_STATUSES = ("open", "repaired")


@dataclass(frozen=True)
class GatelineCount(records.Record):
    id: int
    reference: str
    station_code: str
    gate_code: str
    counted_on: str
    starts_min: int
    ends_min: int
    entries: int
    exits: int
    rejected: int
    recorded_by: str

    presentation_drop = ("id", "starts_min", "ends_min", "counted_on")

    @property
    def passengers(self) -> int:
        return self.entries + self.exits

    @property
    def per_minute(self) -> float:
        return round(self.passengers / (self.ends_min - self.starts_min), 2)

    @property
    def rejection_percent(self) -> float | None:
        return values.ratio_percent(self.rejected, self.passengers + self.rejected)

    def presentation_extra(self) -> values.Report:
        return {
            **records.clock_presentation(self.starts_min, self.ends_min, self.counted_on),
            "passengers": self.passengers,
            "per_minute": self.per_minute,
            "rejection_percent": self.rejection_percent,
        }


@dataclass(frozen=True)
class GatelineFailure(records.Record):
    id: int
    reference: str
    station_code: str
    gate_code: str
    kind: str
    status: str
    failed_on: str
    failed_min: int
    passengers_affected: int
    manual_gate_opened: bool
    validator_fault_reference: str | None
    inspection_shift_id: int | None
    repaired_min: int | None
    repair_note: str
    reported_by: str

    presentation_drop = ("id", "failed_min", "repaired_min")

    @property
    def downtime_min(self) -> int | None:
        if self.repaired_min is None:
            return None
        return self.repaired_min - self.failed_min

    @property
    def crowd_risk(self) -> bool:
        """Stuck shut, people affected, and nobody opened a manual gate."""
        return (
            self.kind in ("stuck_closed", "power_loss")
            and self.passengers_affected > 0
            and not self.manual_gate_opened
        )

    def presentation_extra(self) -> values.Report:
        return {
            "failed_at": values.format_clock(self.failed_min),
            "repaired_at": values.format_clock(self.repaired_min) if self.repaired_min else None,
            "downtime_min": self.downtime_min,
            "crowd_risk": self.crowd_risk,
        }


_COUNT_SELECT = "SELECT * FROM gateline_counts "
_FAILURE_SELECT = "SELECT * FROM gateline_failures "
_count_from_row = records.row_factory(GatelineCount)
_failure_from_row = records.row_factory(GatelineFailure)
get_gateline_count = records.reference_getter(
    _COUNT_SELECT + "WHERE reference = ?", _count_from_row, "gateline count"
)
get_failure = records.reference_getter(
    _FAILURE_SELECT + "WHERE reference = ?", _failure_from_row, "gateline failure"
)


def record_gateline_count(
    store: Store,
    actor: str | None,
    station_code: str,
    gate_code: str,
    *,
    counted_on: str,
    starts_min: int,
    ends_min: int,
    entries: int,
    exits: int,
    rejected: int = 0,
) -> GatelineCount:
    """Count one gate's entries, exits and rejections over a window."""
    gate = values.require_code(gate_code, field="gate code")
    day = parse_date(counted_on, field="counted_on").isoformat()
    starts, ends = values.validated_window(starts_min, ends_min, field="gateline count")
    counted = [
        require_int_range(amount, field=name, minimum=0, maximum=1000000)
        for name, amount in (("entries", entries), ("exits", exits), ("rejected", rejected))
    ]
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        clash = store.fetchone(
            "SELECT reference FROM gateline_counts WHERE station_code = ? "
            "AND gate_code = ? AND counted_on = ? "
            "AND starts_min < ? AND ? < ends_min LIMIT 1",
            (station, gate, day, ends, starts),
        )
        if clash is not None:
            raise ConflictError(
                f"gate {gate} already has count {clash['reference']} covering then; "
                "overlapping windows would double-count passengers",
                code="gateline_count_overlap",
            )
        reference = records.new_reference(store, "gateline_counts", "GC")
        store.execute(
            "INSERT INTO gateline_counts(reference, station_code, gate_code, "
            "counted_on, starts_min, ends_min, entries, exits, rejected, "
            "recorded_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reference, station, gate, day, starts, ends, *counted, who, utc_now_iso()),
        )
        store.audit(
            who,
            "gateline.count",
            "gateline_count",
            reference,
            f"{gate} {counted[0] + counted[1]} passengers, {counted[2]} rejected",
        )
    return get_gateline_count(store, reference)


def list_gateline_counts(
    store: Store,
    *,
    station_code: str | None = None,
    counted_on: str | None = None,
    gate_code: str | None = None,
) -> list[GatelineCount]:
    station = network.station_code_or_none(store, station_code)
    day = values.date_or_none(counted_on, field="counted_on")
    gate = values.code_or_none(gate_code, field="gate code")
    return records.filtered_list(
        store,
        _COUNT_SELECT,
        ("station_code", "counted_on", "gate_code"),
        (station, day, gate),
        "counted_on, starts_min, station_code, gate_code",
        _count_from_row,
    )


def report_failure(
    store: Store,
    actor: str | None,
    station_code: str,
    gate_code: str,
    *,
    kind: str,
    failed_on: str,
    failed_min: int,
    passengers_affected: int = 0,
    manual_gate_opened: bool = False,
    validator_fault_reference: str | None = None,
    inspection_shift_reference: str | None = None,
) -> GatelineFailure:
    """Report a gate failure, linking revenue-protection records."""
    gate = values.require_code(gate_code, field="gate code")
    chosen_kind = require_choice(kind, FAILURE_KINDS, field="kind")
    day = parse_date(failed_on, field="failed_on").isoformat()
    minute = require_int_range(failed_min, field="failed_at", minimum=0, maximum=1439)
    affected = require_int_range(
        passengers_affected, field="passengers_affected", minimum=0, maximum=1000000
    )
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        fault_ref: str | None = None
        if validator_fault_reference:
            fault_ref = values.normalise_reference(validator_fault_reference)
            fault = store.fetchone(
                "SELECT station_code FROM validator_faults WHERE reference = ?", (fault_ref,)
            )
            if fault is None:
                raise ConflictError(
                    f"validator fault {fault_ref} does not exist", code="gateline_fault_link"
                )
            if fault["station_code"] != station:
                raise ConflictError(
                    f"validator fault {fault_ref} is at {fault['station_code']}, not {station}",
                    code="gateline_fault_station",
                )
        shift_id: int | None = None
        if inspection_shift_reference:
            shift_ref = values.normalise_reference(inspection_shift_reference)
            shift = store.fetchone(
                "SELECT id FROM inspection_shifts WHERE reference = ?", (shift_ref,)
            )
            if shift is None:
                raise ConflictError(
                    f"inspection shift {shift_ref} does not exist", code="gateline_shift_link"
                )
            shift_id = int(shift["id"])
        reference = records.new_reference(store, "gateline_failures", "GF")
        store.execute(
            "INSERT INTO gateline_failures(reference, station_code, gate_code, "
            "kind, failed_on, failed_min, passengers_affected, "
            "manual_gate_opened, validator_fault_reference, "
            "inspection_shift_id, reported_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                gate,
                chosen_kind,
                day,
                minute,
                affected,
                int(manual_gate_opened),
                fault_ref,
                shift_id,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "gateline.failure", "gateline_failure", reference, chosen_kind)
    return get_failure(store, reference)


def repair_failure(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    repaired_min: int,
    note: str = "",
) -> GatelineFailure:
    minute = require_int_range(repaired_min, field="repaired_at", minimum=0, maximum=2879)
    repair_note = values.note_text(note)
    with store.mutation(actor) as who:
        failure = get_failure(store, reference)
        if failure.status != "open":
            raise ConflictError(
                f"gate failure {failure.reference} is already repaired",
                code="gateline_failure_state",
            )
        if minute < failure.failed_min:
            raise ConflictError(
                "a gate cannot be repaired before it failed", code="gateline_repair_time"
            )
        store.execute(
            "UPDATE gateline_failures SET status = 'repaired', repaired_min = ?, "
            "repair_note = ? WHERE id = ?",
            (minute, repair_note, failure.id),
        )
        store.audit(
            who,
            "gateline.repaired",
            "gateline_failure",
            failure.reference,
            f"{minute - failure.failed_min}min down",
        )
    return get_failure(store, reference)


def list_failures(
    store: Store,
    *,
    station_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[GatelineFailure]:
    station = network.station_code_or_none(store, station_code)
    return records.filtered_list(
        store,
        _FAILURE_SELECT,
        ("station_code", "status", "kind"),
        (
            station,
            choice_or_none(status, FAILURE_STATUSES, field="status"),
            choice_or_none(kind, FAILURE_KINDS, field="kind"),
        ),
        "failed_on DESC, failed_min DESC, station_code, gate_code",
        _failure_from_row,
    )


def gateline_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Throughput, rejection and failures by station."""
    first, last = values.year_range_text(from_date, to_date)
    counts = [item for item in list_gateline_counts(store) if first <= item.counted_on <= last]
    failures = [item for item in list_failures(store) if first <= item.failed_on <= last]
    stations = sorted(
        {item.station_code for item in counts} | {item.station_code for item in failures}
    )
    rows: list[values.Report] = []
    for station in stations:
        gate_counts = [item for item in counts if item.station_code == station]
        gate_failures = [item for item in failures if item.station_code == station]
        passengers = sum(item.passengers for item in gate_counts)
        rejected = sum(item.rejected for item in gate_counts)
        windows = sum(item.ends_min - item.starts_min for item in gate_counts)
        rows.append(
            {
                "station": station,
                "passengers": passengers,
                "per_minute": round(passengers / windows, 2) if windows else None,
                "rejection_percent": values.ratio_percent(rejected, passengers + rejected),
                "failures": len(gate_failures),
                "failures_open": sum(1 for item in gate_failures if item.status == "open"),
                "crowd_risk_failures": sum(1 for item in gate_failures if item.crowd_risk),
                "passengers_affected": sum(item.passengers_affected for item in gate_failures),
            }
        )
    return {**values.range_fields(first, last), "stations": rows}

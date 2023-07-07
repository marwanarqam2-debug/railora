"""Signal failures: modes, severity floors and restoration.

Split from :mod:`railora.signalling` at the failure seam: the register
owns what a signal is, this module owns what happens when it stops
telling the truth. A wrong-side failure is always critical and a dark
signal at least major; an open failure blocks retiring its signal and
route setting over it, and is what degraded working answers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import cast

from railora import records, signalling, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

FAILURE_MODES = ("dark", "aspect_failure", "intermittent", "track_circuit", "power", "wrong_side")
FAILURE_SEVERITIES = ("minor", "major", "critical")
_SEVERITY_FLOOR = {"wrong_side": "critical", "dark": "major"}
_SEVERITY_RANK = {name: rank for rank, name in enumerate(FAILURE_SEVERITIES)}


@dataclass(frozen=True)
class SignalFailure(records.Record):
    id: int
    reference: str
    signal_code: str
    mode: str
    severity: str
    description: str
    reported_on: str
    reported_min: int
    status: str
    restored_on: str | None
    restored_min: int | None
    restore_note: str
    reported_by: str
    restored_by: str | None
    section: str | None = None
    station_code: str | None = None

    presentation_drop = ("id", "reported_min", "restored_min")

    def presentation_extra(self) -> dict[str, object]:
        extra: dict[str, object] = {
            "reported_at": values.format_clock(self.reported_min),
            "restored_at": (
                values.format_clock(self.restored_min) if self.restored_min is not None else None
            ),
            "duration_min": None,
        }
        if self.restored_on is not None and self.restored_min is not None:
            days = (
                date.fromisoformat(self.restored_on) - date.fromisoformat(self.reported_on)
            ).days
            extra["duration_min"] = days * 1440 + self.restored_min - self.reported_min
        return extra


_FAILURE_SELECT = (
    "SELECT f.*, CASE WHEN sec.id IS NULL THEN NULL "
    "ELSE sec.from_code || '-' || sec.to_code END AS section, "
    "s.station_code AS station_code FROM signal_failures f "
    "JOIN signals s ON s.code = f.signal_code "
    "LEFT JOIN sections sec ON sec.id = s.section_id "
)
_failure_from_row = records.row_factory(SignalFailure)

get_failure = records.reference_getter(
    _FAILURE_SELECT + "WHERE f.reference = ?", _failure_from_row, "signal failure"
)


def report_failure(
    store: Store,
    actor: str | None,
    code: str,
    *,
    mode: str,
    severity: str,
    description: str,
    reported_on: str,
    reported_min: int,
) -> SignalFailure:
    """Record a signal failure, severity floored by mode."""
    failure_mode = values.require_choice(mode, FAILURE_MODES, field="failure mode")
    level = values.require_choice(severity, FAILURE_SEVERITIES, field="severity")
    floor = _SEVERITY_FLOOR.get(failure_mode)
    if floor and _SEVERITY_RANK[level] < _SEVERITY_RANK[floor]:
        raise ValidationError(
            f"a {failure_mode} failure is at least {floor}, not {level}",
            code="failure_severity_floor",
        )
    text = values.require_text(description, field="description", max_length=500)
    day = values.parse_date(reported_on, field="reported_on")
    minute = values.int_range(reported_min, "reported_min", 0, 1439)
    with store.mutation(actor) as who:
        signal = signalling.live_signal(store, code, "reported failed")
        if day.isoformat() < signal.installed_on:
            raise ValidationError(
                f"signal {signal.code} was installed on {signal.installed_on}",
                code="failure_before_install",
            )
        open_same_mode = store.fetchone(
            "SELECT reference FROM signal_failures WHERE signal_code = ? "
            "AND mode = ? AND status = 'open'",
            (signal.code, failure_mode),
        )
        if open_same_mode is not None:
            raise ConflictError(
                f"signal {signal.code} already has an open {failure_mode} "
                f"failure {open_same_mode['reference']}",
                code="failure_already_open",
            )
        reference = records.new_reference(store, "signal_failures", "SF")
        store.execute(
            "INSERT INTO signal_failures(reference, signal_code, mode, severity, "
            "description, reported_on, reported_min, status, reported_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                reference,
                signal.code,
                failure_mode,
                level,
                text,
                day.isoformat(),
                minute,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who, "signal.failure", "signal", signal.code, f"{reference} {failure_mode} {level}"
        )
    return get_failure(store, reference)


def restore_failure(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    restored_on: str,
    restored_min: int,
    note: str = "",
) -> SignalFailure:
    """Restore a failed signal; the outage duration is derived, not stored."""
    day = values.parse_date(restored_on, field="restored_on")
    minute = values.int_range(restored_min, "restored_min", 0, 1439)
    remark = values.note_text(note)
    with store.mutation(actor) as who:
        failure = get_failure(store, reference)
        if failure.status != "open":
            raise StateError(
                f"failure {failure.reference} is already restored",
                code="failure_restored",
            )
        if (day.isoformat(), minute) <= (failure.reported_on, failure.reported_min):
            raise ValidationError(
                "restoration must be after the failure was reported",
                code="restore_not_later",
            )
        store.execute(
            "UPDATE signal_failures SET status = 'restored', restored_on = ?, "
            "restored_min = ?, restore_note = ?, restored_by = ? WHERE reference = ?",
            (day.isoformat(), minute, remark, who, failure.reference),
        )
        store.audit(who, "signal.restore", "signal", failure.signal_code, failure.reference)
    return get_failure(store, failure.reference)


def list_failures(
    store: Store,
    *,
    signal_code: str | None = None,
    status: str | None = None,
    mode: str | None = None,
) -> list[SignalFailure]:
    """Signal failures, open and most severe first."""
    signal = signalling.signal_code_or_none(store, signal_code)
    filters = (
        signal,
        values.choice_or_none(status, ("open", "restored"), field="status"),
        values.choice_or_none(mode, FAILURE_MODES, field="failure mode"),
    )
    return records.filtered_list(
        store,
        _FAILURE_SELECT,
        ("f.signal_code", "f.status", "f.mode"),
        filters,
        "CASE f.status WHEN 'open' THEN 0 ELSE 1 END, "
        "CASE f.severity WHEN 'critical' THEN 0 WHEN 'major' THEN 1 ELSE 2 END, "
        "f.reported_on DESC, f.id DESC",
        _failure_from_row,
    )


def signal_detail(store: Store, code: str, *, on_date: str | None = None) -> dict[str, object]:
    """One signal with its failures and the routes set over it."""
    signal = signalling.get_signal(store, code)
    day = values.date_or_today(on_date, field="on")
    routes = records.dict_rows(
        store,
        "SELECT reference, from_signal, to_signal, route_date, start_min, "
        "end_min, status FROM interlocking_routes "
        "WHERE from_signal = ? OR to_signal = ? ORDER BY route_date DESC, id DESC "
        "LIMIT 20",
        (signal.code, signal.code),
    )
    return {
        **signal.dated_dict(day),
        "failures": [
            failure.to_dict() for failure in list_failures(store, signal_code=signal.code)
        ],
        "routes": routes,
    }


def failure_history(store: Store, code: str) -> dict[str, object]:
    """One signal's failure record: counts, modes and outage durations."""
    subject = signalling.get_signal(store, code)
    history = list_failures(store, signal_code=subject.code)
    durations = [
        cast(int, failure.to_dict()["duration_min"])
        for failure in history
        if failure.status == "restored"
    ]
    by_mode: dict[str, int] = {}
    for failure in history:
        by_mode[failure.mode] = by_mode.get(failure.mode, 0) + 1
    return {
        "signal": subject.code,
        "failures": len(history),
        "open": sum(1 for failure in history if failure.status == "open"),
        "by_mode": by_mode,
        "restored_outage_minutes": sum(durations),
        "mean_outage_minutes": (round(sum(durations) / len(durations), 1) if durations else None),
        "worst_outage_minutes": max(durations) if durations else None,
        "repeat_modes": sorted(mode for mode, count in by_mode.items() if count > 1),
    }

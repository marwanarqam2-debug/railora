"""Regulatory packs, trend and forecast over performance measures.

A regulatory pack freezes one period's measures at preparation:
services, cancellations, right-time and PPM in exact tenths,
attributed minutes and compensation paid, checksummed over the
frozen values. The live measures stay one query away, so a pack
can be compared against what the facts say now -- a running
record corrected after submission shows up as a difference to
explain, never as a silently different submission. The lifecycle
is draft, ready, submitted, then accepted or returned; a returned
pack is re-prepared as a new pack, keeping the first attempt in
the register.

Trend reads the daily measure series with a trailing mean, and
forecast projects it by least squares over the days that actually
measured something. Both state their basis -- days measured, days
missing -- because a forecast over three measured days in a month
is a different claim from one over thirty, and the report refuses
to let them look alike.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from typing import ClassVar

from railora import delay_attribution, punctuality, records, values
from railora.errors import ConflictError, Transitions
from railora.records import choice_filters
from railora.store import Store, utc_now_iso

PACK_STATUSES = ("draft", "ready", "submitted", "accepted", "returned")
_PACK_TRANSITIONS: Transitions = {
    "draft": ("ready",),
    "ready": ("submitted", "draft"),
    "submitted": ("accepted", "returned"),
    "accepted": (),
    "returned": (),
}
TREND_MEASURES = ("right_time", "ppm", "cancellations", "mean_delay")


@dataclass(frozen=True)
class RegulatoryPack(records.ReferencedRecord, punctuality.ScopedRecord):
    id: int
    reference: str
    title: str
    scope_kind: str
    scope_code: str | None
    period_from: str
    period_to: str
    status: str
    services: int
    cancelled: int
    measured_arrivals: int
    right_time_tenths: int | None
    ppm_tenths: int | None
    mean_delay_tenths: int | None
    total_delay_min: int
    attributed_minutes: int
    compensation_cents: int
    checksum: str
    prepared_by: str
    prepared_at: str
    submitted_by: str | None
    submitted_at: str | None
    decided_by: str | None
    decided_at: str | None
    decision_note: str

    presentation_money: ClassVar[tuple[tuple[str, str], ...]] = (
        ("compensation", "compensation_cents"),
    )
    presentation_drop_extra = ("compensation_cents",)

    def presentation_extra(self) -> values.Report:
        extra = super().presentation_extra()
        extra.update(
            scope=self.scope.label,
            right_time_percent=punctuality.tenths_percent(self.right_time_tenths),
            ppm_percent=punctuality.tenths_percent(self.ppm_tenths),
            mean_delay_min=(
                None if self.mean_delay_tenths is None else self.mean_delay_tenths / 10
            ),
        )
        return extra


_SELECT = "SELECT * FROM regulatory_packs "
_from_row = records.row_factory(RegulatoryPack)
get_pack = records.reference_getter(
    _SELECT + "WHERE reference = ?", _from_row, "regulatory pack"
)
list_packs = records.list_factory(
    _SELECT,
    _from_row,
    "period_from, reference",
    (*choice_filters(("status", "status", PACK_STATUSES)),),
)


def _checksum(fields: tuple[object, ...]) -> str:
    """Checksum over the frozen values, stated field by field."""
    material = "|".join("" if field is None else str(field) for field in fields)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def prepare_pack(
    store: Store,
    actor: str | None,
    *,
    title: str,
    scope: punctuality.Scope,
    period_from: str,
    period_to: str,
) -> RegulatoryPack:
    """Freeze one period's measures into a draft regulatory pack."""
    checked_title = values.require_text(title, field="title", max_length=160)
    chosen = punctuality.checked_scope(store, scope.kind, scope.code)
    first, last = values.year_range_text(period_from, period_to)
    summary = punctuality.measure(store, first, last, chosen)
    tenths = punctuality.headline_tenths(summary)
    final = punctuality.final_table(summary)
    coverage = delay_attribution.attribution_coverage(store, first, last)
    compensation_cents = store.scalar_int(
        "SELECT COALESCE(SUM(c.amount_cents), 0) AS n FROM compensation_claims c "
        "JOIN incidents i ON i.id = c.incident_id "
        "JOIN services s ON s.id = i.service_id "
        "WHERE c.status = 'paid' AND s.service_date BETWEEN ? AND ?",
        (first, last),
        "n",
    )
    services = punctuality.count_of(summary["services"])
    cancelled = punctuality.count_of(summary["cancelled"])
    measured = punctuality.count_of(summary["measured_final_arrivals"])
    total_delay = punctuality.count_of(final.get("total_delay_min"))
    attributed = punctuality.count_of(coverage["attributed_minutes"])
    frozen = (
        chosen.kind,
        chosen.code,
        first,
        last,
        services,
        cancelled,
        measured,
        tenths["right_time_tenths"],
        tenths["ppm_tenths"],
        tenths["mean_delay_tenths"],
        total_delay,
        attributed,
        compensation_cents,
    )
    with store.mutation(actor) as who:
        reference = records.new_reference(store, "regulatory_packs", "PACK")
        store.insert_audited(
            who,
            "INSERT INTO regulatory_packs(reference, title, scope_kind, "
            "scope_code, period_from, period_to, services, cancelled, "
            "measured_arrivals, right_time_tenths, ppm_tenths, "
            "mean_delay_tenths, total_delay_min, attributed_minutes, "
            "compensation_cents, checksum, prepared_by, prepared_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reference, checked_title, *frozen, _checksum(frozen)),
            (
                "pack.prepare",
                "regulatory_pack",
                reference,
                f"{chosen.label} {first}..{last}",
            ),
        )
    return get_pack(store, reference)


def transition_pack(
    store: Store,
    actor: str | None,
    pack_reference: str,
    target: str,
    *,
    note: str = "",
) -> RegulatoryPack:
    """Move one pack through ready, submitted, accepted or returned.

    A pack with no measured arrivals cannot be submitted: sending
    the regulator an empty period as if it were a measured one is
    exactly the claim the frozen coverage exists to prevent.
    """
    wanted = values.require_choice(target, PACK_STATUSES, field="status")
    decision_note = values.optional_text(note, field="note", max_length=500)

    def guard(_who: str, current: RegulatoryPack, move: str) -> None:
        if move == "submitted" and current.measured_arrivals == 0:
            raise ConflictError(
                f"pack {current.reference} froze no measured arrivals; "
                "there is nothing honest to submit",
                code="pack_unmeasured",
            )

    def extra(who: str, _current: RegulatoryPack, move: str) -> dict[str, object]:
        if move == "submitted":
            return {"submitted_by": who, "submitted_at": utc_now_iso()}
        if move in ("accepted", "returned"):
            return {
                "decided_by": who,
                "decided_at": utc_now_iso(),
                "decision_note": decision_note,
            }
        return {}

    pack_spec = records.TransitionSpec(
        statuses=PACK_STATUSES,
        transitions=_PACK_TRANSITIONS,
        table="regulatory_packs",
        label="regulatory pack",
        action_prefix="pack.{wanted}",
        entity="regulatory_pack",
    )
    return pack_spec.move(
        store,
        actor,
        wanted,
        lambda: get_pack(store, pack_reference),
        lambda row, _move: row.title,
        guard,
        extra,
    )


def pack_drift(store: Store, reference: str) -> values.Report:
    """Frozen pack against the live measures for the same period.

    Drift is not an error -- corrections happen -- but it must be
    visible and quantified before anyone re-submits or defends
    the original numbers.
    """
    pack = get_pack(store, reference)
    summary = punctuality.measure(store, pack.period_from, pack.period_to, pack.scope)
    tenths = punctuality.headline_tenths(summary)
    live_services = punctuality.count_of(summary["services"])
    live_cancelled = punctuality.count_of(summary["cancelled"])
    differences: list[values.Report] = []
    for name, frozen, live in (
        ("services", pack.services, live_services),
        ("cancelled", pack.cancelled, live_cancelled),
        ("right_time_tenths", pack.right_time_tenths, tenths["right_time_tenths"]),
        ("ppm_tenths", pack.ppm_tenths, tenths["ppm_tenths"]),
        ("mean_delay_tenths", pack.mean_delay_tenths, tenths["mean_delay_tenths"]),
    ):
        if frozen != live:
            differences.append({"field": name, "frozen": frozen, "live": live})
    return {
        "pack": pack.to_dict(),
        "drifted": bool(differences),
        "differences": differences,
    }


def _daily_series(
    store: Store, first: str, last: str, scope: punctuality.Scope, measure: str
) -> list[tuple[str, int | None]]:
    """One measure in tenths per day, None where unmeasured."""
    start = values.parse_date(first)
    end = values.parse_date(last)
    series: list[tuple[str, int | None]] = []
    day = start
    while day <= end:
        summary = punctuality.measure(store, day.isoformat(), day.isoformat(), scope)
        series.append((day.isoformat(), punctuality.measure_tenths(summary, measure)))
        day += timedelta(days=1)
    return series


def trend(
    store: Store,
    from_date: str,
    to_date: str,
    scope: punctuality.Scope | None = None,
    *,
    measure: str = "ppm",
    window_days: int = 7,
) -> values.Report:
    """Daily measure with a trailing mean over measured days."""
    first, last = values.parse_date_range(from_date, to_date, max_days=366)
    chosen_measure = values.require_choice(measure, TREND_MEASURES, field="measure")
    window = values.int_range(window_days, "window_days", 1, 90)
    series = _daily_series(
        store,
        first.isoformat(),
        last.isoformat(),
        scope or punctuality.Scope(),
        chosen_measure,
    )
    days: list[values.Report] = []
    for index, (day, tenths) in enumerate(series):
        trailing = [
            value
            for _day, value in series[max(0, index - window + 1) : index + 1]
            if value is not None
        ]
        days.append(
            {
                "date": day,
                "value": None if tenths is None else tenths / 10,
                "trailing_mean": (
                    None
                    if not trailing
                    else round(sum(trailing) / len(trailing) / 10, 1)
                ),
                "trailing_measured_days": len(trailing),
            }
        )
    measured = [tenths for _day, tenths in series if tenths is not None]
    return {
        **punctuality.range_scope_fields(first, last, scope or punctuality.Scope()),
        "measure": chosen_measure,
        "window_days": window,
        "days": days,
        "measured_days": len(measured),
        "unmeasured_days": len(series) - len(measured),
        "best": None if not measured else max(measured) / 10,
        "worst": None if not measured else min(measured) / 10,
    }


def forecast(
    store: Store,
    from_date: str,
    to_date: str,
    horizon_days: int = 7,
    *,
    scope: punctuality.Scope | None = None,
    measure: str = "ppm",
) -> values.Report:
    """Least-squares projection of a daily measure, basis stated.

    Only measured days enter the fit, at their true day offsets,
    so a gap does not compress time. Fewer than three measured
    days is not a trend and the forecast refuses to invent one.
    Percent measures are clamped to 0..100 in the projection and
    the clamp is stated, because a line through good weeks does
    not entitle anyone to 104% punctuality.
    """
    first, last = values.parse_date_range(from_date, to_date, max_days=366)
    chosen_measure = values.require_choice(measure, TREND_MEASURES, field="measure")
    horizon = values.int_range(horizon_days, "horizon_days", 1, 90)
    series = _daily_series(
        store,
        first.isoformat(),
        last.isoformat(),
        scope or punctuality.Scope(),
        chosen_measure,
    )
    points = [
        (index, tenths / 10)
        for index, (_day, tenths) in enumerate(series)
        if tenths is not None
    ]
    if len(points) < 3:
        raise ConflictError(
            f"only {len(points)} measured days in the range; "
            "three is the least a trend can stand on",
            code="forecast_too_few_days",
        )
    count = len(points)
    mean_x = sum(x for x, _y in points) / count
    mean_y = sum(y for _x, y in points) / count
    denominator = sum((x - mean_x) ** 2 for x, _y in points)
    slope = (
        sum((x - mean_x) * (y - mean_y) for x, y in points) / denominator
        if denominator
        else 0.0
    )
    intercept = mean_y - slope * mean_x
    percent_measure = chosen_measure != "mean_delay"
    projected: list[values.Report] = []
    clamped = False
    for offset in range(1, horizon + 1):
        x = len(series) - 1 + offset
        raw = intercept + slope * x
        value = raw
        if percent_measure:
            value = min(100.0, max(0.0, raw))
            clamped = clamped or value != raw
        projected.append(
            {
                "date": (last + timedelta(days=offset)).isoformat(),
                "projected": round(value, 1),
            }
        )
    direction = (
        "improving" if slope > 0.05 else "worsening" if slope < -0.05 else "flat"
    )
    if chosen_measure in ("cancellations", "mean_delay") and direction != "flat":
        direction = "worsening" if direction == "improving" else "improving"
    return {
        **punctuality.range_scope_fields(first, last, scope or punctuality.Scope()),
        "measure": chosen_measure,
        "measured_days": count,
        "unmeasured_days": len(series) - count,
        "slope_per_day": round(slope, 3),
        "direction": direction,
        "horizon_days": horizon,
        "clamped": clamped,
        "projected": projected,
    }

"""Performance regimes: the yardstick a scope is held to.

A regime binds one scope -- the network, a route, a station, a
service kind -- to stated targets over a stated period: right-time
and PPM percentages at the regime's own threshold, a cancellation
ceiling, a mean-delay ceiling, and the money consequence of PPM
landing above or below target, in cents per whole point. Targets
are stored in tenths of a percent so 95.5% is exact, and
evaluation compares tenths to tenths: a regime is met or breached
by arithmetic, never by a float that rounds kindly.

One active regime per scope per overlapping period. Two yardsticks
for the same trains over the same weeks would let any result be
argued both ways, so activation refuses an overlap and names the
regime it collides with. Drafts may overlap freely -- planning
next period's targets while this period runs is normal -- and a
closed regime is history: it still evaluates, because last
quarter's verdict must stay reproducible, but it cannot reopen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import punctuality, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso

REGIME_STATUSES = ("draft", "active", "closed")
_TRANSITIONS: Transitions = {
    "draft": ("active", "closed"),
    "active": ("closed",),
    "closed": (),
}


@dataclass(frozen=True)
class PerformanceRegime(records.ReferencedRecord, punctuality.ScopedRecord):
    id: int
    reference: str
    name: str
    scope_kind: str
    scope_code: str | None
    period_from: str
    period_to: str
    ppm_threshold_min: int
    target_right_time_tenths: int
    target_ppm_tenths: int
    max_cancellation_tenths: int
    max_mean_delay_tenths: int
    bonus_cents_per_point: int
    penalty_cents_per_point: int
    status: str
    created_by: str
    created_at: str
    activated_by: str | None
    activated_at: str | None
    closed_by: str | None
    closed_at: str | None

    presentation_money: ClassVar[tuple[tuple[str, str], ...]] = (
        ("bonus_per_point", "bonus_cents_per_point"),
        ("penalty_per_point", "penalty_cents_per_point"),
    )
    presentation_drop_extra = ("bonus_cents_per_point", "penalty_cents_per_point")

    def presentation_extra(self) -> values.Report:
        extra = super().presentation_extra()
        extra.update(
            scope=self.scope.label,
            target_right_time_percent=self.target_right_time_tenths / 10,
            target_ppm_percent=self.target_ppm_tenths / 10,
            max_cancellation_percent=self.max_cancellation_tenths / 10,
            max_mean_delay_min=self.max_mean_delay_tenths / 10,
        )
        return extra


_SELECT = "SELECT * FROM performance_regimes "
_from_row = records.row_factory(PerformanceRegime)

get_regime = records.reference_getter(
    _SELECT + "WHERE reference = ?", _from_row, "performance regime"
)

list_regimes = records.list_factory(
    _SELECT,
    _from_row,
    "period_from, scope_kind, scope_code, reference",
    (
        *records.choice_filters(
            ("status", "status", REGIME_STATUSES),
            ("scope_kind", "scope_kind", punctuality.SCOPE_KINDS),
        ),
    ),
)


@dataclass(frozen=True)
class RegimeDraft:
    """A regime as its author states it, percents in tenths."""

    name: str
    scope: punctuality.Scope
    period_from: str
    period_to: str
    target_right_time_tenths: int
    target_ppm_tenths: int
    max_cancellation_tenths: int
    max_mean_delay_tenths: int
    ppm_threshold_min: int = punctuality.DEFAULT_PPM_THRESHOLD_MIN
    bonus_cents_per_point: int = 0
    penalty_cents_per_point: int = 0


def _checked_percent(tenths: int, field: str) -> int:
    return values.int_range(tenths, field, 0, 1000)


def create_regime(store: Store, actor: str | None, draft: RegimeDraft) -> PerformanceRegime:
    """Draft one regime; activation is where overlaps are refused."""
    name = values.require_text(draft.name, field="name", max_length=120)
    scope = punctuality.checked_scope(store, draft.scope.kind, draft.scope.code)
    first, last = values.parse_date_range(draft.period_from, draft.period_to, max_days=3660)
    right_time = _checked_percent(draft.target_right_time_tenths, "target_right_time")
    ppm = _checked_percent(draft.target_ppm_tenths, "target_ppm")
    if ppm < right_time:
        raise ConflictError(
            "the PPM target cannot sit below the right-time target: "
            "every right-time train is within any PPM threshold",
            code="regime_ppm_below_right_time",
        )
    cancellations = _checked_percent(draft.max_cancellation_tenths, "max_cancellations")
    mean_delay = values.int_range(draft.max_mean_delay_tenths, "max_mean_delay", 0, 6000)
    threshold = values.int_range(draft.ppm_threshold_min, "ppm_threshold_min", 1, 60)
    bonus = values.int_range(draft.bonus_cents_per_point, "bonus_per_point", 0, 100_000_000)
    penalty = values.int_range(draft.penalty_cents_per_point, "penalty_per_point", 0, 100_000_000)
    with store.mutation(actor) as who:
        reference = records.new_reference(store, "performance_regimes", "REG")
        store.insert_audited(
            who,
            "INSERT INTO performance_regimes(reference, name, scope_kind, "
            "scope_code, period_from, period_to, ppm_threshold_min, "
            "target_right_time_tenths, target_ppm_tenths, "
            "max_cancellation_tenths, max_mean_delay_tenths, "
            "bonus_cents_per_point, penalty_cents_per_point, "
            "created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                name,
                scope.kind,
                scope.code,
                first.isoformat(),
                last.isoformat(),
                threshold,
                right_time,
                ppm,
                cancellations,
                mean_delay,
                bonus,
                penalty,
            ),
            ("regime.create", "performance_regime", reference, f"{scope.label} {name}"),
        )
    return get_regime(store, reference)


def transition_regime(
    store: Store, actor: str | None, reference: str, target: str
) -> PerformanceRegime:
    """Activate or close one regime, refusing overlapping actives."""
    wanted = values.require_choice(target, REGIME_STATUSES, field="status")
    with store.mutation(actor) as who:
        current = get_regime(store, reference)
        require_transition(
            f"performance regime {current.reference}", current.status, wanted, _TRANSITIONS
        )
        if wanted == "active":
            clash = store.fetchone(
                "SELECT reference, name FROM performance_regimes "
                "WHERE status = 'active' AND scope_kind = ? "
                "AND scope_code IS ? AND period_from <= ? AND period_to >= ? "
                "AND id <> ? LIMIT 1",
                (
                    current.scope_kind,
                    current.scope_code,
                    current.period_to,
                    current.period_from,
                    current.id,
                ),
            )
            if clash is not None:
                raise ConflictError(
                    f"{clash['reference']} ({clash['name']}) already holds "
                    f"{current.scope.label} over an overlapping period",
                    code="regime_overlap",
                )
            store.execute(
                "UPDATE performance_regimes SET status = 'active', "
                "activated_by = ?, activated_at = ? WHERE id = ?",
                (who, utc_now_iso(), current.id),
            )
        else:
            store.execute(
                "UPDATE performance_regimes SET status = 'closed', "
                "closed_by = ?, closed_at = ? WHERE id = ?",
                (who, utc_now_iso(), current.id),
            )
        store.audit(
            who,
            f"regime.{wanted}",
            "performance_regime",
            current.reference,
            f"{current.scope.label} {current.period_from}..{current.period_to}",
        )
    return get_regime(store, reference)


def _verdict(
    measure: str,
    actual_tenths: int | None,
    target_tenths: int,
    *,
    ceiling: bool,
    unit: str,
) -> values.Report:
    """One target judged: met, breached, or unmeasured."""
    if actual_tenths is None:
        status = "unmeasured"
        margin = None
    elif ceiling:
        status = "met" if actual_tenths <= target_tenths else "breached"
        margin = target_tenths - actual_tenths
    else:
        status = "met" if actual_tenths >= target_tenths else "breached"
        margin = actual_tenths - target_tenths
    return {
        "measure": measure,
        "actual": None if actual_tenths is None else actual_tenths / 10,
        "target": target_tenths / 10,
        "unit": unit,
        "margin": None if margin is None else margin / 10,
        "status": status,
    }


def evaluate_regime(store: Store, reference: str) -> values.Report:
    """Judge one regime's period and scope against the facts.

    The money consequence follows PPM alone, per whole point:
    bonus cents for each point above target, penalty cents for
    each point below, stated as a signed amount where positive is
    earned and negative is owed. An unmeasured PPM -- no final
    arrivals recorded -- earns and owes nothing, and says so
    instead of pretending to a verdict.
    """
    regime = get_regime(store, reference)
    summary = punctuality.measure(
        store,
        regime.period_from,
        regime.period_to,
        regime.scope,
        ppm_threshold_min=regime.ppm_threshold_min,
    )
    tenths = punctuality.headline_tenths(summary)
    verdicts = [
        _verdict(
            "right_time",
            tenths["right_time_tenths"],
            regime.target_right_time_tenths,
            ceiling=False,
            unit="percent",
        ),
        _verdict(
            "ppm",
            tenths["ppm_tenths"],
            regime.target_ppm_tenths,
            ceiling=False,
            unit="percent",
        ),
        _verdict(
            "cancellations",
            tenths["cancellation_tenths"],
            regime.max_cancellation_tenths,
            ceiling=True,
            unit="percent",
        ),
        _verdict(
            "mean_delay",
            tenths["mean_delay_tenths"],
            regime.max_mean_delay_tenths,
            ceiling=True,
            unit="minutes",
        ),
    ]
    breached = [row["measure"] for row in verdicts if row["status"] == "breached"]
    unmeasured = [row["measure"] for row in verdicts if row["status"] == "unmeasured"]
    ppm_tenths = tenths["ppm_tenths"]
    if ppm_tenths is None:
        money_cents: int | None = None
        points = None
    else:
        points = (ppm_tenths - regime.target_ppm_tenths) // 10
        if ppm_tenths < regime.target_ppm_tenths:
            points = -((regime.target_ppm_tenths - ppm_tenths) // 10)
        rate = regime.bonus_cents_per_point if points >= 0 else regime.penalty_cents_per_point
        money_cents = points * rate
    return {
        "regime": regime.to_dict(),
        "services": summary["services"],
        "cancelled": summary["cancelled"],
        "measured_final_arrivals": summary["measured_final_arrivals"],
        "coverage_percent": summary["coverage_percent"],
        "verdicts": verdicts,
        "breached": breached,
        "unmeasured": unmeasured,
        "overall": ("breached" if breached else "unmeasured" if unmeasured else "met"),
        "ppm_points_vs_target": points,
        "money_cents": money_cents,
        "money": None if money_cents is None else values.format_money(money_cents),
    }


def regime_board(store: Store, on_date: str) -> values.Report:
    """Every regime covering one day, each with its live verdict.

    Drafts are named as drafts rather than judged silently: the
    board is what control reads in the morning, and a target
    nobody activated must not look like a promise being kept.
    """
    day = values.parse_date(on_date, field="on").isoformat()
    covering = store.fetchall(
        "SELECT reference FROM performance_regimes "
        "WHERE period_from <= ? AND period_to >= ? "
        "ORDER BY scope_kind, scope_code, reference",
        (day, day),
    )
    entries = []
    for row in covering:
        evaluation = evaluate_regime(store, str(row["reference"]))
        raw_regime = evaluation["regime"]
        regime: values.Report = raw_regime if isinstance(raw_regime, dict) else {}
        entries.append(
            {
                "reference": regime["reference"],
                "name": regime["name"],
                "scope": regime["scope"],
                "status": regime["status"],
                "overall": evaluation["overall"],
                "breached": evaluation["breached"],
                "coverage_percent": evaluation["coverage_percent"],
                "money": evaluation["money"],
            }
        )
    return {
        "on": day,
        "regimes": entries,
        "active": sum(1 for entry in entries if entry["status"] == "active"),
        "breached": sum(
            1 for entry in entries if entry["status"] == "active" and entry["overall"] == "breached"
        ),
    }

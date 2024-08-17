"""Performance digest: one period's whole story on one page.

Measures, regimes, attribution, plans, compensation and packs
each answer their own question well and nobody's question
together. The digest is the Monday-morning page: how punctual
the period was, which regimes it breached, how much delay is
still unexplained or disputed, which improvement plans are
overdue, what compensation exposure stands, and which regulatory
packs need attention -- with an attention list naming everything
that wants a human, worst first, so the page can be read top
down and acted on in order.

Nothing here computes a new measure. Every figure is read from
the module that owns it, so the digest can never disagree with
the detailed answer behind it; it only decides what deserves to
be on the page and in what order.
"""

from __future__ import annotations

import railora.delay_attribution as delay_attribution
import railora.performance_compensation as performance_compensation
import railora.performance_plans as performance_plans
import railora.performance_regimes as performance_regimes
import railora.performance_reports as performance_reports
import railora.punctuality as punctuality
from railora import values
from railora.store import Store

#: Coverage below this percent earns an attention entry: the
#: measures may be fine, but they are standing on thin evidence.
LOW_COVERAGE_PERCENT = 80.0


def _attention(
    *,
    coverage_percent: float | None,
    breached_regimes: list[str],
    disputed_minutes: int,
    unattributed_minutes: int,
    overdue_plan_count: int,
    overdue_action_count: int,
    flagged_claims: int,
    returned_packs: int,
    drifted_packs: int,
) -> list[values.Report]:
    """Everything wanting a human, worst first, as data."""
    counted = (
        (1, "pack_returned", returned_packs, "regulatory pack(s) returned"),
        (2, "plan_overdue", overdue_plan_count, "improvement plan(s) overdue"),
        (3, "claim_flagged", flagged_claims, "compensation claim(s) flagged"),
        (4, "attribution_disputed", disputed_minutes, "attributed minute(s) disputed"),
        (5, "action_overdue", overdue_action_count, "improvement action(s) overdue"),
        (6, "pack_drifted", drifted_packs, "submitted pack(s) drifted from live facts"),
        (8, "delay_unattributed", unattributed_minutes, "delay minute(s) unattributed"),
    )
    entries: list[tuple[int, str, str]] = [
        (0, "regime_breached", f"regime {name} breached its targets")
        for name in breached_regimes
    ]
    entries += [
        (rank, kind, f"{count} {label}")
        for rank, kind, count, label in counted
        if count
    ]
    if coverage_percent is not None and coverage_percent < LOW_COVERAGE_PERCENT:
        entries.append(
            (
                7,
                "low_coverage",
                f"measured coverage {coverage_percent}% is below {LOW_COVERAGE_PERCENT:.0f}%",
            )
        )
    entries.sort(key=lambda entry: (entry[0], entry[2]))
    return [{"kind": kind, "detail": detail} for _rank, kind, detail in entries]


def period_digest(
    store: Store,
    from_date: str,
    to_date: str,
    scope: punctuality.Scope | None = None,
) -> values.Report:
    """The whole performance story of one period and scope."""
    first, last = values.year_range_text(from_date, to_date)
    chosen = scope or punctuality.Scope()
    summary = punctuality.measure(store, first, last, chosen)
    final = punctuality.final_table(summary)

    regime_rows = store.fetchall(
        "SELECT reference, name, status FROM performance_regimes "
        "WHERE scope_kind = ? AND scope_code IS ? "
        "AND period_from <= ? AND period_to >= ? "
        "ORDER BY period_from, reference",
        (chosen.kind, chosen.code, last, first),
    )
    regime_entries: list[values.Report] = []
    breached_names: list[str] = []
    for row in regime_rows:
        evaluation = performance_regimes.evaluate_regime(store, str(row["reference"]))
        if row["status"] == "active" and evaluation["overall"] == "breached":
            breached_names.append(str(row["name"]))
        regime_entries.append(
            {
                "reference": row["reference"],
                "name": row["name"],
                "status": row["status"],
                "overall": evaluation["overall"],
                "breached": evaluation["breached"],
                "money": evaluation["money"],
            }
        )

    coverage = delay_attribution.attribution_coverage(store, first, last)
    overdue = performance_plans.overdue_plans(store, last)
    active_plans = [
        plan
        for plan in performance_plans.list_plans(store, status="active")
        if plan.scope == chosen and plan.starts_on <= last and plan.due_on >= first
    ]
    plan_entries = []
    for plan in active_plans:
        progress = performance_plans.plan_progress(store, plan.reference)
        plan_entries.append(
            {
                "reference": plan.reference,
                "title": plan.title,
                "owner": plan.owner,
                "measure": plan.target_measure,
                "current": progress["current"],
                "target": progress["target"],
                "gap": progress["gap"],
                "due_on": plan.due_on,
            }
        )

    linkage = performance_compensation.compensation_linkage(store, first, last)
    pack_rows = store.fetchall(
        "SELECT reference, status FROM regulatory_packs "
        "WHERE scope_kind = ? AND scope_code IS ? "
        "AND period_from <= ? AND period_to >= ? ORDER BY period_from, reference",
        (chosen.kind, chosen.code, last, first),
    )
    packs_by_status: dict[str, int] = {}
    drifted = 0
    for row in pack_rows:
        status = str(row["status"])
        packs_by_status[status] = packs_by_status.get(status, 0) + 1
        if status in ("submitted", "accepted"):
            drift = performance_reports.pack_drift(store, str(row["reference"]))
            if drift["drifted"]:
                drifted += 1

    coverage_percent = summary["coverage_percent"]
    attention = _attention(
        coverage_percent=(
            coverage_percent if isinstance(coverage_percent, float) else None
        ),
        breached_regimes=breached_names,
        disputed_minutes=punctuality.count_of(coverage["disputed_minutes"]),
        unattributed_minutes=punctuality.count_of(coverage["unattributed_minutes"]),
        overdue_plan_count=punctuality.count_of(overdue["overdue_plan_count"]),
        overdue_action_count=punctuality.count_of(overdue["overdue_action_count"]),
        flagged_claims=punctuality.count_of(linkage["claims_flagged"]),
        returned_packs=packs_by_status.get("returned", 0),
        drifted_packs=drifted,
    )
    return {
        **punctuality.range_scope_fields(first, last, chosen),
        "headline": {
            "services": summary["services"],
            "cancelled": summary["cancelled"],
            "cancellation_percent": summary["cancellation_percent"],
            "coverage_percent": coverage_percent,
            "right_time_percent": final.get("right_time_percent"),
            "ppm_percent": final.get("ppm_percent"),
            "mean_delay_min": final.get("mean_delay_min"),
            "max_delay_min": final.get("max_delay_min"),
        },
        "regimes": regime_entries,
        "attribution": {
            "delay_minutes": coverage["delay_minutes"],
            "attributed_percent": coverage["attributed_percent"],
            "settled_minutes": coverage["settled_minutes"],
            "disputed_minutes": coverage["disputed_minutes"],
            "unattributed_minutes": coverage["unattributed_minutes"],
            "by_responsibility": coverage["by_responsibility"],
        },
        "plans": plan_entries,
        "overdue": {
            "plans": overdue["overdue_plan_count"],
            "actions": overdue["overdue_action_count"],
        },
        "compensation": {
            "claims_checked": linkage["claims_checked"],
            "claims_flagged": linkage["claims_flagged"],
            "eligible_tickets": linkage["eligible_tickets"],
            "exposure": linkage["exposure"],
        },
        "packs": {
            "by_status": packs_by_status,
            "drifted_submitted": drifted,
        },
        "attention": attention,
        "attention_count": len(attention),
    }

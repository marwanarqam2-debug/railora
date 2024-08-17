"""Cross-register audit for crossings and lineside safety.

Each register is consistent on its own; the audit looks for the
places where they disagree with each other. A crossing in degraded
working with no open kit failure has forgotten why it degraded; an
active crossing with an open kit failure is claiming kit it does not
have. A high-risk crossing with no live proposal has a score nobody
is acting on, an unassessed busy crossing has no score at all, and
vegetation still blinding a crossing past its remedial date is two
registers failing together. Findings are derived at read time and
named by rule, so fixing the underlying record clears the finding.
"""

from __future__ import annotations

from datetime import date

from railora import crossings, records, values
from railora.store import Store

_BUSY_MOMENT = 10000


def _finding(rule: str, severity: str, crossing: str, detail: str) -> values.Report:
    return {"rule": rule, "severity": severity, "crossing": crossing, "detail": detail}


@values.dated_report(key="on")
def crossing_audit(store: Store, audit_day: date) -> values.Report:
    """Every cross-register disagreement, worst first, as of a day."""
    findings: list[values.Report] = []
    live_proposals = {
        str(row["crossing_code"])
        for row in store.fetchall(
            "SELECT DISTINCT crossing_code FROM crossing_proposals "
            "WHERE status IN ('proposed', 'approved')",
            (),
        )
    }
    for crossing in crossings.list_crossings(store):
        kit_failures_open = store.scalar_int(
            "SELECT COUNT(*) AS n FROM crossing_events WHERE crossing_code = ? "
            "AND status = 'open' AND kind LIKE '%_failure'",
            (crossing.code,),
            "n",
        )
        if crossing.status == "degraded" and not kit_failures_open:
            findings.append(
                _finding(
                    "degraded_without_open_kit_failure",
                    "major",
                    crossing.code,
                    "in degraded working but no kit failure is open; "
                    "restore it or record the failure",
                )
            )
        if crossing.status == "active" and kit_failures_open:
            findings.append(
                _finding(
                    "active_with_open_kit_failure",
                    "critical",
                    crossing.code,
                    f"{kit_failures_open} kit failure(s) open while claiming normal working",
                )
            )
        if crossing.status == "closed":
            if crossing.code in live_proposals:
                findings.append(
                    _finding(
                        "closed_with_live_proposal",
                        "minor",
                        crossing.code,
                        "closed to the road but a proposal is still live",
                    )
                )
            continue
        if (
            crossing.latest_risk_band in ("high", "intolerable")
            and crossing.code not in live_proposals
        ):
            findings.append(
                _finding(
                    "high_risk_without_live_proposal",
                    "major",
                    crossing.code,
                    f"latest band {crossing.latest_risk_band} "
                    f"({crossing.latest_risk_score}) with no live closure "
                    "or upgrade proposal",
                )
            )
        if (
            crossing.latest_risk_band is None
            and crossing.traffic_moment >= _BUSY_MOMENT
        ):
            findings.append(
                _finding(
                    "unassessed_busy_crossing",
                    "major",
                    crossing.code,
                    f"traffic moment {crossing.traffic_moment} and no risk assessment on record",
                )
            )
        required = crossings.required_sight_distance_m(crossing.section_max_speed_kmh)
        if (
            crossing.kind == "passive"
            and required
            and crossing.sighting_shortfall_m * 2 > required
        ):
            findings.append(
                _finding(
                    "passive_sighting_severely_short",
                    "major",
                    crossing.code,
                    f"sighting {crossing.sight_distance_m}m against "
                    f"{required}m required at line speed",
                )
            )
    obstructed = records.dict_rows(
        store,
        "SELECT reference, crossing_code AS crossing, remedial_due_on "
        "FROM lineside_inspections WHERE sighting_obstructed = 1 "
        "AND remedial_status = 'open' AND remedial_due_on < ? "
        "ORDER BY remedial_due_on",
        (audit_day.isoformat(),),
    )
    for row in obstructed:
        findings.append(
            _finding(
                "obstructed_sighting_remedial_overdue",
                "critical",
                str(row["crossing"]),
                f"vegetation inspection {row['reference']} still blinding "
                f"the crossing, remedial due {row['remedial_due_on']}",
            )
        )
    stale_critical = records.dict_rows(
        store,
        "SELECT reference, crossing_code AS crossing, occurred_on "
        "FROM crossing_events WHERE status = 'open' "
        "AND severity = 'critical' AND occurred_on < date(?, '-30 days') "
        "ORDER BY occurred_on",
        (audit_day.isoformat(),),
    )
    for row in stale_critical:
        findings.append(
            _finding(
                "critical_event_open_over_30_days",
                "critical",
                str(row["crossing"]),
                f"critical event {row['reference']} open since {row['occurred_on']}",
            )
        )
    overdue_reviews = records.dict_rows(
        store,
        "SELECT a.crossing_code AS crossing, a.next_review_on "
        "FROM crossing_assessments a WHERE a.next_review_on < ? "
        "AND a.id = (SELECT MAX(later.id) FROM crossing_assessments later "
        "WHERE later.crossing_code = a.crossing_code) "
        "ORDER BY a.next_review_on",
        (audit_day.isoformat(),),
    )
    for row in overdue_reviews:
        findings.append(
            _finding(
                "risk_review_overdue",
                "minor",
                str(row["crossing"]),
                f"latest assessment review fell due {row['next_review_on']}",
            )
        )
    severity_order = {"critical": 0, "major": 1, "minor": 2}
    findings.sort(
        key=lambda f: (
            severity_order[str(f["severity"])],
            str(f["crossing"]),
            str(f["rule"]),
        )
    )
    return {
        "findings": findings,
        "finding_count": len(findings),
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "clean": not findings,
    }

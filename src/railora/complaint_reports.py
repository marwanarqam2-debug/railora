"""Complaints reporting: volume, SLA attainment and recovery money.

One range report over complaints filed in the range, with the two
derivations that need care stated plainly. SLA attainment is judged
on complaints resolved in the range (resolution clock) and on
complaints filed in the range that have had a first response
(response clock), each as met over judged, never blended. Payouts are
grouped by outcome over resolutions in the range, so the money is
attributed to when recovery was promised. Repeat complainants are
contacts with two or more complaints filed in the range; root-cause
counts carry the safety/incident-review vocabulary through, so a
tagged complaint pattern reads beside incident recurrence.
"""

from __future__ import annotations

from railora import records, values
from railora.store import Store

# Grouping queries are literals from a closed mapping, so no caller
# text ever reaches the SQL; only the range is bound.
_GROUP_QUERIES = {
    "category": "SELECT category AS label, COUNT(*) AS complaints FROM complaints "
    "WHERE filed_on BETWEEN ? AND ? GROUP BY category "
    "ORDER BY complaints DESC, label",
    "station": "SELECT COALESCE(station_code, 'none') AS label, "
    "COUNT(*) AS complaints FROM complaints WHERE filed_on BETWEEN ? AND ? "
    "GROUP BY label ORDER BY complaints DESC, label",
    "channel": "SELECT channel AS label, COUNT(*) AS complaints FROM complaints "
    "WHERE filed_on BETWEEN ? AND ? GROUP BY channel "
    "ORDER BY complaints DESC, label",
    "severity": "SELECT severity AS label, COUNT(*) AS complaints FROM complaints "
    "WHERE filed_on BETWEEN ? AND ? GROUP BY severity "
    "ORDER BY complaints DESC, label",
    "status": "SELECT status AS label, COUNT(*) AS complaints FROM complaints "
    "WHERE filed_on BETWEEN ? AND ? GROUP BY status "
    "ORDER BY complaints DESC, label",
    "root_cause": "SELECT COALESCE(root_cause_category, 'untagged') AS label, "
    "COUNT(*) AS complaints FROM complaints WHERE filed_on BETWEEN ? AND ? "
    "GROUP BY label ORDER BY complaints DESC, label",
}


def _grouped(store: Store, grouping: str, start: str, end: str) -> list[dict[str, object]]:
    return records.dict_rows(store, _GROUP_QUERIES[grouping], (start, end))


def _percent(met: int, judged: int) -> float | None:
    return round(met * 100 / judged, 1) if judged else None


def complaints_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    start, end = values.parse_date_range(from_date, to_date, max_days=3660)
    first, last = start.isoformat(), end.isoformat()
    filed = store.scalar_int(
        "SELECT COUNT(*) AS n FROM complaints WHERE filed_on BETWEEN ? AND ?",
        (first, last),
        "n",
    )
    resolved_rows = records.dict_rows(
        store,
        "SELECT COUNT(*) AS judged, "
        "SUM(CASE WHEN resolved_on <= resolution_due_on THEN 1 ELSE 0 END) AS met "
        "FROM complaints WHERE resolved_on BETWEEN ? AND ?",
        (first, last),
    )
    response_rows = records.dict_rows(
        store,
        "SELECT COUNT(*) AS judged, "
        "SUM(CASE WHEN first_responded_on <= first_response_due_on "
        "THEN 1 ELSE 0 END) AS met FROM complaints "
        "WHERE filed_on BETWEEN ? AND ? AND first_responded_on IS NOT NULL",
        (first, last),
    )
    payouts = records.dict_rows(
        store,
        "SELECT outcome, COUNT(*) AS resolutions, "
        "COALESCE(SUM(outcome_amount_cents), 0) AS amount_cents "
        "FROM complaints WHERE resolved_on BETWEEN ? AND ? "
        "GROUP BY outcome ORDER BY outcome",
        (first, last),
    )
    repeats = records.dict_rows(
        store,
        "SELECT complainant_contact AS contact, COUNT(*) AS complaints, "
        "COUNT(DISTINCT category) AS categories, "
        "SUM(outcome_amount_cents) AS payout_cents FROM complaints "
        "WHERE filed_on BETWEEN ? AND ? GROUP BY complainant_contact "
        "HAVING COUNT(*) >= 2 ORDER BY complaints DESC, contact",
        (first, last),
    )
    reopened = store.scalar_int(
        "SELECT COUNT(*) AS n FROM complaints WHERE reopened_on BETWEEN ? AND ?",
        (first, last),
        "n",
    )
    escalated = store.scalar_int(
        "SELECT COUNT(*) AS n FROM complaints WHERE filed_on BETWEEN ? AND ? "
        "AND escalation_level > 0",
        (first, last),
        "n",
    )
    resolution_judged = int(str(resolved_rows[0]["judged"]))
    resolution_met = int(str(resolved_rows[0]["met"] or 0))
    response_judged = int(str(response_rows[0]["judged"]))
    response_met = int(str(response_rows[0]["met"] or 0))
    return {
        **values.range_fields(start, end),
        "filed": filed,
        "by_category": _grouped(store, "category", first, last),
        "by_station": _grouped(store, "station", first, last),
        "by_channel": _grouped(store, "channel", first, last),
        "by_severity": _grouped(store, "severity", first, last),
        "by_status": _grouped(store, "status", first, last),
        "root_causes": _grouped(store, "root_cause", first, last),
        "sla": {
            "resolution_judged": resolution_judged,
            "resolution_met": resolution_met,
            "resolution_attainment_percent": _percent(resolution_met, resolution_judged),
            "first_response_judged": response_judged,
            "first_response_met": response_met,
            "first_response_attainment_percent": _percent(response_met, response_judged),
        },
        "payouts_by_outcome": payouts,
        "total_payout_cents": sum(int(str(row["amount_cents"])) for row in payouts),
        "total_payout": values.format_money(sum(int(str(row["amount_cents"])) for row in payouts)),
        "repeat_complainants": repeats,
        "reopened": reopened,
        "escalated": escalated,
    }

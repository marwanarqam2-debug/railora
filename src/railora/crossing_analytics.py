"""Crossing analytics: trends, misuse shape and kit reliability.

The registers answer what is true now; these answers read them over
time. Monthly trend puts events and trespass on one calendar so a
bad season is visible as a season. Misuse profile says which
crossings and which hours collect the zigzags, which is where
enforcement and cameras belong. Kit reliability turns barrier,
light and bell failures into counts and mean restoration minutes per
crossing, so a flaky installation stands out from an unlucky one.
Proposal pipeline values the closure and upgrade queue in cents,
band movement shows whether assessments are improving or merely
repeating, and remedial ageing buckets the lineside debt by how
long it has waited.
"""

from __future__ import annotations

from railora import records, values
from railora.store import Store


def monthly_trend(store: Store, from_date: str, to_date: str) -> values.Report:
    """Events and trespass month by month over a range."""
    trend_start, trend_end = values.year_range_text(from_date, to_date)
    event_rows = records.dict_rows(
        store,
        "SELECT substr(occurred_on, 1, 7) AS month, COUNT(*) AS events, "
        "SUM(kind = 'misuse') AS misuse, SUM(kind = 'near_miss') AS near_misses, "
        "SUM(kind = 'collision') AS collisions, "
        "SUM(kind IN ('barrier_failure', 'light_failure', 'bell_failure')) "
        "AS kit_failures FROM crossing_events "
        "WHERE occurred_on BETWEEN ? AND ? GROUP BY month ORDER BY month",
        (trend_start, trend_end),
    )
    trespass_rows = records.dict_rows(
        store,
        "SELECT substr(reported_on, 1, 7) AS month, COUNT(*) AS reports, "
        "SUM(kind = 'near_miss') AS near_misses FROM trespass_reports "
        "WHERE reported_on BETWEEN ? AND ? GROUP BY month ORDER BY month",
        (trend_start, trend_end),
    )
    months: dict[str, values.Report] = {}
    for row in event_rows:
        months[str(row["month"])] = {
            **row,
            "trespass_reports": 0,
            "trespass_near_misses": 0,
        }
    for row in trespass_rows:
        entry = months.setdefault(
            str(row["month"]),
            {
                "month": row["month"],
                "events": 0,
                "misuse": 0,
                "near_misses": 0,
                "collisions": 0,
                "kit_failures": 0,
            },
        )
        entry["trespass_reports"] = row["reports"]
        entry["trespass_near_misses"] = row["near_misses"]
    ordered = [months[month] for month in sorted(months)]
    return {
        **values.range_fields(trend_start, trend_end),
        "months": ordered,
        "busiest_month": max(
            ordered, key=lambda e: int(str(e["events"])), default=None
        ),
    }


def misuse_profile(store: Store, from_date: str, to_date: str) -> values.Report:
    """Misuse and near misses by crossing and by hour of day."""
    misuse_start, misuse_end = values.year_range_text(from_date, to_date)
    by_crossing = records.dict_rows(
        store,
        "SELECT e.crossing_code AS crossing, "
        "COUNT(*) AS events, SUM(e.kind = 'misuse') AS misuse, "
        "SUM(e.kind = 'near_miss') AS near_misses, "
        "SUM(e.severity = 'critical') AS critical "
        "FROM crossing_events e JOIN level_crossings c ON c.code = e.crossing_code "
        "WHERE e.occurred_on BETWEEN ? AND ? "
        "AND e.kind IN ('misuse', 'near_miss', 'collision') "
        "GROUP BY e.crossing_code ORDER BY events DESC, e.crossing_code",
        (misuse_start, misuse_end),
    )
    # Protection is derived in the register, not stored; recompute
    # it here from the kit flags.
    kit_rows = records.dict_rows(
        store,
        "SELECT code, barriers, lights, bells FROM level_crossings",
        (),
    )
    kit_by_code = {str(row["code"]): row for row in kit_rows}
    for row in by_crossing:
        kit = kit_by_code.get(str(row["crossing"]), {})
        row["protection"] = (
            "barriers"
            if kit.get("barriers")
            else "lights_and_bells"
            if kit.get("lights") and kit.get("bells")
            else "lights"
            if kit.get("lights")
            else "bells"
            if kit.get("bells")
            else "passive"
        )
    by_hour = records.dict_rows(
        store,
        "SELECT occurred_min / 60 AS hour, COUNT(*) AS events "
        "FROM crossing_events WHERE occurred_on BETWEEN ? AND ? "
        "AND kind IN ('misuse', 'near_miss') "
        "GROUP BY hour ORDER BY events DESC, hour",
        (misuse_start, misuse_end),
    )
    return {
        **values.range_fields(misuse_start, misuse_end),
        "by_crossing": by_crossing,
        "by_hour": by_hour,
        "peak_hour": by_hour[0]["hour"] if by_hour else None,
        "total_misuse": sum(int(str(r["misuse"])) for r in by_crossing),
    }


def kit_reliability(store: Store, from_date: str, to_date: str) -> values.Report:
    """Barrier, light and bell failures per crossing, restored how fast."""
    kit_start, kit_end = values.year_range_text(from_date, to_date)
    rows = records.dict_rows(
        store,
        "SELECT crossing_code AS crossing, COUNT(*) AS failures, "
        "SUM(kind = 'barrier_failure') AS barrier_failures, "
        "SUM(kind = 'light_failure') AS light_failures, "
        "SUM(kind = 'bell_failure') AS bell_failures, "
        "SUM(status = 'open') AS still_open, "
        "SUM(CASE WHEN status = 'cleared' THEN "
        "(julianday(cleared_on) - julianday(occurred_on)) * 1440 "
        "+ cleared_min - occurred_min ELSE 0 END) AS cleared_minutes, "
        "SUM(status = 'cleared') AS cleared "
        "FROM crossing_events WHERE occurred_on BETWEEN ? AND ? "
        "AND kind IN ('barrier_failure', 'light_failure', 'bell_failure') "
        "GROUP BY crossing_code ORDER BY failures DESC, crossing_code",
        (kit_start, kit_end),
    )
    for row in rows:
        cleared = int(str(row["cleared"]))
        row["mean_restore_minutes"] = (
            round(float(str(row["cleared_minutes"])) / cleared, 1) if cleared else None
        )
    return {
        **values.range_fields(kit_start, kit_end),
        "by_crossing": rows,
        "total_failures": sum(int(str(r["failures"])) for r in rows),
        "still_open": sum(int(str(r["still_open"])) for r in rows),
    }


def proposal_pipeline(store: Store, on_date: str) -> values.Report:
    """The closure and upgrade queue valued by status and kind."""
    pipeline_day = values.judged_day(on_date)
    by_status = records.dict_rows(
        store,
        "SELECT status, COUNT(*) AS proposals, SUM(cost_cents) AS cost_cents, "
        "SUM(annual_benefit_cents) AS annual_benefit_cents "
        "FROM crossing_proposals GROUP BY status ORDER BY status",
        (),
    )
    by_kind = records.dict_rows(
        store,
        "SELECT kind, COUNT(*) AS proposals, "
        "SUM(status IN ('proposed', 'approved')) AS live, "
        "SUM(CASE WHEN status IN ('proposed', 'approved') "
        "THEN cost_cents ELSE 0 END) AS live_cost_cents "
        "FROM crossing_proposals GROUP BY kind ORDER BY kind",
        (),
    )
    live = records.dict_rows(
        store,
        "SELECT reference, crossing_code AS crossing, kind, title, cost_cents, "
        "annual_benefit_cents, status, proposed_on, "
        "CAST(julianday(?) - julianday(proposed_on) AS INTEGER) AS waiting_days "
        "FROM crossing_proposals WHERE status IN ('proposed', 'approved') "
        "ORDER BY waiting_days DESC, reference",
        (pipeline_day,),
    )
    for entry in live:
        benefit = int(str(entry["annual_benefit_cents"]))
        entry["payback_years"] = (
            round(int(str(entry["cost_cents"])) / benefit, 2) if benefit else None
        )
    return {
        "on": pipeline_day,
        "by_status": by_status,
        "by_kind": by_kind,
        "live": live,
        "live_cost_cents": sum(int(str(e["cost_cents"])) for e in live),
        "longest_waiting_days": max(
            (int(str(e["waiting_days"])) for e in live), default=0
        ),
    }


def band_movement(store: Store) -> values.Report:
    """First against latest assessment band for every assessed crossing."""
    rows = records.dict_rows(
        store,
        "SELECT crossing_code AS crossing, COUNT(*) AS assessments, "
        "MIN(assessed_on) AS first_on, MAX(assessed_on) AS latest_on "
        "FROM crossing_assessments GROUP BY crossing_code ORDER BY crossing_code",
        (),
    )
    movements: list[values.Report] = []
    for row in rows:
        first = records.require_row(
            store.fetchone(
                "SELECT risk_score, risk_band FROM crossing_assessments "
                "WHERE crossing_code = ? ORDER BY assessed_on, id LIMIT 1",
                (row["crossing"],),
            ),
            "first assessment",
        )
        latest = records.require_row(
            store.fetchone(
                "SELECT risk_score, risk_band FROM crossing_assessments "
                "WHERE crossing_code = ? ORDER BY assessed_on DESC, id DESC LIMIT 1",
                (row["crossing"],),
            ),
            "latest assessment",
        )
        movements.append(
            {
                **row,
                "first_band": first["risk_band"],
                "first_score": first["risk_score"],
                "latest_band": latest["risk_band"],
                "latest_score": latest["risk_score"],
                "score_change": int(str(latest["risk_score"]))
                - int(str(first["risk_score"])),
            }
        )
    return {
        "crossings": movements,
        "improved": sum(1 for m in movements if int(str(m["score_change"])) < 0),
        "worsened": sum(1 for m in movements if int(str(m["score_change"])) > 0),
        "unchanged": sum(1 for m in movements if int(str(m["score_change"])) == 0),
    }


def remedial_ageing(store: Store, on_date: str) -> values.Report:
    """Open lineside remedial work bucketed by how long it has waited."""
    ageing_day = values.judged_day(on_date)
    rows = records.dict_rows(
        store,
        "SELECT kind, COUNT(*) AS open_items, "
        "SUM(remedial_due_on >= ?) AS not_yet_due, "
        "SUM(remedial_due_on < ? AND remedial_due_on >= date(?, '-30 days')) "
        "AS overdue_30, "
        "SUM(remedial_due_on < date(?, '-30 days') "
        "AND remedial_due_on >= date(?, '-90 days')) AS overdue_90, "
        "SUM(remedial_due_on < date(?, '-90 days')) AS overdue_beyond_90, "
        "SUM(sighting_obstructed = 1) AS sighting_obstructed "
        "FROM lineside_inspections WHERE remedial_status = 'open' "
        "GROUP BY kind ORDER BY kind",
        (ageing_day,) * 6,
    )
    return {
        "on": ageing_day,
        "by_kind": rows,
        "open_items": sum(int(str(r["open_items"])) for r in rows),
        "overdue_beyond_90": sum(int(str(r["overdue_beyond_90"])) for r in rows),
    }

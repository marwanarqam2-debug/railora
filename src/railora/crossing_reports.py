"""Crossing and lineside reports: the register read as a whole.

Three questions an operator asks of this domain: what happened over
a range (events by kind and crossing, kit-failure minutes, trespass,
remedial debt opened and closed), what is due (crossing inspections
overdue and upcoming, remedial work past its date, vegetation still
blinding a crossing), and where the risk sits (the latest assessment
of every live crossing, the unassessed ones named rather than
averaged away, reviews past their clock). Each answer is derived
from the registers at read time, so it cannot drift from them.
"""

from __future__ import annotations

from datetime import timedelta

from railora import crossings, lineside, records, values
from railora.store import Store


def crossing_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Events, failures, trespass and remedial movement over a range."""
    report_start, report_end = values.year_range_text(from_date, to_date)
    report_range = (report_start, report_end)
    by_kind = records.dict_rows(
        store,
        "SELECT kind, COUNT(*) AS events, "
        "SUM(severity = 'critical') AS critical, "
        "SUM(status = 'open') AS still_open "
        "FROM crossing_events WHERE occurred_on BETWEEN ? AND ? "
        "GROUP BY kind ORDER BY events DESC, kind",
        report_range,
    )
    by_crossing = records.dict_rows(
        store,
        "SELECT e.crossing_code AS crossing, c.name AS name, c.kind AS kind, "
        "COUNT(*) AS events, SUM(e.kind = 'misuse') AS misuse, "
        "SUM(e.kind = 'near_miss') AS near_misses, "
        "SUM(e.kind IN ('barrier_failure', 'light_failure', 'bell_failure')) "
        "AS kit_failures, SUM(e.incident_id IS NOT NULL) AS linked_incidents "
        "FROM crossing_events e "
        "JOIN level_crossings c ON c.code = e.crossing_code "
        "WHERE e.occurred_on BETWEEN ? AND ? "
        "GROUP BY e.crossing_code ORDER BY events DESC, e.crossing_code",
        report_range,
    )
    failure_minutes = store.scalar_int(
        "SELECT COALESCE(SUM((julianday(cleared_on) - julianday(occurred_on)) * 1440 "
        "+ cleared_min - occurred_min), 0) AS minutes FROM crossing_events "
        "WHERE status = 'cleared' AND occurred_on BETWEEN ? AND ? "
        "AND kind IN ('barrier_failure', 'light_failure', 'bell_failure')",
        report_range,
        "minutes",
    )
    trespass = records.dict_rows(
        store,
        "SELECT kind, COUNT(*) AS reports, SUM(status = 'open') AS still_open "
        "FROM trespass_reports WHERE reported_on BETWEEN ? AND ? "
        "GROUP BY kind ORDER BY reports DESC, kind",
        report_range,
    )
    remedial = records.require_row(
        store.fetchone(
            "SELECT "
            "SUM(inspected_on BETWEEN ? AND ? AND remedial_status != 'none') "
            "AS opened, "
            "SUM(remedial_done_on BETWEEN ? AND ?) AS completed, "
            "SUM(remedial_status = 'open') AS still_open, "
            "SUM(sighting_obstructed = 1 AND remedial_status = 'open') "
            "AS sighting_still_obstructed "
            "FROM lineside_inspections",
            (report_start, report_end, report_start, report_end),
        ),
        "lineside remedial summary",
    )
    totals = records.require_row(
        store.fetchone(
            "SELECT COUNT(*) AS crossings, "
            "SUM(status = 'degraded') AS degraded, "
            "SUM(status = 'closed') AS closed, "
            "SUM(kind = 'passive' AND status != 'closed') AS passive_live "
            "FROM level_crossings",
            (),
        ),
        "crossing totals",
    )
    return {
        **values.range_fields(*report_range),
        "crossings": totals["crossings"],
        "degraded": totals["degraded"] or 0,
        "closed": totals["closed"] or 0,
        "passive_live": totals["passive_live"] or 0,
        "events_by_kind": by_kind,
        "events_by_crossing": by_crossing,
        "total_events": sum(int(str(row["events"])) for row in by_kind),
        "kit_failure_minutes_cleared": failure_minutes,
        "trespass_by_kind": trespass,
        "total_trespass": sum(int(str(row["reports"])) for row in trespass),
        "remedial_opened": remedial["opened"] or 0,
        "remedial_completed": remedial["completed"] or 0,
        "remedial_still_open": remedial["still_open"] or 0,
        "sighting_still_obstructed": remedial["sighting_still_obstructed"] or 0,
    }


def inspection_plan(store: Store, on_date: str, horizon_days: int = 30) -> values.Report:
    """Crossings due inspection and remedial work due, as of a day."""
    day, horizon = values.plan_window(on_date, horizon_days)
    horizon_end = day + timedelta(days=horizon)
    due: list[values.Report] = []
    for due_crossing in crossings.list_crossings(store):
        if due_crossing.status == "closed":
            continue
        due_on = due_crossing.next_inspection_due_on
        if due_on <= horizon_end:
            due.append(
                {
                    "crossing": due_crossing.code,
                    "name": due_crossing.name,
                    "section": due_crossing.section,
                    "kind": due_crossing.kind,
                    "protection": due_crossing.protection,
                    "status": due_crossing.status,
                    "next_inspection_due_on": due_on.isoformat(),
                    "overdue": due_on < day,
                    "overdue_days": max(0, (day - due_on).days),
                    "open_events": due_crossing.open_events,
                }
            )
    due.sort(key=lambda entry: str(entry["next_inspection_due_on"]))
    remedial_due = [
        inspection.dated_dict(day)
        for inspection in lineside.list_inspections(store, remedial="open")
        if inspection.remedial_due_on is not None
        and inspection.remedial_due_on <= horizon_end.isoformat()
    ]
    return {
        **values.plan_fields(day, horizon),
        "inspections_due": due,
        "overdue_inspections": sum(1 for entry in due if entry["overdue"]),
        "remedial_due": remedial_due,
        "overdue_remedial": sum(1 for entry in remedial_due if entry["remedial_overdue"]),
    }


def risk_register(store: Store, on_date: str) -> values.Report:
    """Latest risk band of every live register_crossing, unassessed named."""
    register_day = values.on_day(on_date)
    register_entries: list[values.Report] = []
    unassessed: list[str] = []
    review_overdue: list[str] = []
    for register_crossing in crossings.list_crossings(store):
        if register_crossing.status == "closed":
            continue
        latest = store.fetchone(
            "SELECT reference, assessed_on, risk_score, risk_band, "
            "recommendation, next_review_on FROM crossing_assessments "
            "WHERE crossing_code = ? ORDER BY assessed_on DESC, id DESC LIMIT 1",
            (register_crossing.code,),
        )
        base: values.Report = {
            "crossing": register_crossing.code,
            "name": register_crossing.name,
            "section": register_crossing.section,
            "protection": register_crossing.protection,
            "traffic_moment": register_crossing.traffic_moment,
            "sighting_shortfall_m": register_crossing.sighting_shortfall_m,
        }
        if latest is None:
            unassessed.append(register_crossing.code)
            register_entries.append(
                {
                    **base,
                    "risk_band": None,
                    "risk_score": None,
                    "assessed_on": None,
                    "next_review_on": None,
                    "review_overdue": False,
                }
            )
            continue
        overdue = str(latest["next_review_on"]) < register_day.isoformat()
        if overdue:
            review_overdue.append(register_crossing.code)
        register_entries.append(
            {
                **base,
                "risk_band": latest["risk_band"],
                "risk_score": latest["risk_score"],
                "assessed_on": latest["assessed_on"],
                "next_review_on": latest["next_review_on"],
                "recommendation": latest["recommendation"],
                "review_overdue": overdue,
            }
        )
    register_entries.sort(
        key=lambda entry: (
            entry["risk_score"] is None,
            -(int(str(entry["risk_score"])) if entry["risk_score"] is not None else 0),
            str(entry["crossing"]),
        )
    )
    bands: dict[str, int] = {}
    for entry in register_entries:
        band = str(entry["risk_band"] or "unassessed")
        bands[band] = bands.get(band, 0) + 1
    return values.dated_entry(
        register_day,
        register=register_entries,
        bands=bands,
        unassessed=unassessed,
        review_overdue=review_overdue,
        high_or_worse=[
            str(entry["crossing"])
            for entry in register_entries
            if entry["risk_band"] in ("high", "intolerable")
        ],
    )


def lineside_summary(store: Store, on_date: str) -> values.Report:
    """Boundary condition by section and kind, as of a summary_day."""
    summary_day = values.on_day(on_date)
    by_section = records.dict_rows(
        store,
        "SELECT sec.from_code || '-' || sec.to_code AS section, li.kind AS kind, "
        "COUNT(*) AS inspections, "
        "SUM(li.condition_grade IN ('poor', 'critical')) AS poor_or_critical, "
        "SUM(li.remedial_status = 'open') AS remedial_open, "
        "SUM(li.remedial_status = 'open' AND li.remedial_due_on < ?) "
        "AS remedial_overdue, "
        "SUM(li.sighting_obstructed = 1 AND li.remedial_status = 'open') "
        "AS sighting_obstructed, "
        "MAX(li.inspected_on) AS latest_on "
        "FROM lineside_inspections li "
        "JOIN sections sec ON sec.id = li.section_id "
        "GROUP BY li.section_id, li.kind ORDER BY section, li.kind",
        (summary_day.isoformat(),),
    )
    open_trespass = store.scalar_int(
        "SELECT COUNT(*) AS n FROM trespass_reports WHERE status = 'open'", (), "n"
    )
    return values.dated_entry(
        summary_day,
        by_section=by_section,
        open_trespass_reports=open_trespass,
        remedial_overdue=sum(int(str(row["remedial_overdue"] or 0)) for row in by_section),
    )

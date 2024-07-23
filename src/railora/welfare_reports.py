"""Fatigue and welfare analytics: digest, trend and register export.

One page for the period: who carries the risk, where rest broke,
what reports and mitigations still stand open, which welfare checks
are overdue, whose competence or medical fitness needs attention,
and an attention list naming each item worst first. The trend
chunks the window into weeks so a pattern building over a roster
period is visible before it becomes a report. Registers export as
CSV or a JSON snapshot through the shared register machinery.
"""

from __future__ import annotations

from datetime import timedelta

from railora import (
    competence,
    crew_welfare,
    fatigue_patterns,
    fatigue_reports,
    fatigue_risk,
    records,
    register_export,
    values,
)
from railora.store import Store


def _counts(rows: list[object], field: str) -> dict[str, int]:
    tally: dict[str, int] = {}
    for row in rows:
        label = str(getattr(row, field))
        tally[label] = tally.get(label, 0) + 1
    return tally


def digest(store: Store, from_date: str, to_date: str, *, on_date: str) -> values.Report:
    """The period's fatigue, welfare and competence story on one page."""
    digest_start, digest_end = values.year_range(from_date, to_date)
    judged = values.parse_date(on_date, field="on date")
    board = fatigue_risk.risk_board(store, digest_start.isoformat(), digest_end.isoformat())
    rest = fatigue_patterns.rest_board(store, digest_start.isoformat(), digest_end.isoformat())
    reports = [
        report
        for report in fatigue_reports.list_reports(store)
        if digest_start.isoformat() <= report.reported_on <= digest_end.isoformat()
    ]
    overdue = fatigue_reports.overdue_mitigations(store, judged.isoformat())
    welfare = crew_welfare.welfare_board(store, judged.isoformat())
    medical = competence.medical_board(store, on_date=judged.isoformat())
    reassess = competence.reassessment_due(store, on_date=judged.isoformat(), within_days=90)
    attention_rows: list[values.Report] = []

    def attend(level: str, item: str, detail: str) -> None:
        attention_rows.append({"level": level, "item": item, "detail": detail})

    for member in values.report_rows(board["members"]):
        if member["band"] in ("high", "severe"):
            attend(
                str(member["band"]),
                f"fatigue risk {member['crew']}",
                f"score {member['score']} over {member['duties']} duties",
            )
    for row in values.report_rows(rest["members"]):
        if records.as_int(row["breach_count"]):
            attend(
                "high",
                f"rest breaches {row['crew']}",
                f"{row['breach_count']} rest(s) below the minimum",
            )
    for report in values.report_rows(overdue["untriaged_severe_reports"]):
        attend(
            "severe" if report["severity"] == "critical" else "high",
            f"untriaged report {report['reference']}",
            f"{report['crew_code']} waiting {report['days_waiting']} day(s)",
        )
    for step in values.report_rows(overdue["overdue_mitigations"]):
        attend(
            "moderate",
            f"overdue mitigation {step['reference']}",
            f"{step['title']} due {step['due_on']}",
        )
    for check in values.report_rows(welfare["overdue_checks"]):
        attend(
            "moderate",
            f"overdue welfare check {check['reference']}",
            f"{check['crew_code']} {check['kind']} due {check['due_on']}",
        )
    for row in values.report_rows(medical["attention"]):
        attend(
            "high",
            f"medical fitness {row['crew']}",
            f"{row['medical_state']} expires {row['expires_on']}",
        )
    for row in values.report_rows(reassess["due"]):
        if row["result"] == "not_yet_competent":
            attend(
                "high",
                f"reassessment {row['reference']}",
                f"{row['crew_code']} {row['kind']} {row['subject']}".strip(),
            )
    level_order = {"severe": 0, "high": 1, "moderate": 2, "low": 3}
    attention_rows.sort(key=lambda item: (level_order[str(item["level"])], str(item["item"])))
    return {
        **values.range_fields(digest_start, digest_end),
        "on_date": judged.isoformat(),
        "risk_bands": board["bands"],
        "members_flagged": board["flagged"],
        "top_risk": next(iter(values.report_rows(board["members"])), None),
        "rest_breaches": rest["total_breaches"],
        "members_in_rest_breach": rest["members_in_breach"],
        "fatigue_reports": {
            "filed": len(reports),
            "by_status": _counts(list(reports), "status"),
            "by_severity": _counts(list(reports), "severity"),
            "by_source": _counts(list(reports), "source"),
        },
        "overdue_mitigations": len(values.report_rows(overdue["overdue_mitigations"])),
        "overdue_welfare_checks": len(values.report_rows(welfare["overdue_checks"])),
        "open_support_cases": len(values.report_rows(welfare["open_cases"])),
        "medical_counts": medical["counts"],
        "reassessments_due": reassess["count"],
        "not_yet_competent": reassess["not_yet_competent"],
        "attention": attention_rows,
        "partial": bool(attention_rows),
    }


def trend(store: Store, from_date: str, to_date: str) -> values.Report:
    """Weekly chunks: risk flagged, reports filed, checks completed."""
    trend_start, trend_end = values.year_range(from_date, to_date)
    weeks: list[values.Report] = []
    cursor = trend_start
    while cursor <= trend_end:
        chunk_end = min(cursor + timedelta(days=6), trend_end)
        board = fatigue_risk.risk_board(store, cursor.isoformat(), chunk_end.isoformat())
        filed = [
            filed_report
            for filed_report in fatigue_reports.list_reports(store)
            if cursor.isoformat() <= filed_report.reported_on <= chunk_end.isoformat()
        ]
        checks = [
            check
            for check in crew_welfare.list_checks(store)
            if cursor.isoformat() <= check.due_on <= chunk_end.isoformat()
        ]
        members = values.report_rows(board["members"])
        weeks.append(
            {
                "from": cursor.isoformat(),
                "to": chunk_end.isoformat(),
                "members_flagged": records.as_int(board["flagged"]),
                "max_score": max(
                    (records.as_int(row["score"]) for row in members),
                    default=0,
                ),
                "reports_filed": len(filed),
                "severe_reports": sum(
                    1 for report in filed if report.severity in ("high", "critical")
                ),
                "checks_due": len(checks),
                "checks_completed": sum(1 for check in checks if check.status == "completed"),
                "checks_missed": sum(1 for check in checks if check.status == "missed"),
            }
        )
        cursor = chunk_end + timedelta(days=1)
    return {
        **values.range_fields(trend_start, trend_end),
        "weeks": weeks,
        "total_reports": sum(records.as_int(week["reports_filed"]) for week in weeks),
        "peak_flagged": max((records.as_int(week["members_flagged"]) for week in weeks), default=0),
        "partial": any(records.as_int(week["members_flagged"]) for week in weeks),
    }


REGISTERS: register_export.RegisterTable = {
    "fatigue_reports": (
        (
            "reference",
            "crew_code",
            "service",
            "incident_id",
            "source",
            "severity",
            "reported_on",
            "status",
            "reported_by",
            "triaged_by",
            "closed_by",
        ),
        lambda store: [row.to_dict() for row in fatigue_reports.list_reports(store)],
    ),
    "fatigue_mitigations": (
        (
            "reference",
            "report_reference",
            "kind",
            "title",
            "owner",
            "due_on",
            "status",
            "evidence",
            "created_by",
            "closed_by",
        ),
        lambda store: [row.to_dict() for row in fatigue_reports.list_mitigations(store)],
    ),
    "welfare_checks": (
        (
            "reference",
            "crew_code",
            "support_case_reference",
            "kind",
            "due_on",
            "status",
            "outcome",
            "checker",
            "completed_on",
        ),
        lambda store: [row.to_dict() for row in crew_welfare.list_checks(store)],
    ),
    "support_cases": (
        (
            "reference",
            "crew_code",
            "trigger_kind",
            "incident_id",
            "spad_reference",
            "opened_on",
            "coordinator",
            "status",
            "return_to_work_on",
            "phased_return_days",
        ),
        lambda store: [row.to_dict() for row in crew_welfare.list_cases(store)],
    ),
    "competence_assessments": (
        (
            "reference",
            "crew_code",
            "kind",
            "subject",
            "assessed_on",
            "valid_until",
            "assessor",
            "result",
            "score_percent",
            "status",
        ),
        lambda store: [row.to_dict() for row in competence.list_assessments(store)],
    ),
}


def export_csv(store: Store, kind: str) -> str:
    """One welfare register as CSV text."""
    return register_export.export_csv(store, REGISTERS, kind)


def snapshot(store: Store) -> values.Report:
    """Every welfare register as one JSON-ready snapshot."""
    return register_export.snapshot(store, "railora-welfare", REGISTERS)

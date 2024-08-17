"""Disruption dispatch: one expression per leaf command.

Split from :mod:`railora.cli_commands` at the same seam as the parser
declaration. Handlers translate parsed arguments into one domain call
and compute nothing themselves.
"""

from __future__ import annotations

from railora import (
    disruption_alterations,
    disruption_notices,
    disruption_reports,
    disruptions,
)
from railora.cli_handlers import Handler, call, dicts, presented
from railora.values import parse_clock


def _disruption_transition(target: str) -> Handler:
    return lambda a, s: disruptions.transition_disruption(
        s, a.actor, a.reference, target
    ).to_dict()


def _alteration_transition(target: str) -> Handler:
    return lambda a, s: disruption_alterations.transition_alteration(
        s, a.actor, a.reference, target
    ).to_dict()


DISRUPTION_COMMANDS: dict[str, Handler] = {
    "declare": lambda a, s: disruptions.declare_disruption(
        s,
        a.actor,
        cause=a.cause,
        severity=a.severity,
        title=a.title,
        declared_on=a.on_date,
        declared_min=parse_clock(a.at_time, field="declared time"),
        station=a.station,
        section_from=a.section_from,
        section_to=a.section_to,
        expected_end_min=(
            parse_clock(a.expected_end, field="expected end")
            if a.expected_end
            else None
        ),
    ).to_dict(),
    "activate": _disruption_transition("active"),
    "cancel": _disruption_transition("cancelled"),
    "resolve": lambda a, s: disruptions.transition_disruption(
        s,
        a.actor,
        a.reference,
        "resolved",
        on_date=a.on_date,
        at_min=parse_clock(a.at_time, field="resolved time"),
    ).to_dict(),
    "show": call(disruption_reports.disruption_detail, "reference"),
    "list": lambda a, s: dicts(
        disruptions.list_disruptions(
            s, status=a.status, cause=a.cause, severity=a.severity, on_date=a.date
        )
    ),
    "summary": call(disruption_reports.disruption_summary, "reference"),
    "affected": call(disruption_reports.affected_services, "reference", on_date="date"),
    "eligibility": call(disruption_reports.compensation_eligibility, "reference"),
    "alter": lambda a, s: disruption_alterations.add_alteration(
        s,
        a.actor,
        a.reference,
        a.service,
        a.date,
        kind=a.kind,
        at_station=a.at_station,
        via_station=a.via,
        delay_min=a.delay_min,
        note=a.note or "",
    ).to_dict(),
    "alterations": lambda a, s: dicts(
        disruption_alterations.list_alterations(
            s,
            disruption_reference=a.disruption,
            service_code=a.service,
            status=a.status,
        )
    ),
    "alteration-apply": _alteration_transition("applied"),
    "alteration-withdraw": _alteration_transition("withdrawn"),
    "alteration-show": presented(disruption_alterations.get_alteration, "reference"),
    "notice": lambda a, s: disruption_notices.issue_notice(
        s,
        a.actor,
        a.reference,
        channel=a.channel,
        message=a.message,
        issued_on=a.on_date,
        issued_min=parse_clock(a.at_time, field="issued time"),
        station=a.station,
    ).to_dict(),
    "notices": lambda a, s: dicts(
        disruption_notices.list_notices(s, a.reference, status=a.status)
    ),
    "notice-withdraw": presented(
        disruption_notices.withdraw_notice, "actor", "reference"
    ),
    "board": call(disruption_reports.station_notices, "station", on_date=None),
    "report": call(disruption_reports.disruption_report, "from_date", "to_date"),
}

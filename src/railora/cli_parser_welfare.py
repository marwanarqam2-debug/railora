"""Welfare command declaration: fatigue risk to competence currency."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def add_welfare_commands(commands: helpers.SubParsers) -> None:
    """Declare the welfare group: fatigue, welfare and competence."""
    welfare = helpers.group(commands, "welfare", "crew fatigue, welfare and competence")

    risk = helpers.leaf(
        welfare, "risk", "one member's fatigue risk, rostered and actual", "crew"
    )
    helpers.range_args(risk)
    board = helpers.leaf(
        welfare, "risk-board", "every member's fatigue risk, worst first"
    )
    helpers.range_args(board)
    helpers.option_flags(board, "--role", "--minimum-band")
    rest = helpers.leaf(
        welfare, "rest", "one member's rest compliance in depth", "crew"
    )
    helpers.range_args(rest)
    rest_board = helpers.leaf(welfare, "rest-board", "rest compliance for every member")
    helpers.range_args(rest_board)
    pattern = helpers.leaf(
        welfare, "pattern", "one member's shift-pattern risk", "crew"
    )
    helpers.range_args(pattern)

    report_file = helpers.leaf(welfare, "report-file", "file a fatigue report", "crew")
    helpers.option_flags(
        report_file, "--source", "--severity", "--description", required=True
    )
    helpers.on(report_file, required=True)
    helpers.option_flags(report_file, "--service", "--date")
    helpers.int_flags(report_file, "--incident")
    reports = helpers.leaf(welfare, "reports", "list fatigue reports")
    helpers.option_flags(reports, "--crew", "--severity", "--source")
    helpers.status(reports)
    helpers.leaf(welfare, "report-show", "one report with its mitigations", "reference")

    def _report_note(leaf_parser: argparse.ArgumentParser) -> None:
        helpers.option_flags(leaf_parser, "--note")

    helpers.leaf_table(
        welfare,
        (
            ("report-triage", "triage a reported fatigue concern"),
            ("report-mitigating", "mark a triaged report mitigating"),
            ("report-close", "close a report with its outcome"),
            ("report-withdraw", "withdraw a mistaken report"),
        ),
        _report_note,
        "reference",
    )
    mitigation_add = helpers.leaf(
        welfare, "mitigation-add", "add an owned mitigation step", "reference"
    )
    helpers.option_flags(
        mitigation_add, "--kind", "--title", "--owner", "--due", required=True
    )
    mitigations = helpers.leaf(welfare, "mitigations", "list fatigue mitigations")
    helpers.option_flags(mitigations, "--report", "--kind")
    helpers.status(mitigations)

    def _mitigation_evidence(parser: argparse.ArgumentParser) -> None:
        helpers.option_flags(parser, "--evidence")

    helpers.leaf_table(
        welfare,
        (
            ("mitigation-start", "start one mitigation"),
            ("mitigation-done", "complete one mitigation with evidence"),
            ("mitigation-cancel", "cancel one mitigation"),
        ),
        _mitigation_evidence,
        "reference",
    )
    overdue = helpers.leaf(
        welfare, "overdue", "overdue mitigations and untriaged severe reports"
    )
    helpers.on(overdue, required=True)

    case_open = helpers.leaf(welfare, "case-open", "open a support case", "crew")
    helpers.option_flags(case_open, "--trigger", "--coordinator", required=True)
    helpers.on(case_open, required=True)
    helpers.int_flags(case_open, "--incident")
    helpers.option_flags(case_open, "--spad")
    cases = helpers.leaf(welfare, "cases", "list support cases")
    helpers.option_flags(cases, "--crew", "--trigger")
    helpers.status(cases)
    helpers.leaf(welfare, "case-show", "one case with its welfare checks", "reference")
    helpers.leaf(welfare, "case-support", "mark a case supporting", "reference")
    case_return = helpers.leaf(
        welfare, "case-return", "record a phased return to work", "reference"
    )
    helpers.option_flags(case_return, "--date", required=True)
    helpers.int_flags(case_return, "--phased-days")
    case_close = helpers.leaf(
        welfare, "case-close", "close a support case", "reference"
    )
    helpers.option_flags(case_close, "--note")

    check_schedule = helpers.leaf(
        welfare, "check-schedule", "schedule a welfare check", "crew"
    )
    helpers.option_flags(check_schedule, "--kind", "--due", required=True)
    helpers.option_flags(check_schedule, "--case", "--spad")
    helpers.int_flags(check_schedule, "--incident")
    checks = helpers.leaf(welfare, "checks", "list welfare checks")
    helpers.option_flags(checks, "--crew", "--kind")
    helpers.status(checks)
    check_complete = helpers.leaf(
        welfare, "check-complete", "complete a check with its outcome", "reference"
    )
    helpers.option_flags(check_complete, "--outcome", required=True)
    helpers.on(check_complete)
    helpers.option_flags(check_complete, "--note")
    check_missed = helpers.leaf(
        welfare, "check-missed", "mark a check missed after its due date", "reference"
    )
    helpers.on(check_missed)
    helpers.option_flags(check_missed, "--note")
    check_cancel = helpers.leaf(welfare, "check-cancel", "cancel a check", "reference")
    helpers.option_flags(check_cancel, "--note")
    welfare_board = helpers.leaf(
        welfare, "board", "overdue checks, open cases, unfit outcomes"
    )
    helpers.on(welfare_board, required=True)

    assess = helpers.leaf(welfare, "assess", "record a competence assessment", "crew")
    helpers.option_flags(assess, "--kind", "--assessor", "--result", required=True)
    helpers.on(assess, required=True)
    helpers.int_flags(assess, "--valid-days", required=True)
    helpers.option_flags(assess, "--subject", "--note")
    helpers.int_flags(assess, "--score", "--certificate")
    assessments = helpers.leaf(welfare, "assessments", "list competence assessments")
    helpers.option_flags(assessments, "--crew", "--kind", "--result")
    helpers.status(assessments)
    revoke = helpers.leaf(
        welfare, "assessment-revoke", "revoke a live assessment", "reference"
    )
    helpers.option_flags(revoke, "--reason", required=True)
    currency = helpers.leaf(
        welfare, "currency", "assessment and certificate standing", "crew"
    )
    helpers.on(currency)
    knowledge = helpers.leaf(
        welfare, "knowledge", "route and traction knowledge currency", "crew"
    )
    helpers.on(knowledge)
    medical = helpers.leaf(welfare, "medical", "medical fitness expiry board")
    helpers.on(medical)
    reassessment = helpers.leaf(
        welfare, "reassessment", "assessments expiring or awaiting reassessment"
    )
    helpers.on(reassessment)
    helpers.int_flags(reassessment, "--within-days")

    digest = helpers.leaf(welfare, "digest", "the period's whole welfare story")
    helpers.range_args(digest)
    helpers.on(digest, required=True)
    trend = helpers.leaf(welfare, "trend", "weekly risk, reports and checks")
    helpers.range_args(trend)
    helpers.leaf(welfare, "export", "one welfare register as CSV", "kind")
    helpers.leaf(welfare, "snapshot", "every welfare register as one snapshot")

    helpers.reference_leaves(
        welfare, "fatigue terms as enforced", "enforced welfare limits"
    )

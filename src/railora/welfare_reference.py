"""Fatigue, welfare and competence handbook, glossary and standards.

Rostering, safety and the members themselves share words -- risk
band, quick return, currency, phased return -- that must mean one
thing when a roster is argued over. The handbook states the working
method per topic, the glossary pins each term to the meaning the
code enforces, and the standards read the enforced constants back
out of the domain modules, so published guidance and refused
behaviour cannot drift apart.
"""

from __future__ import annotations

from railora import (
    competence,
    crew_welfare,
    duty_rules,
    fatigue_patterns,
    fatigue_reports,
    fatigue_risk,
    reference_table,
    values,
)

HANDBOOK: dict[str, values.Report] = {
    "scoring_fatigue_risk": {
        "title": "Scoring fatigue risk from actual hours",
        "guidance": (
            "Risk is judged twice over the same duties: as rostered, "
            "and as actually worked where a live final-arrival record "
            "moved the finish. Every point is a named component -- "
            "hours, nights, earlies, late finishes, long duties, "
            "consecutive days, weekly excess, short and near-miss "
            "rests, quick returns, backward rotations, overrun -- so "
            "the argument is about a component, never a black box."
        ),
        "command": "welfare risk DRV1 --from 2022-12-21 --to 2022-12-27",
    },
    "judging_rest": {
        "title": "Judging rest compliance over a window",
        "guidance": (
            "Each rest is measured from the actual finish of one duty "
            "to the start of the next and judged against the minimum "
            "in force for the duty that follows. Breaches, near "
            "misses within an hour of the minimum, rest after nights, "
            "days off and the longest break in each week are stated "
            "separately; compliance is a percent of rests judged."
        ),
        "command": "welfare rest DRV1 --from 2022-12-21 --to 2022-12-27",
    },
    "reading_shift_patterns": {
        "title": "Reading shift-pattern risk",
        "guidance": (
            "Duties classify early, day, late or night, night "
            "outranking the rest. The sequence is read for backward "
            "rotations, quick returns after nights, runs of nights "
            "and earlies, and start-time spread; the verdict is the "
            "worst flag standing, not an average."
        ),
        "command": "welfare pattern DRV1 --from 2022-12-21 --to 2022-12-27",
    },
    "handling_a_fatigue_report": {
        "title": "Handling a fatigue report to closure",
        "guidance": (
            "Anyone may file -- the member, a supervisor, a "
            "colleague, the system -- with severity and the duty or "
            "incident concerned. Triage is a second pair of eyes. "
            "Mitigations are owned and dated, close done only with "
            "evidence, and the report closes only when none stand "
            "open and the outcome is stated."
        ),
        "command": (
            "welfare report-file DRV1 --source self --severity high "
            "--on 2022-12-24 --description 'Third early after two nights'"
        ),
    },
    "supporting_after_an_incident": {
        "title": "Supporting a member after an incident or SPAD",
        "guidance": (
            "Open a support case naming the event and a coordinator; "
            "schedule welfare checks against it; record the phased "
            "return with its date and length. The case is the human "
            "response and stays separate from the investigation."
        ),
        "command": (
            "welfare case-open DRV1 --trigger incident --incident 12 "
            "--on 2022-12-24 --coordinator pat"
        ),
    },
    "proving_competence": {
        "title": "Proving competence and knowledge currency",
        "guidance": (
            "An assessment records that someone watched the member "
            "work -- route, traction, safety, rules, first aid -- "
            "with result, score against the pass mark, and the date "
            "the judgement holds until. Currency reads the latest "
            "assessment, the certificate behind it, and when the "
            "route or traction type was last actually worked."
        ),
        "command": (
            "welfare assess DRV1 --kind route --subject ALP-CRD "
            "--on 2022-12-01 --valid-days 365 --assessor pat "
            "--result competent --score 88"
        ),
    },
    "watching_medical_fitness": {
        "title": "Watching medical fitness expiry",
        "guidance": (
            "The medical board states every member's medical "
            "certificate state -- missing, expired, expiring inside "
            "thirty, sixty or ninety days, current -- and whether a "
            "medical review check is already scheduled, so a lapse "
            "is found in the office, not at sign-on."
        ),
        "command": "welfare medical --on 2022-12-24",
    },
    "the_period_digest": {
        "title": "The period digest and attention list",
        "guidance": (
            "One page for the window: risk bands, rest breaches, "
            "reports by status, severity and source, overdue "
            "mitigations and checks, open support cases, medical "
            "counts, reassessments due, and an attention list worst "
            "first. The trend chunks the window into weeks."
        ),
        "command": ("welfare digest --from 2022-12-21 --to 2022-12-27 --on 2022-12-27"),
    },
}

GLOSSARY: dict[str, values.Report] = {
    "risk_band": {
        "term": "risk band",
        "definition": (
            "Low below 20 points, moderate from 20, high from 35, "
            "severe from 50; the same floors the roster fatigue "
            "report uses."
        ),
    },
    "actual_hours": {
        "term": "actual hours",
        "definition": (
            "Rostered duty length moved by the live final-arrival "
            "delay where one exists; basis is stated per duty."
        ),
    },
    "overrun": {
        "term": "overrun",
        "definition": (
            "Minutes a duty finished beyond its rostered end, eating into the rest that follows."
        ),
    },
    "quick_return": {
        "term": "quick return",
        "definition": ("Back on duty within sixteen hours of a night finish, legal rest or not."),
    },
    "backward_rotation": {
        "term": "backward rotation",
        "definition": (
            "A start time jumping earlier by two hours or more from "
            "the previous duty, against the body clock."
        ),
    },
    "near_miss_rest": {
        "term": "near-miss rest",
        "definition": (
            "A compliant rest within sixty minutes of the minimum in "
            "force; one late train from a breach."
        ),
    },
    "mitigation": {
        "term": "mitigation",
        "definition": (
            "An owned, dated step against a fatigue report -- rest "
            "day, swap, shortened duty, referral -- closed done only "
            "with evidence."
        ),
    },
    "welfare_check": {
        "term": "welfare check",
        "definition": (
            "A scheduled conversation with a stated outcome: fit, "
            "fit with adjustments, temporarily unfit, or referred; "
            "missed checks stay visible as missed."
        ),
    },
    "support_case": {
        "term": "support case",
        "definition": (
            "The human response after an incident, SPAD, assault or "
            "worse: coordinator, checks and phased return, separate "
            "from the investigation."
        ),
    },
    "phased_return": {
        "term": "phased return",
        "definition": (
            "A return to work over a stated number of days, usually "
            "on restricted duties, recorded on the support case."
        ),
    },
    "competence_assessment": {
        "term": "competence assessment",
        "definition": (
            "An observed judgement of route, traction, safety, rules "
            "or first-aid competence, valid until a stated date; a "
            "newer live row supersedes the older."
        ),
    },
    "currency": {
        "term": "currency",
        "definition": (
            "Assessment, certificate and last-worked date read "
            "together; knowledge unused beyond the stale threshold "
            "is flagged even inside its validity window."
        ),
    },
    "not_yet_competent": {
        "term": "not yet competent",
        "definition": (
            "An assessment result below the pass mark, carrying its "
            "reassessment deadline in the validity window."
        ),
    },
}


def _standards() -> dict[str, values.Report]:
    """Fatigue and welfare limits read back from the domain constants."""
    defaults = duty_rules.DEFAULT_RULES
    return {
        "risk_bands": {
            "standard": "fatigue risk bands",
            "value": ", ".join(fatigue_risk.RISK_BANDS),
            "unit": "bands",
            "note": "moderate from 20 points, high 35, severe 50",
        },
        "early_start": {
            "standard": "early start window",
            "value": (
                f"{fatigue_risk.EARLY_START_FROM_MIN // 60:02d}:00-"
                f"{fatigue_risk.EARLY_START_BEFORE_MIN // 60:02d}:00"
            ),
            "unit": "clock",
            "note": "starts in this window score as earlies",
        },
        "long_duty": {
            "standard": "long duty threshold",
            "value": fatigue_risk.LONG_DUTY_MIN,
            "unit": "minutes",
            "note": "actual duties beyond this score as long",
        },
        "quick_return": {
            "standard": "quick return threshold",
            "value": fatigue_risk.QUICK_RETURN_MIN,
            "unit": "minutes",
            "note": "rest after a night below this is a quick return",
        },
        "minimum_rest": {
            "standard": "default minimum rest",
            "value": defaults.min_rest_min,
            "unit": "minutes",
            "note": "a roster period covering the duty may tighten it",
        },
        "weekly_rest_target": {
            "standard": "weekly long-rest target",
            "value": fatigue_patterns.WEEKLY_REST_TARGET_MIN,
            "unit": "minutes",
            "note": "a week whose longest break falls short is named",
        },
        "report_severities": {
            "standard": "fatigue report severities",
            "value": ", ".join(fatigue_reports.REPORT_SEVERITIES),
            "unit": "codes",
            "note": "high and critical untriaged reports demand attention",
        },
        "mitigation_kinds": {
            "standard": "mitigation kinds",
            "value": ", ".join(fatigue_reports.MITIGATION_KINDS),
            "unit": "codes",
            "note": "the closed vocabulary mitigations accept",
        },
        "check_kinds": {
            "standard": "welfare check kinds",
            "value": ", ".join(crew_welfare.CHECK_KINDS),
            "unit": "codes",
            "note": "outcomes: " + ", ".join(crew_welfare.CHECK_OUTCOMES),
        },
        "pass_mark": {
            "standard": "competence pass mark",
            "value": competence.PASS_MARK_PERCENT,
            "unit": "percent",
            "note": "a competent result with a score must reach it",
        },
        "knowledge_stale": {
            "standard": "route and traction stale threshold",
            "value": competence.ROUTE_STALE_DAYS,
            "unit": "days",
            "note": "unused knowledge beyond this is flagged stale",
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())

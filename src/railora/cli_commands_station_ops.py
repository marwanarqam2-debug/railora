"""Station-operations command dispatch: staffing to scorecards."""

from __future__ import annotations

import argparse
from typing import TypedDict

import railora.station_care as station_care
import railora.station_cleaning as station_cleaning
import railora.station_crowd as station_crowd
import railora.station_digest as station_digest
import railora.station_dispatch as station_dispatch
import railora.station_evacuation as station_evacuation
import railora.station_gateline as station_gateline
import railora.station_handbook as station_handbook
import railora.station_information as station_information
import railora.station_readiness as station_readiness
import railora.station_scorecard as station_scorecard
import railora.station_snapshot as station_snapshot
import railora.station_staffing as station_staffing
from railora.cli_handlers import (
    Handler,
    call,
    clock_or_none,
    dated_report,
    dicts,
    listed_kwargs,
    presented,
    range_report,
    transitions,
)
from railora.values import parse_clock


def _dispatch_transition(a: argparse.Namespace, s: object, status: str) -> object:
    return station_dispatch.transition_dispatch(
        s,  # type: ignore[arg-type]
        a.actor,
        a.reference,
        status,
        at_min=clock_or_none(getattr(a, "at", None), field="at"),
        reason=getattr(a, "reason", "") or "",
    ).to_dict()


def _case_transition(a: argparse.Namespace, s: object, status: str) -> object:
    """One case transition; reunion and escalation carry their evidence."""
    return station_care.transition_case(
        s,  # type: ignore[arg-type]
        a.actor,
        a.reference,
        status,
        found_min=clock_or_none(getattr(a, "found_at", None), field="found-at"),
        reunited_with=getattr(a, "reunited_with", "") or "",
        reason=getattr(a, "reason", "") or "",
        safeguarding_referral=a.safeguarding_referral,
    ).to_dict()


class _WindowKwargs(TypedDict):
    starts_min: int
    ends_min: int


def _window(a: argparse.Namespace) -> _WindowKwargs:
    """The --from-time/--to-time pair as domain keywords, parsed once."""
    return {
        "starts_min": parse_clock(a.starts, field="from-time"),
        "ends_min": parse_clock(a.ends, field="to-time"),
    }


STATION_OPS_COMMANDS: dict[str, Handler] = {
    "ops-shift-plan": lambda a, s: station_staffing.plan_shift(
        s,
        a.actor,
        a.station,
        a.crew,
        duty=a.duty,
        shift_date=a.date,
        **_window(a),
        required_cert=a.required_cert,
        note=a.note or "",
    ).to_dict(),
    "ops-shift-list": listed_kwargs(
        station_staffing.list_shifts,
        station_code="station",
        crew_code="crew",
        shift_date="date",
        status=None,
        duty=None,
    ),
    "ops-shift-show": presented(station_staffing.get_shift, "reference"),
    "ops-coverage": call(station_staffing.station_day_coverage, "station", "date"),
    "ops-staffing-report": range_report(station_staffing.staffing_report),
    "ops-dispatch-plan": presented(
        station_dispatch.plan_dispatch,
        "actor",
        "station",
        "service",
        "date",
        platform=None,
        dispatcher_code="dispatcher",
    ),
    "ops-dispatch-checklist": presented(
        station_dispatch.record_checklist,
        "actor",
        "reference",
        doors_checked=None,
        platform_clear=None,
        signal_observed=None,
    ),
    "ops-dispatch-show": presented(station_dispatch.get_dispatch, "reference"),
    "ops-dispatch-list": listed_kwargs(
        station_dispatch.list_dispatches,
        station_code="station",
        status=None,
        service_date="date",
    ),
    "ops-dispatch-report": range_report(station_dispatch.dispatch_report),
    "ops-crowd-count": lambda a, s: station_crowd.record_count(
        s,
        a.actor,
        a.station,
        area=a.area,
        counted_on=a.date,
        counted_min=parse_clock(a.at, field="at"),
        headcount=a.headcount,
        capacity=a.capacity,
        source=a.source or "manual",
        platform=a.platform,
        disruption_reference=a.disruption,
    ).to_dict(),
    "ops-crowd-counts": listed_kwargs(
        station_crowd.list_counts, station_code="station", counted_on="date", area=None
    ),
    "ops-crowd-control-plan": lambda a, s: station_crowd.plan_control(
        s,
        a.actor,
        a.station,
        kind=a.kind,
        area=a.area,
        starts_on=a.date,
        **_window(a),
        reason=a.reason,
        disruption_reference=a.disruption,
        assistance_note=a.assistance_note or "",
    ).to_dict(),
    "ops-crowd-control-show": presented(station_crowd.get_control, "reference"),
    "ops-crowd-control-lift": lambda a, s: station_crowd.transition_control(
        s, a.actor, a.reference, "lifted", at_min=parse_clock(a.at, field="at")
    ).to_dict(),
    "ops-crowd-controls": listed_kwargs(
        station_crowd.list_controls,
        station_code="station",
        status=None,
        starts_on="date",
    ),
    "ops-crowd-report": range_report(station_crowd.crowd_report),
    "ops-drill-schedule": lambda a, s: station_evacuation.schedule_drill(
        s,
        a.actor,
        a.station,
        scheduled_on=a.date,
        muster_point=a.muster_point,
        kind=a.kind or "drill",
        participants=a.participants or 0,
    ).to_dict(),
    "ops-drill-complete": lambda a, s: station_evacuation.complete_drill(
        s,
        a.actor,
        a.reference,
        participants=a.participants,
        evacuated=a.evacuated,
        duration_min=a.duration_min,
        outcome=a.outcome,
        findings=a.findings or "",
    ).to_dict(),
    "ops-drill-show": presented(station_evacuation.get_drill, "reference"),
    "ops-drill-cancel": presented(
        station_evacuation.cancel_drill, "actor", "reference"
    ),
    "ops-drills": listed_kwargs(
        station_evacuation.list_drills, station_code="station", status=None, kind=None
    ),
    "ops-drills-due": dated_report(station_evacuation.drills_due),
    "ops-case-report": lambda a, s: station_care.report_case(
        s,
        a.actor,
        a.station,
        kind=a.kind,
        reported_on=a.date,
        reported_min=parse_clock(a.at, field="at"),
        description=a.description,
        last_seen=a.last_seen or "",
        age_band=a.age_band or "",
        assistance_reference=a.assistance,
        lost_property_reference=a.lost_property,
    ).to_dict(),
    "ops-case-show": presented(station_care.get_case, "reference"),
    "ops-cases": listed_kwargs(
        station_care.list_cases, station_code="station", status=None, kind=None
    ),
    "ops-cases-open": lambda a, s: dicts(station_care.open_cases(s, a.station)),
    "ops-care-report": range_report(station_care.care_report),
    "ops-cleaning-record": lambda a, s: station_cleaning.record_cleaning(
        s,
        a.actor,
        a.station,
        area=a.area,
        score=a.score,
        inspector=a.inspector,
        inspected_on=a.date,
        facility_code=a.facility,
        retail_unit_code=a.retail_unit,
        defects=a.defects or "",
        remedial_days=a.remedial_days,
    ).to_dict(),
    "ops-cleaning-remedial-done": presented(
        station_cleaning.complete_remedial, "actor", "reference", done_on="on_date"
    ),
    "ops-cleaning-show": presented(station_cleaning.get_cleaning, "reference"),
    "ops-cleaning-list": listed_kwargs(
        station_cleaning.list_cleaning,
        station_code="station",
        area=None,
        remedial_status=None,
    ),
    "ops-cleaning-report": range_report(station_cleaning.cleaning_report),
    "ops-gateline-count": lambda a, s: station_gateline.record_gateline_count(
        s,
        a.actor,
        a.station,
        a.gate,
        counted_on=a.date,
        **_window(a),
        entries=a.entries,
        exits=a.exits,
        rejected=a.rejected,
    ).to_dict(),
    "ops-gateline-counts": listed_kwargs(
        station_gateline.list_gateline_counts,
        station_code="station",
        counted_on="date",
        gate_code="gate",
    ),
    "ops-gate-failure": lambda a, s: station_gateline.report_failure(
        s,
        a.actor,
        a.station,
        a.gate,
        kind=a.kind,
        failed_on=a.date,
        failed_min=parse_clock(a.at, field="at"),
        passengers_affected=a.passengers_affected,
        manual_gate_opened=a.manual_gate_opened,
        validator_fault_reference=a.validator_fault,
        inspection_shift_reference=a.inspection_shift,
    ).to_dict(),
    "ops-gate-repair": lambda a, s: station_gateline.repair_failure(
        s,
        a.actor,
        a.reference,
        repaired_min=parse_clock(a.at, field="at"),
        note=a.note or "",
    ).to_dict(),
    "ops-gate-failure-show": presented(station_gateline.get_failure, "reference"),
    "ops-gate-failures": listed_kwargs(
        station_gateline.list_failures, station_code="station", status=None, kind=None
    ),
    "ops-gateline-report": range_report(station_gateline.gateline_report),
    "ops-info-check": lambda a, s: station_information.record_information_check(
        s,
        a.actor,
        a.station,
        channel=a.channel,
        checked_on=a.date,
        checked_min=parse_clock(a.at, field="at"),
        subject=a.subject,
        accurate=not a.inaccurate,
        platform=a.platform,
        discrepancy=a.discrepancy or "",
        corrected_min=clock_or_none(a.corrected_at, field="corrected-at"),
    ).to_dict(),
    "ops-info-correct": lambda a, s: station_information.correct_information(
        s, a.actor, a.reference, corrected_min=parse_clock(a.at, field="at")
    ).to_dict(),
    "ops-info-show": presented(station_information.get_information_check, "reference"),
    "ops-info-checks": listed_kwargs(
        station_information.list_information_checks,
        station_code="station",
        channel=None,
        checked_on="date",
    ),
    "ops-info-report": range_report(station_information.information_report),
    "ops-scorecard": call(
        station_scorecard.station_scorecard, "station", "from_date", "to_date"
    ),
    "ops-scorecards": range_report(station_scorecard.scorecard_report),
    "ops-digest": call(station_digest.station_day_digest, "station", "on_date"),
    "ops-snapshot": call(station_snapshot.station_ops_snapshot, "station"),
    "ops-readiness": call(station_readiness.station_readiness, "on_date"),
    "ops-handbook": lambda _a, _s: station_handbook.handbook_index(),
    "ops-handbook-show": lambda a, _s: station_handbook.get_topic(a.code).to_dict(),
    "ops-handbook-search": lambda a, _s: dicts(station_handbook.search_topics(a.word)),
    "ops-handbook-register": lambda a, _s: dicts(
        station_handbook.topics_for_register(a.register)
    ),
}

STATION_OPS_COMMANDS.update(
    transitions(
        lambda a, s, status: station_staffing.transition_shift(
            s, a.actor, a.reference, status
        ).to_dict(),
        (
            ("ops-shift-activate", "active"),
            ("ops-shift-complete", "completed"),
            ("ops-shift-cancel", "cancelled"),
            ("ops-shift-absent", "absent"),
        ),
    )
)
STATION_OPS_COMMANDS.update(
    transitions(
        lambda a, s, status: station_crowd.transition_control(
            s, a.actor, a.reference, status
        ).to_dict(),
        (
            ("ops-crowd-control-activate", "active"),
            ("ops-crowd-control-cancel", "cancelled"),
        ),
    )
)
STATION_OPS_COMMANDS.update(
    transitions(
        _case_transition,
        (
            ("ops-case-searching", "searching"),
            ("ops-case-close", "closed"),
            ("ops-case-reunited", "reunited"),
            ("ops-case-escalate", "escalated"),
        ),
    )
)
STATION_OPS_COMMANDS.update(
    transitions(
        _dispatch_transition,
        (
            ("ops-dispatch-ready", "ready"),
            ("ops-dispatch-held", "held"),
            ("ops-dispatch-departed", "dispatched"),
            ("ops-dispatch-cancel", "cancelled"),
        ),
    )
)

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
    clock_or_none,
    dated_report,
    dicts,
    listed,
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
    "ops-shift-list": listed(
        lambda a, s: station_staffing.list_shifts(
            s,
            station_code=a.station,
            crew_code=a.crew,
            shift_date=a.date,
            status=a.status,
            duty=a.duty,
        )
    ),
    "ops-shift-show": lambda a, s: station_staffing.get_shift(s, a.reference).to_dict(),
    "ops-coverage": lambda a, s: station_staffing.station_day_coverage(s, a.station, a.date),
    "ops-staffing-report": range_report(station_staffing.staffing_report),
    "ops-dispatch-plan": lambda a, s: station_dispatch.plan_dispatch(
        s,
        a.actor,
        a.station,
        a.service,
        a.date,
        platform=a.platform,
        dispatcher_code=a.dispatcher,
    ).to_dict(),
    "ops-dispatch-checklist": lambda a, s: station_dispatch.record_checklist(
        s,
        a.actor,
        a.reference,
        doors_checked=a.doors_checked,
        platform_clear=a.platform_clear,
        signal_observed=a.signal_observed,
    ).to_dict(),
    "ops-dispatch-show": lambda a, s: station_dispatch.get_dispatch(s, a.reference).to_dict(),
    "ops-dispatch-list": listed(
        lambda a, s: station_dispatch.list_dispatches(
            s, station_code=a.station, status=a.status, service_date=a.date
        )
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
    "ops-crowd-counts": listed(
        lambda a, s: station_crowd.list_counts(
            s, station_code=a.station, counted_on=a.date, area=a.area
        )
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
    "ops-crowd-control-show": lambda a, s: station_crowd.get_control(s, a.reference).to_dict(),
    "ops-crowd-control-lift": lambda a, s: station_crowd.transition_control(
        s, a.actor, a.reference, "lifted", at_min=parse_clock(a.at, field="at")
    ).to_dict(),
    "ops-crowd-controls": listed(
        lambda a, s: station_crowd.list_controls(
            s, station_code=a.station, status=a.status, starts_on=a.date
        )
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
    "ops-drill-show": lambda a, s: station_evacuation.get_drill(s, a.reference).to_dict(),
    "ops-drill-cancel": lambda a, s: station_evacuation.cancel_drill(
        s, a.actor, a.reference
    ).to_dict(),
    "ops-drills": listed(
        lambda a, s: station_evacuation.list_drills(
            s, station_code=a.station, status=a.status, kind=a.kind
        )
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
    "ops-case-show": lambda a, s: station_care.get_case(s, a.reference).to_dict(),
    "ops-cases": listed(
        lambda a, s: station_care.list_cases(
            s, station_code=a.station, status=a.status, kind=a.kind
        )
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
    "ops-cleaning-remedial-done": lambda a, s: station_cleaning.complete_remedial(
        s, a.actor, a.reference, done_on=a.on_date
    ).to_dict(),
    "ops-cleaning-show": lambda a, s: station_cleaning.get_cleaning(s, a.reference).to_dict(),
    "ops-cleaning-list": listed(
        lambda a, s: station_cleaning.list_cleaning(
            s, station_code=a.station, area=a.area, remedial_status=a.remedial_status
        )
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
    "ops-gateline-counts": listed(
        lambda a, s: station_gateline.list_gateline_counts(
            s, station_code=a.station, counted_on=a.date, gate_code=a.gate
        )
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
    "ops-gate-failure-show": lambda a, s: station_gateline.get_failure(s, a.reference).to_dict(),
    "ops-gate-failures": listed(
        lambda a, s: station_gateline.list_failures(
            s, station_code=a.station, status=a.status, kind=a.kind
        )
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
    "ops-info-show": lambda a, s: station_information.get_information_check(
        s, a.reference
    ).to_dict(),
    "ops-info-checks": listed(
        lambda a, s: station_information.list_information_checks(
            s, station_code=a.station, channel=a.channel, checked_on=a.date
        )
    ),
    "ops-info-report": range_report(station_information.information_report),
    "ops-scorecard": lambda a, s: station_scorecard.station_scorecard(
        s, a.station, a.from_date, a.to_date
    ),
    "ops-scorecards": range_report(station_scorecard.scorecard_report),
    "ops-digest": lambda a, s: station_digest.station_day_digest(s, a.station, a.on_date),
    "ops-snapshot": lambda a, s: station_snapshot.station_ops_snapshot(s, a.station),
    "ops-readiness": lambda a, s: station_readiness.station_readiness(s, a.on_date),
    "ops-handbook": lambda _a, _s: station_handbook.handbook_index(),
    "ops-handbook-show": lambda a, _s: station_handbook.get_topic(a.code).to_dict(),
    "ops-handbook-search": lambda a, _s: dicts(station_handbook.search_topics(a.word)),
    "ops-handbook-register": lambda a, _s: dicts(station_handbook.topics_for_register(a.register)),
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
        (("ops-crowd-control-activate", "active"), ("ops-crowd-control-cancel", "cancelled")),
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

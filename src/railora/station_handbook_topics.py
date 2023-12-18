"""Handbook topic data: the procedures, stated once.

Split from :mod:`railora.station_handbook` at the data seam: this
module is the text a duty manager reads, the handbook module is the
lookup over it. Thresholds stated here match the domain code that
enforces them.
"""

from __future__ import annotations

from railora.station_handbook_topic import HandbookTopic

OPERATIONS_TOPICS: tuple[HandbookTopic, ...] = (
    HandbookTopic(
        code="staffing-minimum",
        title="Minimum station staffing",
        register="station_shifts",
        summary="A staffed station-day needs a duty manager, platform "
        "staff and gateline staff as a minimum; coverage reports name "
        "any of the three still missing.",
        steps=(
            "Roster the duty manager first; they own every other decision that day",
            "Add platform staff for every departure bank, not just the peak",
            "Add gateline staff before the first arrival surge",
            "Check coverage for unstaffed gaps inside the staffed span",
            "Record absence as absent, never delete the shift",
        ),
        escalation="A day missing a minimum duty escalates to the area "
        "manager before the first departure, not after it.",
    ),
    HandbookTopic(
        code="staffing-qualification",
        title="Qualification and certificate currency",
        register="station_shifts",
        summary="Duty managers and dispatchers must be qualified for the "
        "station they work; a duty naming a certificate needs that "
        "certificate live on the shift date.",
        steps=(
            "Check station qualification before rostering safety-critical duties",
            "Name the required certificate on the shift when the duty needs one",
            "Renew certificates before expiry; renewal extends from expiry",
            "Never roster around a lapsed certificate with a note",
        ),
        escalation="An unqualified safety-critical roster is refused by "
        "the register; escalate the gap, do not work around it.",
    ),
    HandbookTopic(
        code="dispatch-procedure",
        title="Platform dispatch procedure",
        register="platform_dispatches",
        summary="Doors checked, platform clear, signal observed -- in "
        "that order, every departure, before the train is called ready.",
        steps=(
            "Confirm the service, platform and booked departure match the board",
            "Check doors are closed and interlocked along the whole train",
            "Check the platform edge is clear, especially the dispatch corridor",
            "Observe the signal aspect for this departure, not the previous one",
            "Call ready with the minute; dispatch only after ready",
        ),
        escalation="Any doubt holds the train with a stated reason; a "
        "held train is re-checked and re-readied before it leaves.",
    ),
    HandbookTopic(
        code="dispatch-hold",
        title="Holding a train at the platform",
        register="platform_dispatches",
        summary="A hold is a safety decision with a reason attached, "
        "never a silent delay absorbed into the timetable.",
        steps=(
            "State the reason in plain words a passenger could be told",
            "Tell the signaller and control before the booked departure",
            "Announce the hold and the next update time",
            "Re-run the checklist before calling ready again",
        ),
        escalation="Holds over ten minutes escalate to control for a "
        "service decision: skip stops, swap stock or cancel.",
    ),
    HandbookTopic(
        code="crowd-counting",
        title="Counting crowds against capacity",
        register="crowd_counts",
        summary="Headcounts are judged against stated area capacity: "
        "normal below sixty percent, busy to eighty-five, crowded to "
        "capacity, critical above it.",
        steps=(
            "Count the same areas at the same minutes each peak",
            "State capacity honestly; a flattering capacity hides risk",
            "Record the source: manual, sensor, gateline or CCTV estimate",
            "Link the disruption when disruption is the cause",
        ),
        escalation="A critical count starts a control and a control-room "
        "call in the same minute, not at the end of the peak.",
    ),
    HandbookTopic(
        code="crowd-controls",
        title="Queues, one-way flows and holding",
        register="crowd_controls",
        summary="Controls shape how a crowd moves; two live controls "
        "never claim one area, because contradictory instructions are "
        "worse than none.",
        steps=(
            "Choose the least restrictive control that restores flow",
            "Protect the step-free route and state it in the assistance note",
            "Staff both ends of a one-way system before activating it",
            "Lift the control as soon as counts allow, and record the minute",
        ),
        escalation="Entry metering or platform closure escalates to the "
        "duty manager and control before activation.",
    ),
    HandbookTopic(
        code="evacuation-drill",
        title="Evacuation drills and muster",
        register="evacuation_drills",
        summary="A drill passes only when everyone who took part is "
        "accounted for at the muster point; drills repeat every six "
        "months and overdue stations are named.",
        steps=(
            "Brief marshals on exits, sweep areas and the muster point",
            "Start the clock at the alarm, not at the first movement",
            "Sweep toilets, waiting rooms and the subway last",
            "Count at muster against the participant list, by name where possible",
            "Record findings for every failure, however small",
        ),
        escalation="Anyone unaccounted for stops the drill being a pass "
        "and starts a search; real evacuations use the same register.",
    ),
    HandbookTopic(
        code="lost-child",
        title="Lost child protocol",
        register="vulnerable_cases",
        summary="Report, search, reunite -- with the clock running from "
        "the report and the reunion naming who the child was handed to.",
        steps=(
            "Take description, clothing and where last seen immediately",
            "Alert gateline and platform staff before searching back rooms",
            "Hold departing trains only on duty-manager authority",
            "Check toilets, waiting rooms and retail units systematically",
            "Verify identity before reunion and record who received the child",
        ),
        escalation="Not found within fifteen minutes escalates to the "
        "duty manager and police liaison, with a safeguarding referral.",
    ),
    HandbookTopic(
        code="vulnerable-adult",
        title="Vulnerable adult protocol",
        register="vulnerable_cases",
        summary="The same clock as a lost child, with dignity first: "
        "description is operational, never a medical record.",
        steps=(
            "Move to a quiet, staffed area away from the crowd",
            "Ask who they would like contacted before contacting anyone",
            "Link any assistance booking so help arrives joined up",
            "Record a safeguarding referral as a flag, detail stays with the safeguarding team",
        ),
        escalation="Any sign of exploitation or immediate risk escalates "
        "at once, whatever the search state.",
    ),
    HandbookTopic(
        code="cleaning-presentation",
        title="Cleaning and presentation inspections",
        register="cleaning_inspections",
        summary="Areas score nought to one hundred; under seventy names "
        "its defects and opens a remedial with a due date.",
        steps=(
            "Inspect toilets and waiting rooms at the busiest hour, not after cleaning",
            "Score what a passenger sees, not what the roster promised",
            "Name defects specifically enough for a cleaner to act on",
            "Close remedials only after re-inspection",
        ),
        escalation="Two consecutive poor scores for one area escalate to "
        "the cleaning contract manager with the inspection history.",
    ),
    HandbookTopic(
        code="gateline-throughput",
        title="Gateline throughput and rejection",
        register="gateline_counts",
        summary="Entries, exits and rejections per gate over a stated "
        "window; throughput and rejection rate are derived, and "
        "overlapping windows never double-count passengers.",
        steps=(
            "Count whole peak windows, not convenient quiet minutes",
            "Watch rejection rate: valid tickets rejected are a fault, not revenue",
            "Compare gates side by side to find the one drifting",
        ),
        escalation="Rejection above five percent escalates to revenue "
        "protection and the gate maintainer the same day.",
    ),
    HandbookTopic(
        code="gate-failure",
        title="Gate failures and crowd risk",
        register="gateline_failures",
        summary="A gate stuck shut with passengers affected and no "
        "manual gate opened is a crowd-safety event, flagged as such.",
        steps=(
            "Open a manual gate before diagnosing the fault",
            "Count passengers affected honestly, including those diverted",
            "Link the validator fault and inspection shift where they exist",
            "Record repair minute so downtime is evidence, not memory",
        ),
        escalation="Crowd-risk failures escalate to the duty manager "
        "immediately and stay in health warnings until repaired.",
    ),
    HandbookTopic(
        code="information-accuracy",
        title="Passenger information accuracy",
        register="information_checks",
        summary="What the PA and displays say is checked against what "
        "is true; an inaccuracy carries a wrong-for clock until corrected.",
        steps=(
            "Check boards against the working timetable, not the printed one",
            "Listen to one full announcement cycle each peak",
            "State the discrepancy exactly as a passenger experienced it",
            "Correct first, record second, but record the correction minute",
        ),
        escalation="An uncorrected inaccuracy at the next departure "
        "escalates to control; it is still lying to the next trainload.",
    ),
    HandbookTopic(
        code="scorecard-reading",
        title="Reading the station scorecard",
        register="station_scorecard",
        summary="Components are weighted and evidence-backed; a "
        "component with no evidence is unjudged, never perfect, and "
        "the judged weight is always stated.",
        steps=(
            "Read judged weight before the overall score",
            "Trace any component back to its register counts",
            "Compare stations only at similar judged weight",
            "Treat an unjudged component as a measurement gap to close",
        ),
        escalation="A poor overall, or judged weight under half, "
        "escalates to the area review with the component evidence.",
    ),
    HandbookTopic(
        code="disruption-station",
        title="Station working during disruption",
        register="crowd_controls",
        summary="Disruption moves the problem from trains to platforms; "
        "counts, controls, information and staffing answer together.",
        steps=(
            "Start crowd counts at declaration, not at first complaint",
            "Put controls in before platforms reach crowded",
            "Check information accuracy every service change",
            "Protect assistance bookings explicitly in every control note",
            "Lift controls in reverse order as services recover",
        ),
        escalation="Critical counts at two areas at once escalate to "
        "gold command for entry metering authority.",
    ),
    HandbookTopic(
        code="assistance-link",
        title="Assistance during crowd controls",
        register="vulnerable_cases",
        summary="A one-way system that strands a wheelchair user is a "
        "failed control, however well the crowd flows.",
        steps=(
            "State the step-free route in every control assistance note",
            "Staff the assistance point through the whole control window",
            "Link cases to assistance bookings instead of copying details",
            "Never meter entry in a way that separates a passenger from help",
        ),
        escalation="Any control that cannot keep step-free access "
        "escalates before activation for an alternative design.",
    ),
)

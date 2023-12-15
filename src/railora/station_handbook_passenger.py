"""Handbook topics, passenger-facing half: care to evidence.

Split from :mod:`railora.station_handbook_topics` at the seam
between running the station and looking after the people in it.
"""

from __future__ import annotations

from railora.station_handbook_topic import HandbookTopic

PASSENGER_TOPICS: tuple[HandbookTopic, ...] = (
    HandbookTopic(
        code="separated-group",
        title="Separated groups and reunions",
        register="vulnerable_cases",
        summary="A group split by a departing train is one case with "
        "one clock, however many people are waiting at each end.",
        steps=(
            "Fix one meeting point and tell both ends the same words",
            "Hold the group at the staffed point, not at the gate line",
            "Use the next stopping service, never an unstaffed connection",
            "Close only when the whole group is counted back together",
        ),
        escalation="A group containing an unaccompanied minor escalates "
        "under the lost-child clock, not the group clock.",
    ),
    HandbookTopic(
        code="real-evacuation",
        title="Real evacuations",
        register="evacuation_drills",
        summary="A real evacuation is recorded in the drill register "
        "with kind real, so the next drill clock and the findings "
        "come from the event that actually happened.",
        steps=(
            "Raise the alarm first and start the clock from it",
            "Marshals sweep their areas and report clear by name",
            "Count at muster before anyone re-enters for belongings",
            "Record findings while memory is fresh, including what worked",
        ),
        escalation="Anyone unaccounted for escalates to the emergency "
        "services immediately; re-entry waits for their authority.",
    ),
    HandbookTopic(
        code="manual-gate",
        title="Manual gate working",
        register="gateline_failures",
        summary="Opening a manual gate is the first response to a "
        "stuck-closed failure; it turns a crowd risk back into a queue.",
        steps=(
            "Open and staff the manual gate before fault-finding",
            "Check tickets visually without stopping the flow to argue",
            "Record that the manual gate was opened on the failure",
            "Close manual working only when the powered gate is proven",
        ),
        escalation="Manual working beyond one peak escalates for extra "
        "gateline staffing on the next roster.",
    ),
    HandbookTopic(
        code="help-point",
        title="Help points and posters",
        register="information_checks",
        summary="Help points and posters are information channels like "
        "the boards: checked, and wrong ones carry a wrong-for clock.",
        steps=(
            "Test each help point answers and can hear the platform",
            "Check poster dates against the current timetable change",
            "Remove out-of-date posters the day they expire",
            "Record the channel so repeat failures find their owner",
        ),
        escalation="A dead help point on an unstaffed platform "
        "escalates as a safety defect, not a presentation issue.",
    ),
    HandbookTopic(
        code="retail-presentation",
        title="Retail and facility presentation",
        register="cleaning_inspections",
        summary="Retail units and facilities are inspected by name, so "
        "a poor score lands on the unit that earned it.",
        steps=(
            "Inspect the unit frontage a passenger actually queues at",
            "Name the facility or retail code on the inspection",
            "Agree remedial dates with the tenant at inspection time",
            "Re-inspect before closing the remedial, every time",
        ),
        escalation="Repeat poor retail scores escalate to the retail "
        "manager with the dated inspection trail.",
    ),
    HandbookTopic(
        code="dispatch-degraded",
        title="Dispatch in degraded working",
        register="platform_dispatches",
        summary="Degraded working changes the signal picture, not the "
        "checklist: doors, platform and authority are still confirmed.",
        steps=(
            "Confirm what authority replaces the signal aspect",
            "Brief the driver and dispatcher on the same words",
            "Keep the checklist complete before calling ready",
            "Record holds with the degraded reason stated plainly",
        ),
        escalation="Any disagreement about authority holds the train "
        "and escalates to the signaller before movement.",
    ),
    HandbookTopic(
        code="crowd-sensors",
        title="Crowd count sources",
        register="crowd_counts",
        summary="Manual, sensor, gateline and CCTV counts are all "
        "valid; the source is recorded so unlike counts are never "
        "averaged into false confidence.",
        steps=(
            "Prefer the source that counts people, not tickets",
            "Calibrate sensors against a manual count each season",
            "Flag estimates as estimates in the source field",
            "Investigate sources that disagree at critical level",
        ),
        escalation="A sensor reading critical while staff see normal "
        "escalates for a manual count before controls are lifted.",
    ),
    HandbookTopic(
        code="scorecard-evidence",
        title="Scorecard evidence and gaming",
        register="station_scorecard",
        summary="Every component shows its evidence count, so a score "
        "built on one quiet inspection reads differently from one "
        "built on a season of counts.",
        steps=(
            "Check evidence counts before celebrating a component",
            "Never create records to feed the scorecard",
            "Spread inspections and counts across the whole period",
            "Report unjudged components as gaps, not as passes",
        ),
        escalation="Suspected record-gaming escalates to the area "
        "manager; the audit trail shows who wrote what, when.",
    ),
    HandbookTopic(
        code="readiness-bands",
        title="Readiness bands and the morning page",
        register="station_digest",
        summary="Ready, watch, strained, critical: bands count "
        "attention items, so a station cannot average its way out of "
        "a held train and a critical concourse.",
        steps=(
            "Read the worst station first, whatever its size",
            "Clear watch items before they become strained",
            "Name an owner for every critical station by name",
            "Re-read readiness after the peak, not just before it",
        ),
        escalation="Two critical stations at once escalate to the area "
        "manager for staff to be moved between stations.",
    ),
    HandbookTopic(
        code="snapshot-handover",
        title="Snapshot handover between operators",
        register="station_snapshot",
        summary="A snapshot carries counts, open work and the handbook "
        "topics governing each register, so handover includes the "
        "instructions, not just the numbers.",
        steps=(
            "Snapshot at handover, scoped to the station handed over",
            "Walk open work register by register with the relief",
            "Point at the handbook topic for anything disputed",
            "Never hand over a critical crowd count by word of mouth",
        ),
        escalation="Open work nobody accepts at handover escalates to "
        "the duty manager before the outgoing shift leaves.",
    ),
    HandbookTopic(
        code="digest-attention",
        title="The digest attention list",
        register="station_digest",
        summary="Attention items are ordered as a manager acts: "
        "staffing, held trains, crowds, cases, gates, information, "
        "drills -- worst evidence first, each with its numbers.",
        steps=(
            "Work the list top-down unless safety says otherwise",
            "Clear staffing gaps before chasing presentation scores",
            "Re-run the digest after each clearance to see what remains",
            "Treat an empty attention list as ready, and say so",
        ),
        escalation="An attention list growing through the peak "
        "escalates even if no single item is critical alone.",
    ),
    HandbookTopic(
        code="register-evidence",
        title="Registers as evidence",
        register="station_snapshot",
        summary="Every register is append-and-transition: records are "
        "cancelled, lifted, repaired or closed, never deleted, so "
        "the day can be reconstructed afterwards.",
        steps=(
            "Cancel with a status, never by removing the record",
            "State reasons where the register asks for them",
            "Let audit rows carry who did what, in the same transaction",
            "Correct mistakes with a new record that references the old",
        ),
        escalation="Any request to delete register history escalates "
        "to the area manager; the answer is recorded too.",
    ),
)

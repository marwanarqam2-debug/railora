"""Operator handbook for crossings and lineside safety.

The workflows in this domain only work if the person at the
crossing knows which one to reach for. This handbook is the short
version that travels with the tool: what to do when barriers fail,
when fog closes in on a passive crossing, when trespass clusters
at one gap in the fence, when a risk assessment lands high, and
when engineering work is about to possess the section. Each entry
names the command that records the action, because guidance that
does not end in a record is folklore. Entries are data, served by
topic, so the same text can be printed for a cabin wall or read
by automation building a briefing.
"""

from __future__ import annotations

from railora import values
from railora.crossing_handbook_topics import EXTRA_TOPICS
from railora.errors import ValidationError

HANDBOOK: dict[str, values.Report] = {
    "barrier_failure": {
        "title": "Barriers, lights or bells have failed",
        "guidance": (
            "Treat the crossing as unprotected until an attendant is "
            "posted or temporary lights are working. Record the "
            "failure with the degraded working that covers the road; "
            "the crossing degrades itself in the register. Trains "
            "are cautioned over the crossing until the failure is "
            "cleared, and normal working is restored explicitly -- "
            "clearing the event alone does not restore it."
        ),
        "commands": [
            "crossing event-record CODE --kind barrier_failure",
            "crossing event-clear REFERENCE",
            "crossing restore CODE",
        ],
    },
    "fog": {
        "title": "Fog, snow or driving rain on a passive crossing",
        "guidance": (
            "Effective sighting is the lesser of the register figure "
            "and the visibility of the day. Below half the required "
            "sighting the crossing is blind for practical purposes: "
            "post an attendant at busy crossings, consider a "
            "temporary speed restriction, and record the weather "
            "reading so the blind day is counted in the history "
            "that justifies barriers."
        ),
        "commands": [
            "crossing-context weather-watch --on DATE",
            "crossing-context weather-history CODE --from DATE --to DATE",
        ],
    },
    "misuse": {
        "title": "Road users zigzagging or ignoring the lights",
        "guidance": (
            "Record every misuse, however minor it looked; the "
            "assessment history and the enforcement case are built "
            "from those records. Near misses are major by floor, "
            "collisions critical. Link the incident where delay "
            "followed, so attribution and safety read one record."
        ),
        "commands": [
            "crossing event-record CODE --kind misuse",
            "crossing-analytics misuse-profile --from DATE --to DATE",
        ],
    },
    "high_risk": {
        "title": "An assessment lands high or intolerable",
        "guidance": (
            "A high band without a live proposal is an audit "
            "finding. Propose closure, upgrade or grade separation "
            "with cost and annual benefit stated in money; payback "
            "is derived, a second person decides, and completing "
            "the proposal applies it to the register. Preview the "
            "score with barriers or cleared sighting before "
            "committing to either."
        ),
        "commands": [
            "crossing assess-preview CODE --protection barriers",
            "crossing propose CODE --kind upgrade",
            "crossing proposal-decide REFERENCE --decision approved",
        ],
    },
    "trespass": {
        "title": "Trespass clustering at one place",
        "guidance": (
            "Report each incursion at its measured position. "
            "Hotspots bucket reports along the section with near "
            "misses weighted treble; a weighted five is where "
            "fencing money goes first. Inspect the fencing there, "
            "record the defects, and let the remedial clock run "
            "until the gap is closed."
        ),
        "commands": [
            "crossing trespass-report --kind trespass",
            "crossing trespass-hotspots --from DATE --to DATE",
            "crossing lineside-inspect --kind fencing",
        ],
    },
    "vegetation": {
        "title": "Vegetation taking the sighting triangle",
        "guidance": (
            "Growth above knee height inside the triangle is an "
            "obstruction. A vegetation inspection that finds "
            "sighting obstructed names the crossing it blinds and "
            "carries remedial work due by condition grade; past "
            "that date it is a critical audit finding, not a "
            "gardening note."
        ),
        "commands": [
            "crossing lineside-inspect --kind vegetation --sighting-obstructed",
            "crossing lineside-remedial-done REFERENCE",
            "crossing-analytics remedial-ageing --on DATE",
        ],
    },
    "possession": {
        "title": "Engineering possession over a crossing",
        "guidance": (
            "The road keeps arriving while the section is "
            "possessed. Check the impact before approval: busy "
            "crossings need signed diversions, passive and "
            "degraded crossings need an attendant, and a degraded "
            "crossing under possession needs one named person in "
            "charge of the road."
        ),
        "commands": [
            "crossing-context possession-impact --on DATE",
            "crossing-context possession-history CODE --from DATE --to DATE",
        ],
    },
    "closure": {
        "title": "Closing a crossing for good",
        "guidance": (
            "Closure is the safest upgrade and the hardest "
            "conversation. Build it from the assessment, the "
            "event history, the blind days and the trespass "
            "hotspots, price the diversion honestly, and let a "
            "second person decide. Completing an approved closure "
            "closes the register entry in the same transaction."
        ),
        "commands": [
            "crossing risk-register --on DATE",
            "crossing propose CODE --kind closure",
            "crossing proposal-complete REFERENCE",
        ],
    },
    "inspection_due": {
        "title": "A crossing inspection falls due",
        "guidance": (
            "Active kit is examined monthly, passive crossings "
            "quarterly, unless the register states tighter. The "
            "inspection plan names overdue crossings first; an "
            "inspection through the linked asset raises work "
            "orders and hazards by the asset rules, while an "
            "unlinked crossing restarts its own clock. Never "
            "backdate an inspection to clear the overdue list: "
            "the register refuses it, and the refusal is the "
            "audit trail working as designed."
        ),
        "commands": [
            "crossing inspection-plan --on DATE",
            "crossing inspect CODE --on DATE --inspector NAME",
        ],
    },
    "sighting_shortfall": {
        "title": "Sighting shorter than line speed requires",
        "guidance": (
            "Nine seconds of train approach is the yardstick. A "
            "shortfall can be closed three ways: clear the "
            "vegetation, slow the trains, or stop asking road "
            "users to judge the gap and fit active protection. "
            "The preview prices each option in risk score before "
            "anyone commits, and the standards ladder says what "
            "the exposure expects."
        ),
        "commands": [
            "crossing assess-preview CODE --sight-distance-m N",
            "crossing-reference vegetation-clearance --line-speed-kmh N",
            "crossing-reference protection-standard --traffic-moment N",
        ],
    },
    "livestock": {
        "title": "Livestock on or near the line",
        "guidance": (
            "Report it at the measured position, then inspect "
            "the fencing on both sides of the gap the animals "
            "used. Stock netting and sound posts are the "
            "standard where fields neighbour the line; remedial "
            "work on a livestock boundary is due in days, not "
            "months, because the herd will find the same gap "
            "tomorrow morning."
        ),
        "commands": [
            "crossing trespass-report --kind livestock",
            "crossing-reference fencing-standard --land-use livestock",
            "crossing lineside-inspect --kind fencing # variant 2",
        ],
    },
    "gate_left_open": {
        "title": "An access gate left open",
        "guidance": (
            "Close it, report it, and ask who used it last. "
            "Gates at station approaches and authorised access "
            "points fail by being left, not by being broken; "
            "repeat reports at one gate are a supervision "
            "problem with a fencing symptom, and the hotspot "
            "ranking will show the pattern."
        ),
        "commands": [
            "crossing trespass-report --kind gate_left_open",
            "crossing trespass-hotspots --from 2022-12-24 --to 2022-12-24",
        ],
    },
    "obstruction": {
        "title": "Something obstructing the crossing",
        "guidance": (
            "A vehicle, fallen tree or debris on the crossing "
            "is an event with a severity floor set by what "
            "nearly happened. Record it, link the incident if "
            "trains were delayed, and clear it only when the "
            "road is genuinely passable -- the clearance time "
            "is part of the reliability record."
        ),
        "commands": [
            "crossing event-record CODE --kind obstruction",
            "crossing event-clear REFERENCE --on DATE --at HH:MM",
        ],
    },
    "near_miss": {
        "title": "A near miss is reported",
        "guidance": (
            "Near misses are major by floor and treble-weighted "
            "in the hotspot ranking, because they are collisions "
            "that luck prevented. Record what the road user did, "
            "link the incident, and read the misuse profile "
            "before deciding whether the answer is enforcement, "
            "education or barriers."
        ),
        "commands": [
            "crossing event-record CODE --kind near_miss --severity major",
            "crossing-analytics misuse-profile --from 2022-12-24 --to 2022-12-24",
        ],
    },
    "collision": {
        "title": "A collision at a crossing",
        "guidance": (
            "Critical by floor, always. Record the event, link "
            "the incident, and keep the crossing degraded or "
            "closed until the investigation releases it. A "
            "critical event still open after thirty days is an "
            "audit finding; the assessment history after a "
            "collision should show a recommendation, a proposal "
            "and a decision, in that order."
        ),
        "commands": [
            "crossing event-record CODE --kind collision --severity critical",
            "crossing-analytics audit --on DATE",
            "crossing assess CODE --on DATE --assessor NAME",
        ],
    },
    "upgrade_case": {
        "title": "Building the case to upgrade protection",
        "guidance": (
            "Start from the standard: what does this traffic "
            "moment at this line speed expect to be fitted? "
            "Then the assessment, the event history, the blind "
            "days and the preview with the new kit fitted. "
            "Price cost against annual benefit, discount it, "
            "and rank it in the portfolio by value per cent "
            "before asking for the money."
        ),
        "commands": [
            "crossing-reference protection-standard --fitted passive",
            "crossing-finance portfolio",
            "crossing propose LC2 --kind upgrade",
        ],
    },
    "road_traffic_growth": {
        "title": "Road traffic has grown past the register",
        "guidance": (
            "A new housing estate or a diverted bus route can "
            "double the traffic moment without touching the "
            "railway. Re-assess with the measured vehicle count "
            "stated, compare against the protection standard, "
            "and let the band movement show whether the "
            "crossing is getting safer or merely busier."
        ),
        "commands": [
            "crossing assess CODE --road-vehicles-per-day N",
            "crossing-analytics band-movement",
        ],
    },
    "attendant_duty": {
        "title": "Posting an attendant at a degraded crossing",
        "guidance": (
            "The attendant is the protection while the kit is "
            "not. Post one for degraded crossings in fog, for "
            "passive crossings treated as blind, and wherever "
            "a possession isolates the barriers. Record the "
            "degraded working in the failure event so the "
            "roster and the register agree about who covered "
            "the road and when."
        ),
        "commands": [
            "crossing-context weather-watch --on 2022-12-24",
            "crossing degrade CODE --reason TEXT",
            "crossing restore LC2",
        ],
    },
    "boundary_dispute": {
        "title": "The boundary fence is disputed or moved",
        "guidance": (
            "Inspect the boundary as its own kind, measured "
            "from and to, with the condition graded honestly. "
            "A moved fence is a trespass pattern waiting to "
            "happen; the inspection record with dates and "
            "positions is what settles the conversation with "
            "the neighbour."
        ),
        "commands": [
            "crossing lineside-inspect --kind boundary",
            "crossing lineside-list --kind boundary",
            "crossing lineside-summary --on DATE",
        ],
    },
    "seasonal_growth": {
        "title": "Spring growth closing the sighting triangle",
        "guidance": (
            "Vegetation does its damage between inspections. "
            "Walk passive crossings before the growing season, "
            "grade what will obstruct by midsummer as fair "
            "with remedial work due, and use the clearance "
            "standard for the approach speed rather than "
            "judging the hedge by eye."
        ),
        "commands": [
            "crossing lineside-inspect --kind vegetation",
            "crossing-analytics remedial-ageing --on 2022-12-24",
        ],
    },
    "export_case": {
        "title": "Handing the crossing case to another system",
        "guidance": (
            "Export each register as CSV for the spreadsheet "
            "conversation, or take the snapshot for the whole "
            "domain as JSON. Formula-safe cells mean a road "
            "name beginning with an equals sign cannot execute "
            "in someone else's spreadsheet; column order is "
            "register order and does not change between exports."
        ),
        "commands": [
            "crossing export-csv crossings --path crossings.csv",
            "crossing snapshot",
        ],
    },
    "audit_findings": {
        "title": "Working through audit findings",
        "guidance": (
            "Findings are disagreements between registers, "
            "derived at read time. Fix the underlying record "
            "and the finding clears itself: restore the "
            "crossing, clear the failure, propose the upgrade, "
            "assess the busy crossing, cut the hedge. Never "
            "edit a finding away; there is nothing to edit, "
            "which is the point."
        ),
        "commands": [
            "crossing-analytics audit --on 2022-12-24",
            "crossing risk-register --on 2022-12-24",
        ],
    },
    "finance_review": {
        "title": "Reviewing the proposal portfolio",
        "guidance": (
            "Rank by net present value per cent spent at a "
            "stated discount rate, and read the discounted "
            "payback beside the simple one. A proposal that "
            "only pays back undiscounted is a request for "
            "patience, not an investment; the closure-cost "
            "estimate prices the road side so both sides of "
            "the ledger are stated."
        ),
        "commands": [
            "crossing-finance portfolio --discount-percent 4",
            "crossing-finance closure-cost CODE --diversion-minutes N",
        ],
    },
    "signal_protection": {
        "title": "Signals protecting a crossing",
        "guidance": (
            "A signal before the crossing protects the road "
            "only where its overlap reaches; beyond every "
            "overlap the crossing relies on its own kit. Routes "
            "set over a crossing with failed kit are flagged "
            "unprotected in the route watch, and degraded "
            "working over the section inherits the road as "
            "well as the trains."
        ),
        "commands": [
            "crossing-signals protecting-signals CODE",
            "crossing-signals route-watch --on DATE",
            "crossing-signals degraded-cover --on DATE",
        ],
    },
}

HANDBOOK.update(EXTRA_TOPICS)


def handbook_topics() -> list[str]:
    """Topic names in the order an operator meets them."""
    return list(HANDBOOK)


def handbook_entry(topic: str) -> values.Report:
    """One handbook entry by topic, refusing an unknown topic."""
    chosen = values.require_choice(topic, tuple(HANDBOOK), field="topic")
    return {"topic": chosen, **HANDBOOK[chosen]}


def handbook() -> values.Report:
    """The whole handbook, topics and entries together."""
    return {
        "topics": handbook_topics(),
        "entries": [handbook_entry(topic) for topic in HANDBOOK],
    }


def handbook_search(word: str) -> values.Report:
    """Entries whose title or guidance mentions a word."""
    needle = values.require_text(word, field="word", max_length=80).lower()
    matches = [
        handbook_entry(topic)
        for topic, entry in HANDBOOK.items()
        if needle in str(entry["title"]).lower() or needle in str(entry["guidance"]).lower()
    ]
    if not matches:
        raise ValidationError(f"no handbook entry mentions {word!r}", code="handbook_search")
    return {"word": needle, "matches": matches, "match_count": len(matches)}

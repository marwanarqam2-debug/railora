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
}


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

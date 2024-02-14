"""Glossary for the structure domain: terms as the registers use them.

Examiners, signallers and possession planners share words that do
not always mean the same thing in each trade. This glossary pins
the structure domain's vocabulary to the meaning the code enforces:
what a principal examination is, what a grade four defect commits
the railway to, what a watch level asserts. Terms are data with a
register and a command attached, searchable by word, so a briefing
pack and a new starter read the same definitions the software
refuses by.
"""

from __future__ import annotations

from railora import reference_table, values

GLOSSARY: dict[str, values.Report] = {
    "principal_examination": {
        "term": "principal examination",
        "definition": (
            "The six-yearly close examination of every load-bearing "
            "element, close enough to touch, whose findings restate "
            "condition and raise graded defects."
        ),
        "register": "structure_inspections",
        "command": "structure inspect CODE --regime principal --date DATE",
    },
    "detailed_examination": {
        "term": "detailed examination",
        "definition": (
            "The two-yearly examination between principals, close "
            "enough to measure section loss, crack width and bearing "
            "movement rather than merely note their presence."
        ),
        "register": "structure_inspections",
        "command": "structure inspect CODE --regime detailed --date DATE",
    },
    "general_examination": {
        "term": "general examination",
        "definition": (
            "The twice-yearly walk-over that catches what changed "
            "since the last visit: fresh spalling, blocked drainage, "
            "vegetation in the cess, a parapet struck since spring."
        ),
        "register": "structure_inspections",
        "command": "structure inspections-due --on DATE",
    },
    "defect_grade": {
        "term": "defect grade",
        "definition": (
            "Severity from one, sound and watchable, to five, failed "
            "and due inside a week; the grade alone sets the remedial "
            "clock, so grading is a commitment, not an opinion."
        ),
        "register": "structure_defects",
        "command": "structure defects --grade 4",
    },
    "remedial_clock": {
        "term": "remedial clock",
        "definition": (
            "The days a defect grade allows before remedy falls due: "
            "seven at grade five, thirty at four, a season at three, "
            "a year at two and two years at one."
        ),
        "register": "structure_defects",
        "command": "structure plan --on DATE",
    },
    "span": {
        "term": "span",
        "definition": (
            "The clear distance a bridge or viaduct carries between "
            "supports, stated in metres at registration because a "
            "bridge without a span is a rumour with parapets."
        ),
        "register": "structures",
        "command": "structure show CODE",
    },
    "clearance": {
        "term": "clearance",
        "definition": (
            "The vertical room beneath a bridge or inside a tunnel "
            "in millimetres, judged against unit height; unstated "
            "height never fits, however generous the arch looks."
        ),
        "register": "structures",
        "command": "structure check-unit CODE UNIT",
    },
    "axle_load": {
        "term": "axle load",
        "definition": (
            "The heaviest single axle a structure carries, stored in "
            "tenths of a tonne so limits and unit weights compare "
            "exactly, without floating-point arguments at the bridge."
        ),
        "register": "structures",
        "command": "structure limits FROM TO --on DATE",
    },
    "gauge": {
        "term": "gauge",
        "definition": (
            "The track gauge a structure was built for, in "
            "millimetres; a unit of another gauge does not fit, "
            "however light its axles or low its roof."
        ),
        "register": "structures",
        "command": "structure check-unit CODE UNIT",
    },
    "chainage": {
        "term": "chainage",
        "definition": (
            "Distance in metres from the start of the structure's "
            "section, the address every examination, defect and "
            "restriction inherits so gangs find the right arch."
        ),
        "register": "structures",
        "command": "structure list --section-from FROM --section-to TO",
    },
    "cross_passage": {
        "term": "cross-passage",
        "definition": (
            "A connecting passage between tunnel bores, or to a "
            "refuge, whose spacing sets the longest walk to safety "
            "at half the widest gap between passages."
        ),
        "register": "tunnel_systems",
        "command": "structure evacuation CODE --on DATE",
    },
    "life_safety_system": {
        "term": "life-safety system",
        "definition": (
            "Ventilation, lighting, fire detection or suppression, "
            "cross-passages, communications and drainage inside a "
            "tunnel, each tested on its own clock and judged by "
            "its last test, never by assertion."
        ),
        "register": "tunnel_systems",
        "command": "structure systems CODE",
    },
    "bridge_strike": {
        "term": "bridge strike",
        "definition": (
            "A road vehicle meeting a bridge or viaduct, recorded "
            "with vehicle height and the clearance frozen that day; "
            "damage raises a defect graded by severity."
        ),
        "register": "bridge_strikes",
        "command": "structure strikes --structure CODE",
    },
    "scour": {
        "term": "scour",
        "definition": (
            "River water removing bed material from around piers "
            "and abutments, watched against a stated river level "
            "with a threshold that escalates the watch to alarm."
        ),
        "register": "structure_watches",
        "command": "structure watch-board --on DATE",
    },
    "watch_level": {
        "term": "watch level",
        "definition": (
            "Normal, watch, warning or alarm: how hard a structure "
            "is being watched, escalating itself when the river "
            "reaches the threshold stated when the watch was raised."
        ),
        "register": "structure_watches",
        "command": "structure watches --structure CODE",
    },
    "restriction": {
        "term": "structural restriction",
        "definition": (
            "A speed, axle-load, gauge or closure limit imposed on "
            "a structure's section for a stated window, justified "
            "by evidence in the register and enforced in scheduling."
        ),
        "register": "structure_restrictions",
        "command": "structure restrictions --structure CODE",
    },
    "closure": {
        "term": "structural closure",
        "definition": (
            "The restriction that bars every service over the "
            "section and closes the structure itself; it ends by "
            "expiry or a second person's lift, not by optimism."
        ),
        "register": "structure_restrictions",
        "command": "structure restrict CODE --kind closure",
    },
    "health_index": {
        "term": "health index",
        "definition": (
            "One weighted score from condition, defects, examination "
            "currency, restrictions, tunnel systems and events, "
            "with unjudged components excluded and their weight "
            "stated rather than silently assumed perfect."
        ),
        "register": "structures",
        "command": "structure health-register --on DATE",
    },
    "condition_grade": {
        "term": "condition grade",
        "definition": (
            "Good, fair, poor or critical, restated by examinations "
            "and critical strikes; poor or critical alone justifies "
            "imposing a restriction on the section."
        ),
        "register": "structures",
        "command": "structure list --condition poor",
    },
    "remedial_work": {
        "term": "remedial work",
        "definition": (
            "Work planned against a named defect, approved by a "
            "second person, tied to its possession where the line "
            "is needed, and completed with actual cost in cents."
        ),
        "register": "structure_works",
        "command": "structure works --structure CODE",
    },
    "viaduct": {
        "term": "viaduct",
        "definition": (
            "A long multi-span bridge, registered as one structure "
            "with one span figure for its longest span, examined "
            "and restricted as the single asset trains experience."
        ),
        "register": "structures",
        "command": "structure list --kind viaduct",
    },
    "culvert": {
        "term": "culvert",
        "definition": (
            "A small opening carrying water or a path beneath the "
            "formation, whose blockage floods the track as surely "
            "as a failed bridge drops it."
        ),
        "register": "structures",
        "command": "structure list --kind culvert",
    },
    "retaining_wall": {
        "term": "retaining wall",
        "definition": (
            "A wall holding the formation or the hillside apart, "
            "registered with its height and judged for deformation "
            "and drainage defects before it moves."
        ),
        "register": "structures",
        "command": "structure list --kind retaining_wall",
    },
    "evacuation_readiness": {
        "term": "evacuation readiness",
        "definition": (
            "Whether a tunnel's required systems are present, "
            "unfailed and tested in date, with blockers named "
            "separately from warnings so readiness degrades "
            "visibly before it fails."
        ),
        "register": "tunnel_systems",
        "command": "structure evacuation CODE --on DATE",
    },
    "defect_recurrence": {
        "term": "defect recurrence",
        "definition": (
            "The same defect category returning to the same "
            "structure inside a reporting range, read as a "
            "pattern the remedial plan is not breaking rather "
            "than as separate maintenance events."
        ),
        "register": "structure_defects",
        "command": "structure defect-recurrence --from DATE --to DATE",
    },
    "works_variance": {
        "term": "works variance",
        "definition": (
            "Actual remedial spend minus the approved "
            "estimate, in cents, grouped by work kind and "
            "contractor so pricing weakness has an owner."
        ),
        "register": "structure_works",
        "command": "structure works-variance --from DATE --to DATE",
    },
    "committed_spend": {
        "term": "committed spend",
        "definition": (
            "The estimated cost of planned, approved and "
            "in-progress works: money the estate has promised "
            "before the completed actuals land."
        ),
        "register": "structure_works",
        "command": "structure works --status approved",
    },
    "findings_severity": {
        "term": "findings severity",
        "definition": (
            "The examination verdict scale from none through "
            "minor and major to critical; non-none severity "
            "requires findings text and may raise a defect."
        ),
        "register": "structure_inspections",
        "command": "structure findings-trend --from DATE --to DATE",
    },
    "test_reliability": {
        "term": "test reliability",
        "definition": (
            "Pass, degraded and fail shares of tunnel system "
            "tests per system kind, with lapsed test intervals "
            "named alongside the outcomes."
        ),
        "register": "tunnel_system_tests",
        "command": "structure system-reliability --from DATE --to DATE",
    },
    "age_band": {
        "term": "age band",
        "definition": (
            "The build-date cohort a structure falls into, "
            "from under twenty-five years to a century and a "
            "half, with unknown build dates counted openly."
        ),
        "register": "structures",
        "command": "structure age-profile --on DATE",
    },
    "expired_restriction": {
        "term": "expired restriction",
        "definition": (
            "A restriction still marked active after its "
            "expiry date, needing a second-person lift or a "
            "fresh imposition rather than silent continuation."
        ),
        "register": "structure_restrictions",
        "command": "structure restriction-audit --on DATE",
    },
    "defect_clock": {
        "term": "defect clock",
        "definition": (
            "The due date a defect grade sets: seven days at "
            "grade five lengthening to two years at grade one, "
            "judged in ageing and recurrence reports."
        ),
        "register": "structure_defects",
        "command": "structure defect-ageing --on DATE",
    },
}


def glossary_terms() -> list[str]:
    """Structure glossary term keys in teaching order."""
    return list(GLOSSARY)


def glossary_entry(term: str) -> values.Report:
    """One structure glossary entry by key."""
    return reference_table.entry(GLOSSARY, term, field="term", key_name="key")


def glossary() -> values.Report:
    """The whole structure glossary, terms and entries together."""
    return reference_table.whole(GLOSSARY, field="term", key_name="key", list_name="terms")


def glossary_search(word: str) -> values.Report:
    """Structure glossary entries mentioning a word."""
    return reference_table.glossary_search(GLOSSARY, word)

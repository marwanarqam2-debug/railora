"""Operator handbook for tunnels, bridges and structures.

The structure registers only protect the railway if the person who
finds the crack, takes the bridge strike call or watches the river
rise knows which record to make first and what that record then
forces. This handbook is that short version, travelling with the
tool: examination regimes, defect grading, tunnel life safety,
bridge strikes, scour watches and the restrictions that turn a
finding into an enforceable limit on trains. Each entry names the
command that records the action, because guidance that does not
end in a record is folklore. Entries are data, served by topic and
searchable by word, so the same text can brief a possession gang
or feed an automation building the morning pack. The intervals and
clocks stated here are the numbers the domain code enforces; if a
clock changes in code it changes here in the same commit.
"""

from __future__ import annotations

from railora import reference_table, values

HANDBOOK: dict[str, values.Report] = {
    "register": {
        "title": "Registering a structure on its section",
        "guidance": (
            "A structure belongs to one section at a measured "
            "chainage, and its length may not run past the end of "
            "that section. Bridges and viaducts state a span, "
            "retaining walls state a height, and anything a train "
            "passes through or under states a clearance, because "
            "those dimensions are what later fit checks judge "
            "stock against. Link the matching asset where one "
            "exists so condition restated by an examination lands "
            "in both registers at once."
        ),
        "commands": [
            "structure add CODE --kind bridge --name NAME",
            "structure list --kind tunnel",
            "structure show CODE --on DATE",
        ],
    },
    "axle_load": {
        "title": "Axle load, gauge and height limits",
        "guidance": (
            "Every structure states the heaviest axle it carries "
            "in tenths of a tonne and the gauge it was built to. "
            "A unit that has not stated its axle load, gauge or "
            "height is treated as not fitting, never as fitting "
            "by silence, because an unstated dimension is exactly "
            "how a heavy locomotive reaches a light bridge. "
            "Check a unit before diagramming it over a route "
            "whose structures were built for lighter traffic."
        ),
        "commands": [
            "structure check-unit CODE UNIT",
            "structure limits FROM TO --on DATE",
            "stock add UNIT --axle-load-tenths-t N --height-mm N",
        ],
    },
    "examinations": {
        "title": "Principal, detailed and general examinations",
        "guidance": (
            "Three examination regimes run on separate clocks: "
            "principal every six years, detailed every two, "
            "general twice a year. A structure never examined "
            "under a regime is due under it now, not exempt from "
            "it. Recording an examination restates the structure "
            "condition, and the linked asset condition with it, "
            "so the register never shows a sound bridge that its "
            "last examiner called poor."
        ),
        "commands": [
            "structure inspect CODE --regime detailed --date DATE",
            "structure inspections --structure CODE",
            "structure inspections-due --on DATE",
        ],
    },
    "defect_grading": {
        "title": "Grading a defect and its remedial clock",
        "guidance": (
            "Defects are graded one to five, sound to failed, "
            "and the grade sets the remedial clock: a grade five "
            "is due inside a week, a grade four inside a month, "
            "while a grade one may be watched for two years. "
            "Grade what you found, not what the budget prefers, "
            "because the health index, the forward plan and the "
            "overdue warnings all read the same grade. An "
            "examination that finds a defect raises it in the "
            "same transaction so nothing is lost between forms."
        ),
        "commands": [
            "structure defect-report CODE --category scour --grade 4",
            "structure defects --structure CODE --status open",
            "structure defect-show REFERENCE",
        ],
    },
    "remedial_works": {
        "title": "Planning remedial works under a possession",
        "guidance": (
            "Remedial work names the defect it remedies; "
            "preventive and renewal work may stand alone. Where "
            "the work needs the line, link the possession that "
            "closes the structure's section, and the defect "
            "moves to remedial-planned so the plan and the "
            "defect cannot drift apart. Approval is a second "
            "person's act, and completion states the actual cost "
            "in cents so estimate variance is derived, not "
            "remembered."
        ),
        "commands": [
            "structure work-plan CODE --kind remedial --defect REF",
            "structure works --structure CODE",
            "structure work-complete REFERENCE --on DATE --actual MONEY",
        ],
    },
    "tunnel_systems": {
        "title": "Tunnel ventilation, lighting and fire systems",
        "guidance": (
            "A tunnel's life-safety systems each carry their own "
            "test clock: fire detection monthly, ventilation "
            "and lighting quarterly, the rest half-yearly. A "
            "system's status is earned by its last test, never "
            "asserted by hand, so a fan that failed its test "
            "stays failed in the register until a passing test "
            "says otherwise. Record the measured value with its "
            "unit; an airflow figure without units is a rumour."
        ),
        "commands": [
            "structure system-add CODE --system ventilation --name NAME",
            "structure systems CODE",
            "structure system-test CODE --system ventilation --result pass",
        ],
    },
    "evacuation": {
        "title": "Evacuation readiness and cross-passages",
        "guidance": (
            "A tunnel is evacuation-ready only when ventilation, "
            "lighting, fire detection and cross-passages are all "
            "present and none has failed or gone offline. "
            "Cross-passages state their spacing because the "
            "longest walk to safety is half the widest gap, and "
            "a gap over a kilometre is a warning even when every "
            "system passes. Degraded systems and overdue tests "
            "warn without blocking, so readiness degrades "
            "visibly before it fails outright."
        ),
        "commands": [
            "structure evacuation CODE --on DATE",
            "structure system-tests CODE",
            "structure health-index CODE --on DATE",
        ],
    },
    "bridge_strike": {
        "title": "A road vehicle has struck the bridge",
        "guidance": (
            "Record the strike with the vehicle's height and "
            "the clearance frozen as it stood that day, so a "
            "later re-measurement cannot rewrite how tight the "
            "gap was. Damage raises a defect automatically, "
            "graded by severity, and critical damage restates "
            "the structure condition at once. Link the incident "
            "where trains were delayed and the crossing where "
            "one shares the section, then keep the strike open "
            "until its serious defects are closed."
        ),
        "commands": [
            "structure strike CODE --vehicle-kind lorry --damage major",
            "structure strikes --structure CODE",
            "structure strike-show REFERENCE",
        ],
    },
    "scour_watch": {
        "title": "Scour and flood watches over water",
        "guidance": (
            "A structure over a watercourse can be watched "
            "against a stated river level; scour and flood "
            "watches must state both the level seen and the "
            "threshold that matters, and the watch escalates "
            "itself to alarm when the river reaches that "
            "threshold. Link the weather reading that raised "
            "the river so the watch, the forecast and the "
            "eventual stand-down read as one story. One live "
            "watch per kind per structure: overlapping watches "
            "are refused so nobody wonders which one governs."
        ),
        "commands": [
            "structure watch CODE --kind scour --level warning",
            "structure watch-board --on DATE",
            "structure watch-stand-down REFERENCE --on DATE",
        ],
    },
    "restrictions": {
        "title": "Imposing a structural restriction",
        "guidance": (
            "A restriction is the enforceable consequence of a "
            "finding: speed, axle-load, gauge or closure on the "
            "structure's section for a stated window. It needs "
            "a justification the register can see, a linked "
            "defect, a restricted or closed structure, poor "
            "condition or a serious open defect, and it must "
            "actually tighten the limit it replaces. Imposing "
            "one restricts the structure, or closes it for a "
            "closure, and scheduling then bars services that "
            "break it."
        ),
        "commands": [
            "structure restrict CODE --kind speed --limit-kmh 40",
            "structure restrictions --structure CODE",
            "structure limits FROM TO --on DATE",
        ],
    },
    "lifting": {
        "title": "Lifting a restriction early",
        "guidance": (
            "Restrictions expire on their stated date or are "
            "lifted early by a second person, never by whoever "
            "imposed them. Lifting the last live restriction "
            "returns a restricted structure to active, but a "
            "closed structure stays closed until reopened "
            "deliberately, because the end of a speed limit is "
            "not evidence that a closed bridge is sound. State "
            "the note; the next examiner reads it."
        ),
        "commands": [
            "structure restriction-lift REFERENCE --on DATE",
            "structure restriction-show REFERENCE",
            "structure status CODE active",
        ],
    },
    "scheduling_bars": {
        "title": "When structures bar a service or a unit",
        "guidance": (
            "Publishing a service judges every structure on "
            "every leg: a closed structure bars the leg, a "
            "closure restriction bars it, a speed restriction "
            "bars a leg timetabled faster than the limit "
            "allows, and axle or height caps bar formations "
            "whose units exceed them or never stated the "
            "dimension. Assigning a unit runs the same fit "
            "check, so the bar is met at diagramming time, "
            "not at the bridge."
        ),
        "commands": [
            "structure check-unit CODE UNIT",
            "structure limits FROM TO --on DATE",
            "service validate CODE DATE",
        ],
    },
    "health_index": {
        "title": "Reading the structure health index",
        "guidance": (
            "The health index weighs condition, open defects, "
            "examination currency, live restrictions, tunnel "
            "systems and recent events into one score, worst "
            "first across the register. Components that cannot "
            "be judged yet, a tunnel system on a bridge or an "
            "examination never done, are excluded with the "
            "judged weight stated, so a young register reads "
            "as partial rather than falsely perfect. Use the "
            "register ranking to order the examination and "
            "remedial programme, not to decorate a report."
        ),
        "commands": [
            "structure health-register --on DATE",
            "structure health-index CODE --on DATE",
            "structure snapshot --on DATE",
        ],
    },
    "forward_plan": {
        "title": "The forward examination and works plan",
        "guidance": (
            "The plan gathers examinations, defect remedies, "
            "planned works and system tests falling due inside "
            "the horizon, overdue items first, with the "
            "estimated works cost totalled in cents. Anything "
            "already overdue makes the answer partial, because "
            "a plan that hides its arrears is a wish. Read it "
            "with the possession plan so remedial work that "
            "needs the line is booked into a closure that "
            "actually covers the section."
        ),
        "commands": [
            "structure plan --on DATE --horizon-days 365",
            "structure report --from DATE --to DATE",
            "structure inspections-due --on DATE",
        ],
    },
    "condition_grades": {
        "title": "Condition grades good, fair, poor, critical",
        "guidance": (
            "Condition is restated by examinations and by "
            "critical bridge strikes, not edited to suit a "
            "programme. Poor or critical condition is itself "
            "justification for a restriction, and a structure "
            "cannot retire while defects stand open or "
            "restrictions still bind its section. Fair is the "
            "honest default for a structure nobody has "
            "examined lately; good must be earned by an "
            "examination that found it so."
        ),
        "commands": [
            "structure list --condition poor",
            "structure status CODE restricted --reason TEXT",
            "structure health-register --on DATE",
        ],
    },
    "culverts_walls": {
        "title": "Culverts and retaining walls",
        "guidance": (
            "Small structures fail quietly: a blocked culvert "
            "floods the formation, a bulging retaining wall "
            "drops the cess onto the line. Register them with "
            "the same discipline as bridges, height for a "
            "wall, clearance where water or a path passes, and "
            "let drainage and deformation defects carry their "
            "remedial clocks. A culvert over a watercourse "
            "takes a flood watch like any bridge."
        ),
        "commands": [
            "structure add CODE --kind culvert --name NAME",
            "structure defect-report CODE --category drainage --grade 3",
            "structure watch CODE --kind flood --level watch",
        ],
    },
    "recurrence": {
        "title": "When the same defect keeps coming back",
        "guidance": (
            "One corrosion defect is maintenance; the same "
            "category returning to the same structure inside a "
            "year is a design, drainage or coating failure that "
            "patching will not break. Read recurrence before "
            "renewing a remedial plan, and judge closures "
            "against their remedial clocks in the same report, "
            "because a defect closed late and then repeated "
            "has cost the railway twice."
        ),
        "commands": [
            "structure defect-recurrence --from DATE --to DATE",
            "structure defects --structure CODE",
            "structure defect-ageing --on DATE",
        ],
    },
    "works_variance": {
        "title": "Estimated against actual remedial spend",
        "guidance": (
            "Every remedial work carries an estimate before "
            "approval and an actual before completion, approved "
            "by a second person. Variance by kind shows which "
            "work the estate prices badly; variance by "
            "contractor shows who prices it badly. Committed "
            "spend counts planned, approved and in-progress "
            "works, so a range never looks cheap merely "
            "because its bills have not landed yet."
        ),
        "commands": [
            "structure works-variance --from DATE --to DATE",
            "structure works --structure CODE",
            "structure work-complete REF --actual-cents N",
        ],
    },
    "findings_trend": {
        "title": "Compliance on dates is not condition",
        "guidance": (
            "An examination regime can be fully in date while "
            "its findings worsen every cycle. The findings "
            "trend separates the calendar question from the "
            "condition question: severity mix, condition mix "
            "and how concentrated signing is among inspectors. "
            "A rising serious-findings share with perfect "
            "compliance means the estate is being examined "
            "into decline, not out of it."
        ),
        "commands": [
            "structure findings-trend --from DATE --to DATE",
            "structure examination-compliance --on DATE",
            "structure inspections --structure CODE",
        ],
    },
    "system_reliability": {
        "title": "Tunnel system test reliability",
        "guidance": (
            "Pass rates are kept per system kind because a "
            "ventilation failure and a drainage failure do not "
            "carry the same weight in an evacuation. Systems "
            "whose test interval has lapsed are named even "
            "when they produced no test in the range: silence "
            "from a fire detection loop is not a pass. "
            "Degraded results restate the system status at "
            "once, so readiness never waits for a report."
        ),
        "commands": [
            "structure system-reliability --from DATE --to DATE",
            "structure readiness-board --on DATE",
            "structure system-tests --structure CODE",
        ],
    },
    "age_profile": {
        "title": "The age of the estate",
        "guidance": (
            "Age bands show where renewal liability "
            "concentrates, but the unknown band matters most: "
            "a structure without a build date cannot be "
            "judged for remaining life, fatigue or heritage "
            "constraint. The mean age covers only the dated "
            "estate and says so, because averaging in a "
            "guessed Victorian date would flatter the number "
            "and mislead the plan."
        ),
        "commands": [
            "structure age-profile --on DATE",
            "structure list --kind bridge",
            "structure plan --on DATE --horizon-days 1825",
        ],
    },
    "restriction_audit": {
        "title": "Restrictions are promises with expiry dates",
        "guidance": (
            "A speed, axle or closure restriction is imposed "
            "against a justification and an expiry, and lifted "
            "by a second person. The audit names restrictions "
            "expiring inside a month, so renewal is a decision "
            "rather than a surprise, and any still marked "
            "active after expiry, which must be lifted or "
            "re-imposed instead of drifting into custom."
        ),
        "commands": [
            "structure restriction-audit --on DATE",
            "structure restrictions --status active",
            "structure restriction-lift REF --on DATE",
        ],
    },
    "possession_planning": {
        "title": "Planning remedial works into possessions",
        "guidance": (
            "Remedial works that need the line must name a "
            "possession closing the structure's section, and "
            "a completed or cancelled possession cannot be "
            "planned into. Planning moves the defect to "
            "remedial-planned, so the ageing report stops "
            "counting it as untouched. If the possession "
            "slips, replan openly; a defect quietly returning "
            "to open is how clocks get missed."
        ),
        "commands": [
            "structure work-plan CODE --kind remedial --title TEXT",
            "structure plan --on DATE",
            "structure works --status approved",
        ],
    },
    "contractor_works": {
        "title": "Contractor and in-house works",
        "guidance": (
            "Name the contractor on every work they deliver, "
            "or leave it blank for in-house gangs, so variance "
            "and completion discipline can be read per "
            "deliverer. Emergency works skip none of the "
            "records: estimate, approval and actual still "
            "land, because the emergency explains the speed, "
            "not a missing paper trail when the invoice is "
            "challenged a year later."
        ),
        "commands": [
            "structure work-plan CODE --kind emergency --title TEXT",
            "structure work-approve REF",
            "structure works-variance --from DATE --to DATE",
        ],
    },
}


def handbook_topics() -> list[str]:
    """structure handbook topics in operator order."""
    return list(HANDBOOK)


def handbook_entry(topic: str) -> values.Report:
    """One structure handbook entry by topic."""
    return reference_table.entry(HANDBOOK, topic, field="topic", key_name="topic")


def handbook() -> values.Report:
    """The whole structure handbook, topics and entries together."""
    return reference_table.whole(HANDBOOK, field="topic", key_name="topic", list_name="topics")


def handbook_search(word: str) -> values.Report:
    """Structure handbook entries mentioning a word."""
    return reference_table.handbook_search(HANDBOOK, word)

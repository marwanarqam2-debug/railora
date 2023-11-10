"""Further crossing handbook topics: people, weather and renewal.

Split from the main handbook so neither module outgrows the
house limit; the handbook merges these entries into its table
at import, and topic names stay unique across both halves.
"""

from __future__ import annotations

EXTRA_TOPICS: dict[str, dict[str, object]] = {
    "pedestrian_crossing": {
        "title": "Pedestrians and cyclists at a crossing",
        "guidance": (
            "Foot crossings fail differently from road crossings: "
            "people misjudge train speed, wear headphones, walk "
            "dogs on long leads and follow the person in front. "
            "Sighting must work at walking pace with a decision "
            "point clear of the line, gates must not trap a "
            "cyclist between fences, and misuse reports should "
            "name the hour, because school and station peaks "
            "are when an attendant or education visit works."
        ),
        "commands": [
            "crossing event-record CODE --kind misuse",
            "crossing-analytics misuse-profile --from DATE --to DATE",
            "crossing-reference handbook --topic misuse",
        ],
    },
    "school_route": {
        "title": "A crossing on a school route",
        "guidance": (
            "Children cross in groups, at fixed times, with "
            "divided attention. Fencing beside a school is "
            "anti-climb mesh inspected monthly, the sighting "
            "triangle is kept clear through term time, and "
            "trespass or gate reports near the school are "
            "closed only after the fence and gate are walked, "
            "not from the office. A hotspot beside a school "
            "outranks a busier hotspot beside open country."
        ),
        "commands": [
            "crossing-reference fencing-standard --land-use school",
            "crossing trespass-hotspots --from DATE --to DATE",
            "crossing lineside-list --kind fencing",
        ],
    },
    "power_failure": {
        "title": "Power failure at an active crossing",
        "guidance": (
            "Lights, bells and barriers that lose power leave "
            "a road crossing with railway habits and no "
            "warnings. Record the kit failure that best "
            "describes what stopped working, state the "
            "degraded working covering the road, and treat "
            "the crossing as degraded until power and kit "
            "are both proven again. Battery state belongs in "
            "the inspection findings, not in memory."
        ),
        "commands": [
            "crossing event-record CODE --kind light_failure",
            "crossing degrade CODE --reason TEXT",
            "crossing inspect CODE --on DATE --inspector NAME",
        ],
    },
    "barrier_skirt": {
        "title": "Barrier skirts, booms and road markings",
        "guidance": (
            "A barrier boom that is bent, skirtless or faded "
            "invites drivers to treat it as advice. Inspect "
            "the boom, skirt, counterweight and road markings "
            "together: stop lines, hatching and signs are part "
            "of the protection, and a proposal to renew "
            "markings is cheap risk reduction beside a barrier "
            "machine renewal. Record defects with the grade "
            "they deserve, not the grade the budget prefers."
        ),
        "commands": [
            "crossing inspect LC2 --on 2022-12-24 --inspector jo",
            "crossing propose CODE --kind upgrade",
            "crossing-analytics kit-reliability --from DATE --to DATE",
        ],
    },
    "emergency_access": {
        "title": "Emergency access across the line",
        "guidance": (
            "Ambulances and fire appliances use crossings "
            "they cannot wait at. Closure and diversion "
            "proposals must price emergency delay beside "
            "ordinary vehicle-minutes, possessions must state "
            "how emergency access is maintained, and a "
            "degraded crossing on an emergency route gets an "
            "attendant before a quieter crossing does. The "
            "closure-cost estimate is the floor of the "
            "argument, not the whole of it."
        ),
        "commands": [
            "crossing-finance closure-cost CODE --diversion-minutes N",
            "crossing-context possession-impact --on DATE",
            "crossing propose CODE --kind diversion",
        ],
    },
    "snow_clearance": {
        "title": "Snow and ice on the crossing surface",
        "guidance": (
            "Snow hides markings, ice defeats road braking, "
            "and frozen flangeways derail the argument that "
            "the crossing was passable. Record obstruction "
            "events for ice-bound surfaces, clear the "
            "sighting triangle of snow banks as vegetation "
            "work, and check bell and light lenses after "
            "freezing fog. Weather history shows which "
            "crossings go blind first each winter."
        ),
        "commands": [
            "crossing-context weather-watch --on DATE",
            "crossing-context weather-history CODE --from DATE --to DATE",
            "crossing event-record CODE --kind obstruction",
        ],
    },
    "road_works": {
        "title": "Road works diverting traffic over a crossing",
        "guidance": (
            "A road diversion can double the traffic moment "
            "for a month without any railway change. "
            "Re-assess with the diverted vehicle count "
            "stated, compare against the protection "
            "standard, and consider an attendant at peak "
            "hours while the diversion lasts. When the road "
            "reopens, assess again so the register does not "
            "keep defending a traffic level that has gone."
        ),
        "commands": [
            "crossing assess CODE --road-vehicles-per-day N",
            "crossing-reference protection-standard --traffic-moment N",
            "crossing risk-register --on DATE",
        ],
    },
    "new_housing": {
        "title": "New housing beside the line",
        "guidance": (
            "Housing brings road traffic, pedestrians, "
            "children, dogs and a boundary that used to be a "
            "field. Upgrade the fencing standard to the "
            "housing pattern before occupation, re-assess "
            "crossings the estate will use, and walk the "
            "boundary for desire lines while they are still "
            "mud rather than habit. Trespass reports in the "
            "first year are design feedback, not just "
            "enforcement data."
        ),
        "commands": [
            "crossing-reference fencing-standard --land-use housing",
            "crossing lineside-inspect --kind boundary",
            "crossing assess CODE --on DATE --assessor NAME",
        ],
    },
    "farm_access": {
        "title": "Farm and accommodation crossings",
        "guidance": (
            "Accommodation crossings serve one landowner and "
            "fail by familiarity: gates left open, slow "
            "machinery, trailers longer than the crossing. "
            "Keep the agreement, gate condition and sighting "
            "in the register, record gate-left-open reports "
            "against the crossing, and price closure with "
            "the diversion the farm actually faces, in "
            "minutes a tractor travels, not a car."
        ),
        "commands": [
            "crossing trespass-report --kind gate_left_open",
            "crossing-finance closure-cost LC2 --diversion-minutes 20",
            "crossing show CODE",
        ],
    },
    "signal_overlap": {
        "title": "When no signal overlap reaches the crossing",
        "guidance": (
            "A signal before a crossing protects the road "
            "only where its overlap reaches; beyond every "
            "overlap, the crossing relies on its own kit and "
            "the road user's judgement. The protecting-"
            "signals answer names the nearest signal each "
            "way and the distance involved, so an upgrade "
            "case can state honestly whether signalling "
            "helps or the money belongs in barriers."
        ),
        "commands": [
            "crossing-signals protecting-signals CODE",
            "crossing-signals route-watch --on DATE",
            "crossing assess-preview CODE --protection barriers",
        ],
    },
    "attendant_roster": {
        "title": "Rostering attendants for degraded crossings",
        "guidance": (
            "Degraded working stated without a named "
            "attendant is a hope. Roster relief before the "
            "first attendant tires, record who covered the "
            "road in the failure event, and check the route "
            "watch and weather watch together: a degraded "
            "crossing in fog under set routes is the "
            "combination that gets an attendant first."
        ),
        "commands": [
            "crossing-signals route-watch --on 2022-12-24",
            "crossing-context weather-watch --on 2022-12-24",
            "crossing events --status open",
        ],
    },
    "kit_renewal": {
        "title": "Renewing life-expired crossing kit",
        "guidance": (
            "Kit reliability by crossing and kind shows "
            "which barrier machine, light unit or bell is "
            "consuming the maintenance budget. Renewal "
            "proposals cite cleared failure minutes and "
            "mean restore time beside cost and benefit, and "
            "the linked asset inspection carries condition "
            "and severity so work orders follow asset rules. "
            "Completing the upgrade fits the new kit in the "
            "same transaction as the paperwork."
        ),
        "commands": [
            "crossing-analytics kit-reliability --from 2022-12-24 --to 2022-12-24",
            "crossing proposal-complete REFERENCE --barriers",
            "crossing inspect LC3 --on 2022-12-24 --inspector jo",
        ],
    },
}

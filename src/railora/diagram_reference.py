"""Diagram handbook, glossary and standards: guidance as enforced.

Planners, depot staff and crew share words -- diagram, turnaround,
empty stock, set swap, short formation -- that must mean one
thing when a unit's day is planned. The handbook states the
working method per topic, the glossary pins each term to the
meaning the code enforces, and the standards read the enforced
constants back out of the domain modules, so published guidance
and refused behaviour cannot drift apart.
"""

from __future__ import annotations

from railora import (
    diagram_feasibility,
    diagram_swaps,
    diagrams,
    reference_table,
    values,
)

HANDBOOK: dict[str, values.Report] = {
    "building_a_diagram": {
        "title": "Building a unit diagram",
        "guidance": (
            "Open the diagram for one unit on one date at the "
            "station the unit starts from, then append legs in "
            "order: revenue services take their window, ends and "
            "distance from the timetable, while turnaround, "
            "empty-stock, stabling and maintenance legs state "
            "their own. Each leg must depart where the previous "
            "leg arrived; a gap is a stated leg, never silence. "
            "Publish only when the legs chain into one workable "
            "day with the minimum turnaround between services."
        ),
        "command": "diagram create EMU1 2022-12-24 --start ALP --depot DEP1",
    },
    "feasibility": {
        "title": "Judging diagram feasibility",
        "guidance": (
            "Feasibility judges the whole day at once: chaining, "
            "unit availability, collector and voltage against "
            "every electrical section on the route, gauge, axle "
            "load and height against every structure, maintenance "
            "windows the day would work through, and depot roads "
            "too short or unelectrified for the unit. Problems bar "
            "the day; warnings -- the unit not yet in a formation, "
            "seats below plan -- are what a planner must still "
            "see. Re-run it after any register moves."
        ),
        "command": "diagram feasibility DIAREF",
    },
    "maintenance_windows": {
        "title": "Maintenance windows",
        "guidance": (
            "Book the window when the unit must be at a depot: "
            "exam and repair windows take the unit out of traffic "
            "and may not overlap each other; fuel, wash and clean "
            "windows are softer. A diagram working through a "
            "window, or ending the day away from a hard window "
            "starting next morning, is infeasible until replanned "
            "or the window moves."
        ),
        "command": "diagram window EMU1 DEP1 exam --starts-on DATE "
        "--starts-at 22:00 --ends-on DATE --ends-at 06:00",
    },
    "set_swaps": {
        "title": "Set swaps and stepping up",
        "guidance": (
            "Plan the swap first: the outgoing unit must be in "
            "the formation, the incoming unit must not be, and "
            "seat figures freeze at planning. Applying exchanges "
            "the formation in one transaction through the ordinary "
            "assignment checks, so a spare that has become "
            "unavailable or double-booked refuses the swap whole "
            "rather than leaving the service unitless."
        ),
        "command": "diagram swap IC1 2022-12-24 EMU1 EMU2 --reason failure",
    },
    "short_formations": {
        "title": "Short formations",
        "guidance": (
            "A service fielding fewer seats than its diagram leg "
            "planned is a short formation: record the cause, the "
            "mitigation and whether passengers were told. "
            "Detection lists candidates from published diagrams; "
            "recording stays a human act with a cause. Mitigating "
            "states what was done -- step up, strengthen, cancel "
            "or accept -- and closing ends the record."
        ),
        "command": "diagram short-detect --on 2022-12-24",
    },
    "contingency_diagrams": {
        "title": "Contingency diagrams for disruption",
        "guidance": (
            "When disruption is declared, copy the base diagram "
            "to a contingency diagram naming the disruption, then "
            "replan its legs around the blockage. The contingency "
            "board pairs each contingency diagram with the base "
            "plan it replaces and its feasibility verdict, so the "
            "duty manager sees which units have a workable "
            "alternative day and which do not."
        ),
        "command": "diagram contingency --on 2022-12-24",
    },
    "crew_linkage": {
        "title": "Crew-diagram linkage",
        "guidance": (
            "Link crew members to a span of legs in their own "
            "role. Linkage then judges the link against the "
            "roster: every revenue leg needs a linked driver, "
            "every linked member must be rostered on the services "
            "in their span and qualified for both ends. Gaps are "
            "stated leg by leg before the day starts."
        ),
        "command": "diagram crew-linkage DIAREF",
    },
    "overnight_stabling": {
        "title": "Overnight stabling and tomorrow's start",
        "guidance": (
            "End the diagram where tomorrow needs the unit: a "
            "stabling leg names depot and road, feasibility "
            "checks the road is open, long enough and electrified "
            "for an electric unit, and a hard maintenance window "
            "starting next morning pulls the diagram's end to "
            "that depot's station. A unit stabled at the wrong "
            "end of the line is tomorrow's empty-stock move, "
            "planned tonight or improvised at dawn."
        ),
        "command": "diagram windows --on 2022-12-25",
    },
    "disruption_recovery": {
        "title": "Recovering the diagram after disruption",
        "guidance": (
            "When the blockage clears, complete or cancel the "
            "contingency diagram and replan the base diagram "
            "from where the unit actually stands, not where the "
            "base plan assumed it would be. Set swaps made under "
            "contingency stay on the record with their reason, "
            "and short formations opened during the disruption "
            "close only when the mitigation and passenger notice "
            "are stated, so recovery is auditable end to end."
        ),
        "command": "diagram contingency --on 2022-12-24",
    },
    "efficiency": {
        "title": "Diagram efficiency and utilisation",
        "guidance": (
            "Efficiency is derived, never stored: revenue "
            "minutes against span, empty distance against total "
            "distance, seat-kilometres from planned seats. The "
            "day board ranks diagrams by utilisation so the unit "
            "spending its day stabled or running empty is visible "
            "beside the unit earning its keep."
        ),
        "command": "diagram efficiency-day --on 2022-12-24",
    },
}

GLOSSARY: dict[str, values.Report] = {
    "unit_diagram": {
        "term": "unit diagram",
        "definition": (
            "One unit's planned day: revenue services chained "
            "with turnarounds, empty-stock moves, stabling and "
            "maintenance. One live base diagram per unit per date."
        ),
        "register": "unit_diagrams",
        "command": "diagram list --on DATE",
    },
    "diagram_leg": {
        "term": "diagram leg",
        "definition": (
            "One chained step of a diagram -- service, empty, "
            "turnaround, stabling or maintenance -- departing "
            "where the previous leg arrived."
        ),
        "register": "diagram_legs",
        "command": "diagram show DIAREF",
    },
    "turnaround": {
        "term": "turnaround",
        "definition": (
            "Time at a station between arriving on one service "
            "and departing on the next; back-to-back services "
            "must leave at least the diagram's minimum."
        ),
        "register": "diagram_legs",
        "command": "diagram standards --standard turnaround",
    },
    "empty_stock": {
        "term": "empty stock move",
        "definition": (
            "A unit running without passengers between stations "
            "to reach its next service or depot; empty distance "
            "counts against diagram efficiency."
        ),
        "register": "diagram_legs",
        "command": "diagram efficiency DIAREF",
    },
    "maintenance_window": {
        "term": "maintenance window",
        "definition": (
            "A booked depot span -- exam, repair, fuel, wash or "
            "clean -- a diagram must not work through; hard "
            "windows may not overlap for one unit."
        ),
        "register": "maintenance_windows",
        "command": "diagram windows --on DATE",
    },
    "set_swap": {
        "term": "set swap",
        "definition": (
            "One unit stepping up for another on a service, "
            "planned with frozen seat figures then applied to "
            "the formation in one transaction."
        ),
        "register": "diagram_swaps",
        "command": "diagram swaps --on DATE",
    },
    "short_formation": {
        "term": "short formation",
        "definition": (
            "A service fielding fewer seats than planned, with "
            "cause, mitigation and passenger notice recorded; a "
            "full formation cannot be recorded as short."
        ),
        "register": "short_formations",
        "command": "diagram shorts --on DATE",
    },
    "contingency_diagram": {
        "term": "contingency diagram",
        "definition": (
            "A diagram declared against a disruption, replacing "
            "the base plan for that unit-day while the blockage "
            "lasts; it must name its disruption."
        ),
        "register": "unit_diagrams",
        "command": "diagram contingency --on DATE",
    },
    "crew_link": {
        "term": "crew link",
        "definition": (
            "A crew member tied to a span of diagram legs in "
            "their own role, judged against the service roster "
            "and station qualifications."
        ),
        "register": "diagram_crew_links",
        "command": "diagram crew-linkage DIAREF",
    },
    "step_up": {
        "term": "step up",
        "definition": (
            "A spare unit taking over a service from the "
            "diagrammed unit, recorded as a set swap with the "
            "reason and seat change frozen at planning."
        ),
        "register": "diagram_swaps",
        "command": "diagram swaps --status planned",
    },
    "seat_kilometres": {
        "term": "seat-kilometres",
        "definition": (
            "Planned seats multiplied by service-leg distance, "
            "the capacity a diagram offers over its day; short "
            "formations are seat-kilometres promised but not "
            "fielded."
        ),
        "register": "diagram_legs",
        "command": "diagram efficiency DIAREF",
    },
    "utilisation": {
        "term": "utilisation",
        "definition": (
            "Revenue minutes as a share of diagram span, "
            "derived from legs; idle, stabling and empty time "
            "all count against it."
        ),
        "register": "diagram_legs",
        "command": "diagram efficiency-day --on DATE",
    },
}


def _standards_table() -> dict[str, values.Report]:
    """Enforced diagram numbers, read from the modules enforcing them."""
    return {
        "turnaround": {
            "standard": "minimum turnaround",
            "default_min": diagrams.DEFAULT_MIN_TURNAROUND_MIN,
            "max_min": diagrams.MAX_MIN_TURNAROUND_MIN,
            "note": "Back-to-back services leave at least the diagram minimum.",
        },
        "leg_kinds": {
            "standard": "diagram leg kinds",
            "kinds": list(diagrams.LEG_KINDS),
            "note": "Service legs take window and ends from the timetable.",
        },
        "window_kinds": {
            "standard": "maintenance window kinds",
            "kinds": list(diagram_feasibility.WINDOW_KINDS),
            "hard_kinds": ["exam", "repair"],
            "note": "Hard windows take the unit out of traffic and may not overlap.",
        },
        "diagram_kinds": {
            "standard": "diagram kinds",
            "kinds": list(diagrams.DIAGRAM_KINDS),
            "note": "Contingency diagrams must name their disruption.",
        },
        "swap_reasons": {
            "standard": "set swap reasons",
            "reasons": list(diagram_swaps.SWAP_REASONS),
            "note": "Seat figures freeze at planning, before the exchange.",
        },
        "short_causes": {
            "standard": "short formation causes",
            "causes": list(diagram_swaps.SHORT_CAUSES),
            "mitigations": list(diagram_swaps.SHORT_MITIGATIONS),
            "note": "Actual seats are strictly below planned by construction.",
        },
        "leg_clock": {
            "standard": "diagram leg clock",
            "max_min": 2879,
            "note": (
                "Leg minutes run past midnight to 47:59, so an "
                "overnight diagram stays one dated plan instead "
                "of splitting at midnight."
            ),
        },
        "crew_linkage": {
            "standard": "crew linkage",
            "note": (
                "Every revenue leg needs a linked driver who is "
                "rostered on that service and qualified for both "
                "of its endpoints; conductors link the same way "
                "but never substitute for the driver."
            ),
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards_table)
serving.install(globals())

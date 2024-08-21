"""Wagon fleet and terminal handbook, glossary and standards.

Planners, terminal staff and customers share words -- cycle time,
demurrage, segregation, barrier wagon, service level -- that must
mean one thing when a wagon is argued over. Each handbook topic
states the working method, each glossary term is pinned to the
meaning the code enforces, and each standard is read back from the
domain constants themselves, so guidance and refusal stay aligned.
"""

from __future__ import annotations

import railora.dangerous_goods as dangerous_goods
import railora.freight_sla as freight_sla
import railora.reference_table as reference_table
import railora.terminal_ops as terminal_ops
import railora.values as values
import railora.wagon_cycles as wagon_cycles
import railora.wagon_inspections as wagon_inspections
import railora.wagons as wagons

HANDBOOK: dict[str, values.Report] = {
    "registering_a_wagon": {
        "title": "Registering a wagon in the fleet",
        "guidance": (
            "A wagon unit gains one profile: type, tare, volume, "
            "brake and coupler, loading gauge, owner, permitted "
            "hazards and inspection interval. The permit can only "
            "narrow what the type may carry -- a tank may take "
            "flammable liquid, an open wagon may not -- and a "
            "volume type must state its volume."
        ),
        "command": (
            "wagon register WAG1 --type tank --tare-kg 24000 "
            "--volume-litres 60000 --hazards none,flammable"
        ),
    },
    "judging_compatibility": {
        "title": "Judging whether a wagon may take a load",
        "guidance": (
            "Compatibility answers whole: status, capacity, hazard "
            "suitability and permit, brake and coupler mating, "
            "gauge and loading gauge, every problem named at once. "
            "Dual-braked wagons run in either brake system; "
            "buckeye and automatic couplers mate, bar only to "
            "itself. Assignment refuses on the same list."
        ),
        "command": (
            "wagon compatibility WAG1 --hazard flammable "
            "--weight-kg 40000 --brake air --gauge-mm 1435"
        ),
    },
    "keeping_a_wagon_fit": {
        "title": "Inspections, defects and detentions",
        "guidance": (
            "The latest inspection governs and its next-due date "
            "counts from the profile interval. Defects carry a "
            "severity clock -- critical a day, major a fortnight, "
            "minor sixty days -- and close rectified only with "
            "evidence. A detention holds the wagon whoever imposed "
            "it, until a dated release. Any of the three can make "
            "a wagon unfit to assign."
        ),
        "command": (
            "wagon inspect WAG1 --kind periodic --on 2022-12-01 --inspector pat --result pass"
        ),
    },
    "planning_assignments": {
        "title": "Loaded and empty assignments",
        "guidance": (
            "An assignment is one wagon between two terminals, "
            "loaded for a customer or empty on repositioning. "
            "Planning judges compatibility, fitness on the "
            "departure day and the wagon's diary; the lifecycle "
            "stamps actual departure, arrival and release, which "
            "judge transit, dwell, lateness and demurrage."
        ),
        "command": (
            "wagon assign WAG1 ALPT CRDT --load-state loaded "
            "--commodity diesel --hazard flammable --weight-kg 40000 "
            "--depart 2022-12-24 --arrive 2022-12-25 --customer ACME"
        ),
    },
    "reading_cycle_times": {
        "title": "Cycle times and empty running",
        "guidance": (
            "A wagon's cycle reads from its released legs: loaded "
            "days, empty days, terminal dwell and turnaround "
            "between release and next departure. Empty running is "
            "stated as a share of legs and of days per wagon and "
            "per corridor, because repositioning is a planning "
            "cost, not a footnote."
        ),
        "command": "wagon cycle WAG1 --from 2022-12-01 --to 2022-12-31",
    },
    "working_a_terminal": {
        "title": "Handling slots and shunting links",
        "guidance": (
            "Slots are the terminal diary: dated windows with a "
            "wagon capacity that bookings consume without "
            "overbooking or double-booking a wagon. Shunting "
            "links join terminal to depot with capacity and length "
            "limits; jobs name a qualified driver and shunter and "
            "are authorised by a second person."
        ),
        "command": (
            "wagon slot-create ALPT --on 2022-12-24 --start 08:00 "
            "--end 12:00 --kind loading --capacity 6"
        ),
    },
    "charging_demurrage": {
        "title": "Demurrage after arrival",
        "guidance": (
            "Free days run from arrival, then a daily rate until "
            "release. Assessment happens once, on release, with "
            "the amount frozen; waiving takes a second person and "
            "a reason, disputing and settling are explicit. A "
            "quote judges an unreleased wagon as of a stated day "
            "without assessing it."
        ),
        "command": "wagon demurrage-assess WAS0123ABCD --free-days 2 --rate 25.00",
    },
    "segregating_dangerous_goods": {
        "title": "Dangerous-goods segregation",
        "guidance": (
            "Rules are data: a pair is forbidden in one consist or "
            "needs a stated number of barrier wagons between them. "
            "Consists are judged in order, loads by membership, "
            "and placarding -- the wagon's own hazard permit -- is "
            "judged beside both, from the same rule register."
        ),
        "command": "wagon dg-check-load LD0123ABCD",
    },
    "promising_service_levels": {
        "title": "Freight customer service levels",
        "guidance": (
            "A promise names a customer, a metric -- on-time "
            "percent, transit days, wagon supply -- a target in "
            "tenths and money per whole point of miss or beat. "
            "Assessment measures the period from the assignments "
            "themselves, sample stated, and freezes the money."
        ),
        "command": (
            "wagon sla-create ACME --metric on_time_percent "
            "--target 95.0 --from 2022-01-01 --to 2022-12-31 "
            "--penalty 50.00 --bonus 10.00"
        ),
    },
    "the_period_digest": {
        "title": "Utilisation, availability and the digest",
        "guidance": (
            "Utilisation counts loaded, empty, dwell, detained "
            "and idle days inside the window per wagon, type and "
            "owner. Availability answers today with every reason "
            "a wagon may not be assigned. The digest gathers "
            "fleet, fitness, segregation, demurrage and service "
            "levels into one attention list, worst first."
        ),
        "command": "wagon digest --from 2022-12-01 --to 2022-12-31 --on 2022-12-31",
    },
}

GLOSSARY: dict[str, values.Report] = {
    "wagon_profile": {
        "term": "wagon profile",
        "definition": (
            "The fleet register row behind a wagon unit: type, "
            "tare, volume, brake, coupler, loading gauge, owner, "
            "permitted hazards and inspection interval."
        ),
    },
    "tare": {
        "term": "tare",
        "definition": "The wagon's own weight; tare plus capacity is its gross weight.",
    },
    "loading_gauge": {
        "term": "loading gauge",
        "definition": (
            "The clearance envelope the wagon fits; a route judged for another gauge refuses it."
        ),
    },
    "compatibility": {
        "term": "compatibility",
        "definition": (
            "The whole judgement that a wagon may take a load in "
            "a train: capacity, hazard, brake, coupler and gauge, "
            "every problem named."
        ),
    },
    "detention": {
        "term": "detention",
        "definition": (
            "A hold on a wagon by a named authority -- defect, "
            "customs, documentation -- barring assignment until "
            "a dated release."
        ),
    },
    "assignment": {
        "term": "assignment",
        "definition": (
            "One loaded or empty movement of one wagon between "
            "two terminals, planned and then actual-dated."
        ),
    },
    "cycle_time": {
        "term": "cycle time",
        "definition": (
            "Loaded plus empty transit and terminal dwell over a "
            "wagon's released legs, with turnaround between them."
        ),
    },
    "empty_running": {
        "term": "empty running",
        "definition": (
            "Legs or days a wagon moves without a load, stated "
            "as a share so repositioning cost is visible."
        ),
    },
    "handling_slot": {
        "term": "handling slot",
        "definition": (
            "A dated terminal window with a wagon capacity for "
            "loading, unloading, inspection or shunting."
        ),
    },
    "shunting_link": {
        "term": "shunting link",
        "definition": (
            "The connection between a terminal and a depot or "
            "siding, with wagon capacity and length limits."
        ),
    },
    "demurrage": {
        "term": "demurrage",
        "definition": (
            "The daily charge after free days between a wagon's "
            "arrival and its release, assessed once and frozen."
        ),
    },
    "segregation": {
        "term": "segregation",
        "definition": (
            "The rule that two hazard classes are forbidden in "
            "one consist or need barrier wagons between them."
        ),
    },
    "barrier_wagon": {
        "term": "barrier wagon",
        "definition": (
            "A wagon standing between two dangerous-goods wagons to satisfy a separation rule."
        ),
    },
    "placarding": {
        "term": "placarding",
        "definition": (
            "The wagon's own permit for the hazard class it carries, judged beside segregation."
        ),
    },
    "service_level": {
        "term": "service level",
        "definition": (
            "A measured promise to a freight customer with money per whole point of miss or beat."
        ),
    },
    "utilisation": {
        "term": "utilisation",
        "definition": (
            "Loaded days as a share of the window, per wagon, "
            "type and owner, with empty and detained days apart."
        ),
    },
}


def _standards() -> dict[str, values.Report]:
    """Wagon and terminal limits read back from the domain constants."""
    return {
        "wagon_types": {
            "standard": "wagon types",
            "value": ", ".join(wagons.WAGON_TYPES),
            "unit": "codes",
            "note": "each type bounds the hazards it may carry",
        },
        "brake_systems": {
            "standard": "brake systems",
            "value": ", ".join(wagons.BRAKE_SYSTEMS),
            "unit": "codes",
            "note": "dual-braked wagons run in either system",
        },
        "inspection_interval": {
            "standard": "default inspection interval",
            "value": wagons.DEFAULT_INSPECTION_INTERVAL_DAYS,
            "unit": "days",
            "note": "a profile may state its own interval",
        },
        "defect_clocks": {
            "standard": "defect due clocks",
            "value": ", ".join(
                f"{severity} {days}d"
                for severity, days in wagon_inspections.DEFECT_DUE_DAYS.items()
            ),
            "unit": "days",
            "note": "a stated due date may only tighten the clock",
        },
        "assignment_states": {
            "standard": "assignment lifecycle",
            "value": ", ".join(wagon_cycles.ASSIGNMENT_STATUSES),
            "unit": "codes",
            "note": "actual dates stamp departure, arrival, release",
        },
        "slot_kinds": {
            "standard": "handling slot kinds",
            "value": ", ".join(terminal_ops.SLOT_KINDS),
            "unit": "codes",
            "note": "same-kind windows at a terminal may not overlap",
        },
        "demurrage_defaults": {
            "standard": "demurrage free days and rate",
            "value": (
                f"{terminal_ops.DEFAULT_FREE_DAYS} free days, "
                f"{values.format_money(terminal_ops.DEFAULT_RATE_CENTS_PER_DAY)} per day"
            ),
            "unit": "days and USD",
            "note": "assessment may state its own free days and rate",
        },
        "hazard_classes": {
            "standard": "dangerous-goods classes",
            "value": ", ".join(dangerous_goods.DANGEROUS_CLASSES),
            "unit": "codes",
            "note": "segregation rules judge pairs of these",
        },
        "sla_metrics": {
            "standard": "service level metrics",
            "value": ", ".join(freight_sla.METRICS),
            "unit": "codes",
            "note": "targets and measurements are exact tenths",
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())

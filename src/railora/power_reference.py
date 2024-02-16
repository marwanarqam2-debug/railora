"""Power handbook, glossary and standards: guidance as enforced.

Operators, possession planners and drivers share words -- isolation,
earthing, neutral section, firm capacity -- that must mean one
thing when a section is made safe to work on. The handbook states
the working method per topic, the glossary pins each term to the
meaning the code enforces, and the standards read the enforced
constants back out of the domain modules, so published guidance
and refused behaviour cannot drift apart.
"""

from __future__ import annotations

from railora import power_capacity, reference_table, values

HANDBOOK: dict[str, values.Report] = {
    "registering_supply": {
        "title": "Registering feeders and electrical sections",
        "guidance": (
            "Register the feeder at its station first, stating supply "
            "voltage, total capacity and firm N-1 capacity. Then lay "
            "each electrical section over its track section between "
            "measured chainages: overhead sections state contact "
            "height, third-rail sections do not, and a neutral "
            "section states no supply at all because it is dead. A "
            "live section's voltage must match its feeder, and two "
            "live sections of one kind may not overlap -- overlapping "
            "supplies are how a pantograph bridges two feeders."
        ),
        "command": "power feeder-add FDR1 --name NAME --station ALP "
        "--voltage-v 25000 --capacity-kw 20000 --firm-kw 12000",
    },
    "isolation_permits": {
        "title": "Isolation and earthing permits",
        "guidance": (
            "Request the permit against the electrical section and "
            "the possession that closes its track section. A second "
            "person approves it. It goes active only with earth "
            "points applied while the possession is approved or "
            "active, and activating isolates the section. Surrender "
            "is by someone other than who activated it; surrendering "
            "the last active permit re-energises the section unless "
            "a power event still darkens it. Nobody re-energises "
            "over a live permit -- the software refuses, as the "
            "rule book does."
        ),
        "command": "power permit-request OLE1 3 --reason TEXT",
    },
    "dewirement_and_trips": {
        "title": "Dewirement, trips and outages",
        "guidance": (
            "Record the event against the electrical section that "
            "suffered it, with severity, delay and the incident or "
            "disruption it caused. Dewirement, outage and arc flash "
            "take the section dark; trips and kindred damage degrade "
            "it. Investigate, then restore with the date and minute "
            "power returned -- outage minutes are derived, never "
            "typed. Restoring the last darkening event re-energises "
            "unless a permit still holds the section earthed."
        ),
        "command": "power event OLE1 --kind dewirement --date DATE --at HH:MM "
        "--severity critical --description TEXT",
    },
    "capacity_planning": {
        "title": "Demand against capacity",
        "guidance": (
            "Demand is the published timetable's rated power: every "
            "electric unit states rated kilowatts, and peak demand "
            "on a feeder is the largest simultaneous sum over its "
            "sections in one minute. Judge the peak against firm "
            "N-1 capacity, not the headline figure -- a feeder that "
            "only copes with every transformer in service is a "
            "feeder one fault from darkness. Units stating no rated "
            "power are counted as unknown demand, never as zero."
        ),
        "command": "power capacity-board --on DATE",
    },
    "degraded_working": {
        "title": "Power-outage degraded working",
        "guidance": (
            "The degraded board lists every section that cannot take "
            "full electric service -- isolated, degraded, or fed by "
            "an offline feeder -- with the permits and open events "
            "holding it there and the working rule that follows: no "
            "electric trains where the section is dark, reduced "
            "current and staggered departures where it is merely "
            "degraded. Diesel substitution is planned from this "
            "board, not improvised at the platform."
        ),
        "command": "power degraded --on DATE",
    },
    "pantograph_care": {
        "title": "Pantograph and carbon inspection",
        "guidance": (
            "Measure carbon-strip thickness in tenths of a "
            "millimetre and uplift force in newtons. Under 3.0mm of "
            "carbon the result is fail and the unit leaves service "
            "in the same transaction; under 6.0mm, or uplift outside "
            "60-140N, it is monitor at best. The stated result may "
            "be stricter than the measurements require, never laxer. "
            "Pass earns ninety days, monitor thirty, fail none -- a "
            "failed collector is due now."
        ),
        "command": "power pantograph EMU1 --date DATE --inspector NAME "
        "--carbon-tenths-mm 85 --uplift-n 90 --condition good --result pass",
    },
    "regen_accounting": {
        "title": "Regenerative-braking energy accounting",
        "guidance": (
            "Consumption records freeze gross and regenerated "
            "milli-kWh per service. The regen account sums them by "
            "unit over a range, states the regenerated share, and "
            "prices the credit at the current electric rate with "
            "the rate named in the answer, so periods stay "
            "comparable when the tariff moves. Credit is only ever "
            "accepted from electric units fitted for regenerative "
            "braking, at record time."
        ),
        "command": "power regen --from DATE --to DATE",
    },
    "clearance": {
        "title": "Electrical clearance against structures",
        "guidance": (
            "An overhead contact wire must pass under every "
            "structure overlapping its span with at least 200mm to "
            "spare. The clearance check names each overlapping "
            "tunnel, bridge or viaduct, its stated clearance and "
            "the margin; a structure stating no clearance does not "
            "clear by silence. Third-rail and neutral sections have "
            "no wire to clear and say so."
        ),
        "command": "power clearance OLE1",
    },
}

GLOSSARY: dict[str, values.Report] = {
    "feeder_station": {
        "term": "feeder station",
        "definition": (
            "The grid connection at a station supplying electrical "
            "sections at a stated voltage, with total and firm "
            "capacity; retiring one still feeding sections is refused."
        ),
        "register": "feeder_stations",
        "command": "power feeders",
    },
    "firm_capacity": {
        "term": "firm capacity",
        "definition": (
            "Capacity remaining with the largest transformer out of "
            "service (N-1); peak demand is judged against this "
            "figure first, because it is the supply that survives "
            "one fault."
        ),
        "register": "feeder_stations",
        "command": "power feeder-demand FDR1 --on DATE",
    },
    "electrical_section": {
        "term": "electrical section",
        "definition": (
            "A length of overhead line, third rail or neutral gap "
            "over one track section between two chainages, fed by "
            "exactly one feeder unless neutral."
        ),
        "register": "electrical_sections",
        "command": "power sections",
    },
    "neutral_section": {
        "term": "neutral section",
        "definition": (
            "The dead gap between two supplies where trains coast "
            "through; it carries no feeder, voltage or current by "
            "construction and needs no isolation permit."
        ),
        "register": "electrical_sections",
        "command": "power section-show NEU1",
    },
    "isolation_permit": {
        "term": "isolation permit",
        "definition": (
            "Second-person-approved authority to isolate and earth "
            "an electrical section under a possession; activation "
            "needs earth points, surrender is by another person, "
            "and re-energising over a live permit is refused."
        ),
        "register": "isolation_permits",
        "command": "power permits",
    },
    "earthing": {
        "term": "earthing",
        "definition": (
            "Applying earth points to an isolated section so any "
            "stray or restored supply goes to ground, not through "
            "the gang; a permit cannot go active without them."
        ),
        "register": "isolation_permits",
        "command": "power permit-activate IPREF --earth-points 2 --on DATE --at HH:MM",
    },
    "dewirement": {
        "term": "dewirement",
        "definition": (
            "The contact wire coming down or being pulled from its "
            "registration, usually by a damaged pantograph; it "
            "takes the section dark until restored."
        ),
        "register": "power_events",
        "command": "power events --kind dewirement",
    },
    "trip": {
        "term": "trip",
        "definition": (
            "A feeder breaker opening on fault current; the section "
            "degrades rather than darkens while the cause is found, "
            "and repeated trips are an event profile, not bad luck."
        ),
        "register": "power_events",
        "command": "power events --kind trip",
    },
    "contact_height": {
        "term": "contact height",
        "definition": (
            "Height of the overhead contact wire above rail, in "
            "millimetres; structures over the span must clear it "
            "by at least 200mm."
        ),
        "register": "electrical_sections",
        "command": "power clearance OLE1",
    },
    "carbon_strip": {
        "term": "carbon strip",
        "definition": (
            "The sacrificial carbon contact on a pantograph head, "
            "measured in tenths of a millimetre; under 3.0mm the "
            "unit fails inspection and leaves service."
        ),
        "register": "pantograph_inspections",
        "command": "power pantograph-due --on DATE",
    },
    "rated_power": {
        "term": "rated power",
        "definition": (
            "A unit's stated traction power in kilowatts; peak "
            "feeder demand sums it over simultaneous services, and "
            "an unstated rating counts as unknown, never zero."
        ),
        "register": "stock_units",
        "command": "power capacity-board --on DATE",
    },
    "regen_credit": {
        "term": "regenerative credit",
        "definition": (
            "Energy returned to the supply by regenerative braking, "
            "netted against consumption at record time and priced "
            "in the regen account at the current electric rate."
        ),
        "register": "energy_consumption",
        "command": "power regen --from DATE --to DATE",
    },
}


def handbook_topics() -> list[str]:
    """Power handbook topic keys in teaching order."""
    return list(HANDBOOK)


def handbook_entry(topic: str) -> values.Report:
    """One power handbook entry by key."""
    return reference_table.entry(HANDBOOK, topic, field="topic", key_name="topic")


def handbook() -> values.Report:
    """The whole power handbook, topics and entries together."""
    return reference_table.whole(HANDBOOK, field="topic", key_name="topic", list_name="topics")


def handbook_search(word: str) -> values.Report:
    """Power handbook entries mentioning a word."""
    return reference_table.handbook_search(HANDBOOK, word)


def glossary_terms() -> list[str]:
    """Power glossary term keys in teaching order."""
    return list(GLOSSARY)


def glossary_entry(term: str) -> values.Report:
    """One power glossary entry by key."""
    return reference_table.entry(GLOSSARY, term, field="term", key_name="key")


def glossary() -> values.Report:
    """The whole power glossary, terms and entries together."""
    return reference_table.whole(GLOSSARY, field="term", key_name="key", list_name="terms")


def glossary_search(word: str) -> values.Report:
    """Power glossary entries mentioning a word."""
    return reference_table.glossary_search(GLOSSARY, word)


def _standards_table() -> dict[str, values.Report]:
    """Enforced power numbers, read from the modules that enforce them."""
    return {
        "pantograph_carbon": {
            "standard": "pantograph carbon",
            "fail_below_tenths_mm": power_capacity.CARBON_FAIL_TENTHS,
            "monitor_below_tenths_mm": power_capacity.CARBON_MONITOR_TENTHS,
            "note": "Under 3.0mm fails and removes the unit; under 6.0mm monitors.",
        },
        "pantograph_uplift": {
            "standard": "pantograph uplift",
            "min_n": power_capacity.UPLIFT_MIN_N,
            "max_n": power_capacity.UPLIFT_MAX_N,
            "note": "Uplift outside 60-140N monitors at best, whatever the carbon.",
        },
        "pantograph_intervals": {
            "standard": "pantograph intervals",
            "days": dict(power_capacity.RESULT_INTERVAL_DAYS),
            "note": "Pass ninety days, monitor thirty, fail due now.",
        },
        "electrical_clearance": {
            "standard": "electrical clearance",
            "min_margin_mm": 200,
            "note": "Contact wire to structure soffit, judged per overlapping structure.",
        },
        "permit_earthing": {
            "standard": "permit earthing",
            "min_earth_points": 1,
            "note": "No earth points, no active permit; approval and surrender "
            "are second-person acts.",
        },
    }


def standard_names() -> list[str]:
    """Power standard keys in teaching order."""
    return list(_standards_table())


def standard(name: str) -> values.Report:
    """One power standard by key."""
    return reference_table.entry(_standards_table(), name, field="standard", key_name="key")


def standards() -> values.Report:
    """Every enforced power standard together."""
    return reference_table.whole(
        _standards_table(), field="standard", key_name="key", list_name="standards"
    )


def standard_search(word: str) -> values.Report:
    """Power standards mentioning a word."""
    return reference_table.search(
        _standards_table(),
        word,
        field="standard",
        key_name="key",
        search_fields=("standard", "note"),
        noun="standard",
    )

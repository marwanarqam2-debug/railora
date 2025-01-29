"""Crossing glossary: the words the register uses, defined once.

Operators, assessors and road authorities argue past each other
when the same word means different things on each side of the
fence. This glossary states the register's meaning for each term
it uses, so an assessment recommendation, a proposal title and a
handbook topic all point at the same thing.
"""

from __future__ import annotations

from railora import reference_table, values
from railora.crossing_glossary_terms import MORE_TERMS
from railora.errors import ValidationError

# key -> (term, definition, see also)
_BASE_TERMS: dict[str, tuple[str, str, str]] = {
    "active_crossing": (
        "active crossing",
        (
            "A crossing that warns road users with lights, bells or barriers when "
            "a train approaches, rather than relying on sighting alone."
        ),
        "passive crossing, protection",
    ),
    "passive_crossing": (
        "passive crossing",
        (
            "A crossing with signs and sighting only; the road user judges the "
            "gap, so sight distance carries the whole safety case."
        ),
        "sight distance, traffic moment",
    ),
    "traffic_moment": (
        "traffic moment",
        (
            "Trains a day multiplied by road vehicles a day: the exposure measure "
            "that ranks crossings and drives the protection standard."
        ),
        "risk assessment, protection standard",
    ),
    "sight_distance": (
        "sight distance",
        (
            "How far along the line a road user at the decision point can see an "
            "approaching train, measured in metres."
        ),
        "required sight distance, sighting triangle",
    ),
    "required_sight_distance": (
        "required sight distance",
        (
            "Nine seconds of train approach at line speed, in metres; the "
            "yardstick a measured sight distance is judged against."
        ),
        "sight distance, shortfall",
    ),
    "shortfall": (
        "sighting shortfall",
        (
            "Required sight distance minus measured sight distance; positive "
            "means the road user gets less warning than line speed demands."
        ),
        "vegetation, blind crossing",
    ),
    "sighting_triangle": (
        "sighting triangle",
        (
            "The triangle between road approach, decision point and line along "
            "which vegetation must stay below knee height."
        ),
        "vegetation clearance, lineside inspection",
    ),
    "protection": (
        "protection",
        (
            "What is fitted to warn or stop road traffic: passive, lights, bells, "
            "lights with bells, or barriers, in rising order."
        ),
        "protection standard, gap",
    ),
    "degraded_working": (
        "degraded working",
        (
            "The stated arrangement covering the road while crossing kit has "
            "failed, such as an attendant posted or trains cautioned."
        ),
        "kit failure, attendant",
    ),
    "kit_failure": (
        "kit failure",
        (
            "A barrier, light or bell failure event; it must name kit actually "
            "fitted and degrades the crossing until cleared and restored."
        ),
        "degraded working, kit reliability",
    ),
    "misuse": (
        "misuse",
        (
            "Road behaviour that defeats the crossing: zigzagging barriers, "
            "stopping on the crossing, ignoring lights or gates."
        ),
        "misuse profile, near miss",
    ),
    "near_miss": (
        "near miss",
        (
            "An event that would have been a collision without luck or braking; "
            "major by severity floor and treble-weighted in hotspots."
        ),
        "collision, hotspot",
    ),
    "risk_band": (
        "risk band",
        (
            "Low, medium, high or intolerable, from the assessment score; the "
            "band sets the review clock and recommendation duty."
        ),
        "risk assessment, review clock",
    ),
    "review_clock": (
        "review clock",
        (
            "Days until the next assessment is due: 365 low, 180 medium, 90 high, "
            "30 intolerable, counted from assessment date."
        ),
        "risk register, overdue review",
    ),
    "proposal": (
        "proposal",
        (
            "A priced closure, upgrade, bridge, underpass or diversion, decided "
            "by a second person and completed in one transaction."
        ),
        "payback, portfolio",
    ),
    "payback": (
        "payback years",
        (
            "Proposal cost divided by annual benefit; the simple years until "
            "stated benefit repays stated cost, before discounting."
        ),
        "net present value, benefit-cost ratio",
    ),
    "net_present_value": (
        "net present value",
        (
            "Annual benefit discounted over a stated horizon at a stated rate, "
            "minus cost; positive means worth funding on its numbers."
        ),
        "portfolio ranking, discounted payback",
    ),
    "lineside": (
        "lineside",
        (
            "The boundary strip beside the line: fencing, boundary markers and "
            "vegetation, inspected by measured stretch and side."
        ),
        "remedial work, boundary",
    ),
    "remedial_work": (
        "remedial work",
        (
            "Dated repair debt from a lineside inspection worse than good, due in "
            "ninety, thirty or seven days by condition grade."
        ),
        "remedial ageing, condition grade",
    ),
    "condition_grade": (
        "condition grade",
        (
            "Good, fair, poor or critical, judged at inspection; good means no "
            "defects, anything worse names them and carries a due date."
        ),
        "remedial work, inspection",
    ),
    "trespass": (
        "trespass report",
        (
            "Unauthorised presence or interference at a measured position: "
            "trespass, vandalism, near miss, gate left open, livestock or debris."
        ),
        "hotspot, fencing standard",
    ),
    "hotspot": (
        "trespass hotspot",
        (
            "A bucket along a section whose weighted report score reaches five, "
            "near misses counting treble; where fencing money works hardest."
        ),
        "trespass report, bucket",
    ),
    "attendant": (
        "crossing attendant",
        (
            "A person posted to protect the road while kit is degraded, sighting "
            "is blind, or a possession isolates the barriers."
        ),
        "degraded working, blind crossing",
    ),
    "blind_crossing": (
        "blind crossing",
        (
            "A passive crossing in fog, snow or rain whose effective sighting "
            "falls below half of required; treated as no sighting at all."
        ),
        "weather watch, effective sighting",
    ),
    "effective_sighting": (
        "effective sighting",
        (
            "The lesser of register sight distance and weather visibility on the "
            "day; what the road user actually gets."
        ),
        "blind crossing, weather history",
    ),
    "possession_impact": (
        "possession impact",
        (
            "Crossings on a possessed section, vehicles affected by closure "
            "minutes, and whether diversion signing or an attendant is expected."
        ),
        "possession, diversion",
    ),
    "overlap": (
        "signal overlap",
        (
            "The safety distance beyond a signal kept clear for a train that "
            "overruns; a crossing inside it is protected by that signal."
        ),
        "protecting signals, route watch",
    ),
    "route_watch": (
        "route watch",
        (
            "Interlocking routes set over live crossings on a day, naming "
            "crossings whose failed kit leaves the road unprotected."
        ),
        "overlap, degraded cover",
    ),
    "audit_finding": (
        "audit finding",
        (
            "A derived disagreement between registers, such as degraded without "
            "an open kit failure; it clears when the record is put right."
        ),
        "cross-register audit, risk register",
    ),
    "closure_cost": (
        "closure cost",
        (
            "Road time priced from diverted vehicle-minutes at a stated value of "
            "time, annual and over a stated horizon."
        ),
        "proposal, diversion minutes",
    ),
    "fencing_standard": (
        "fencing standard",
        (
            "Fence type, height, inspection interval, failure mode and remedial "
            "days expected beside each neighbouring land use."
        ),
        "boundary, livestock",
    ),
}

_TERMS = reference_table.merge_shelves(_BASE_TERMS, MORE_TERMS)


def _entry(key: str) -> values.Report:
    term, definition, see_also = _TERMS[key]
    return {"key": key, "term": term, "definition": definition, "see_also": see_also}


def glossary_terms() -> list[str]:
    """Every glossary term key, alphabetical for stable answers."""
    return sorted(_TERMS)


def glossary_entry(term: str) -> values.Report:
    """One glossary definition by key or plain term, or a refusal."""
    key = term.strip().lower().replace(" ", "_").replace("-", "_")
    if key not in _TERMS:
        raise ValidationError(f"no glossary entry for {term!r}", code="glossary_term")
    return _entry(key)


def glossary_search(text: str) -> values.Report:
    """Glossary entries whose term or definition mentions the text."""
    needle = text.strip().lower()
    if not needle:
        raise ValidationError("glossary search needs text", code="glossary_search")
    found = [
        _entry(key)
        for key, (term, definition, _see) in sorted(_TERMS.items())
        if needle in term.lower() or needle in definition.lower()
    ]
    return {"search": text, "entries": found, "count": len(found)}


def glossary() -> values.Report:
    """The whole glossary in one answer, terms alphabetical."""
    return {
        "terms": glossary_terms(),
        "entries": [_entry(key) for key in glossary_terms()],
        "count": len(_TERMS),
    }

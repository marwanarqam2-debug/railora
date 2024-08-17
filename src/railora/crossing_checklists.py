"""Crossing inspection checklists: what to look at, by kind.

An inspection that depends on memory inspects what the inspector
happens to remember. These checklists state the items for each
crossing and lineside kind, with the failure each item is hunting
and the grade a bad finding usually earns, so two inspectors
walking the same stretch produce records that can be compared.
"""

from __future__ import annotations

from railora import values

# (item, failure hunted, grade a bad finding usually earns)
_ITEMS: dict[str, list[tuple[str, str, str]]] = {
    "passive": [
        (
            "sight distance both ways from decision point",
            "growth or parked vehicles shortening warning",
            "poor",
        ),
        (
            "crossbuck and give-way signs reflectorised",
            "faded signs road users stop seeing",
            "fair",
        ),
        (
            "stop line and hatching legible",
            "drivers stopping on the fouling point",
            "fair",
        ),
        (
            "surface panels level, flangeways clear",
            "trips, stalls and flangeway obstruction",
            "poor",
        ),
        (
            "gates self-closing where fitted",
            "gates left open onto the line",
            "poor",
        ),
        (
            "whistle board visible on approach",
            "trains arriving without audible warning",
            "fair",
        ),
        (
            "vegetation inside triangle below knee height",
            "sighting closing between inspections",
            "poor",
        ),
        (
            "drainage clear, no standing water on surface",
            "ice sheets and panel rot starting",
            "fair",
        ),
    ],
    "active": [
        (
            "road signals aligned, lenses clean and bright",
            "warnings drivers cannot read in sun",
            "poor",
        ),
        (
            "bell audible against peak road noise",
            "foot users crossing without warning",
            "poor",
        ),
        (
            "barrier booms straight, skirts complete",
            "duck-under misuse and faded booms",
            "poor",
        ),
        (
            "barrier machines dry, oil and fixings sound",
            "slow or failed descent under traffic",
            "critical",
        ),
        (
            "battery state and charger healthy",
            "power failure leaving no warnings",
            "critical",
        ),
        (
            "track circuits and treadles proved",
            "late or missing train detection",
            "critical",
        ),
        (
            "cabinet locks, vents and cable entries sealed",
            "water, vermin and vandal damage",
            "fair",
        ),
        (
            "road markings, stop lines and hatching legible",
            "vehicles queueing across the line",
            "fair",
        ),
        (
            "pedestrian gates and refuges unobstructed",
            "people trapped between fences",
            "poor",
        ),
        (
            "telephone or help point working where fitted",
            "stranded drivers unable to call signaller",
            "poor",
        ),
    ],
    "fencing": [
        (
            "posts sound, not rotted or leaning",
            "stock pushing through slack spans",
            "poor",
        ),
        (
            "wire tensioned, netting complete to ground",
            "lambs and dogs slipping under",
            "poor",
        ),
        (
            "mesh anti-climb where housing or school adjoins",
            "children climbing into the cess",
            "critical",
        ),
        (
            "gates hung, latched and self-closing",
            "access points left open overnight",
            "poor",
        ),
        (
            "desire lines and cut panels repaired",
            "shortcut patterns becoming habit",
            "poor",
        ),
        (
            "vegetation not loading or hiding the fence",
            "damage invisible until it fails",
            "fair",
        ),
    ],
    "boundary": [
        (
            "boundary markers present at measured positions",
            "encroachment disputes without evidence",
            "fair",
        ),
        (
            "fence on the recorded line, not moved",
            "gardens and yards creeping railway-ward",
            "poor",
        ),
        (
            "access points authorised and signed",
            "informal gates multiplying quietly",
            "poor",
        ),
        (
            "ditches and culverts clear along boundary",
            "flooding undermining fence and cess",
            "fair",
        ),
        (
            "overhanging trees assessed for fall risk",
            "storm-felled timber across the line",
            "poor",
        ),
    ],
    "vegetation": [
        (
            "sighting triangles clear at every crossing",
            "road users judging gaps they cannot see",
            "critical",
        ),
        (
            "growth height measured, not guessed",
            "hedges passing by eye in winter only",
            "fair",
        ),
        (
            "signal sighting unobstructed on approach",
            "drivers reading aspects late",
            "critical",
        ),
        (
            "cess and walkway passable for staff",
            "staff forced toward the running line",
            "poor",
        ),
        (
            "invasive species recorded by stretch",
            "knotweed and buddleia damaging structures",
            "fair",
        ),
        (
            "leaf-fall trees overhanging rails noted",
            "autumn adhesion loss at braking points",
            "fair",
        ),
    ],
    "trespass_hotspot": [
        (
            "entry point found and photographed in words",
            "repairing the wrong span of fence",
            "poor",
        ),
        (
            "fence, gate and signage walked both sides",
            "the second gap beside the first",
            "poor",
        ),
        (
            "desire line destination understood",
            "enforcement without removing the reason",
            "fair",
        ),
        (
            "lighting and sightlines for staff safety",
            "confrontations in blind corners",
            "fair",
        ),
        (
            "repeat reports linked to remedial reference",
            "hotspots reported but never owned",
            "poor",
        ),
    ],
    "winter": [
        (
            "flangeways clear of ice and packed snow",
            "wheel flanges riding over ice-bound gaps",
            "critical",
        ),
        (
            "snow banks clear of sighting triangles",
            "white walls closing road sighting from ground up",
            "poor",
        ),
        (
            "bell and light lenses free of freezing fog",
            "warnings dimmed exactly when sighting is worst",
            "poor",
        ),
        (
            "road approach braking surface gritted or signed",
            "cars sliding onto the fouling point",
            "poor",
        ),
        (
            "attendant shelter, lighting and relief roster ready",
            "degraded working abandoned in severe weather",
            "fair",
        ),
        (
            "cabinet heaters and battery state proved",
            "power failure carried by exhausted batteries",
            "critical",
        ),
    ],
}


def checklist_kinds() -> list[str]:
    """Checklist kinds available, alphabetical for stable answers."""
    return sorted(_ITEMS)


def checklist(kind: str) -> values.Report:
    """The inspection checklist for one kind, items in walk order."""
    chosen = values.require_choice(kind, tuple(_ITEMS), field="checklist kind")
    items = [
        {"item": item, "hunts": hunts, "bad_grade": grade}
        for item, hunts, grade in _ITEMS[chosen]
    ]
    return {
        "kind": chosen,
        "items": items,
        "item_count": len(items),
        "critical_items": [
            str(i["item"]) for i in items if i["bad_grade"] == "critical"
        ],
    }


def checklist_summary() -> values.Report:
    """Every checklist kind with its item and critical counts."""
    return {
        "kinds": [
            {
                "kind": kind,
                "item_count": len(items),
                "critical_count": sum(
                    1 for _i, _h, grade in items if grade == "critical"
                ),
            }
            for kind, items in sorted(_ITEMS.items())
        ],
        "total_items": sum(len(items) for items in _ITEMS.values()),
    }

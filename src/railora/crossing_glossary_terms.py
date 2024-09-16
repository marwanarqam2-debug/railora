"""Crossing glossary terms, second half: surface to freezing fog.

Split from :mod:`railora.crossing_glossary` at the seam between
the assessment vocabulary and the physical crossing -- surfaces,
signage, kit and weather -- so neither file grows past reading
size. The glossary merges both tables; order is alphabetical at
serving time, so the split changes no answer.
"""

from __future__ import annotations

# key -> (term, definition, see also)
MORE_TERMS: dict[str, tuple[str, str, str]] = {
    "surface": (
        "crossing surface",
        (
            "The panels road traffic drives over between and beside the rails: "
            "timber, concrete, rubber or asphalt, each failing differently."
        ),
        "flangeway, renewal",
    ),
    "flangeway": (
        "flangeway",
        (
            "The gap beside each rail that wheel flanges pass through; asphalt "
            "creep or ice closing it is an obstruction in waiting."
        ),
        "surface, obstruction",
    ),
    "decision_point": (
        "decision point",
        (
            "Where a road user or walker stops, clear of the line, with sighting "
            "both ways, before committing to cross."
        ),
        "pedestrian standard, sighting triangle",
    ),
    "accommodation_crossing": (
        "accommodation crossing",
        (
            "A private crossing serving one landowner, usually a farm; gates, "
            "familiarity and slow machinery are its characteristic risks."
        ),
        "gate left open, closure cost",
    ),
    "whistle_board": (
        "whistle board",
        (
            "Lineside sign telling the driver to sound the horn on approach to a "
            "crossing where sighting or use demands warning."
        ),
        "passive crossing, signage standard",
    ),
    "crossbuck": (
        "crossbuck",
        (
            "The crossed blades sign marking a level crossing to road traffic, "
            "reflectorised where there is no powered equipment."
        ),
        "signage standard, passive crossing",
    ),
    "barrier_skirt": (
        "barrier skirt",
        (
            "The hanging curtain under a barrier boom that stops pedestrians "
            "ducking under and makes the closed road read as closed."
        ),
        "barriers, misuse",
    ),
    "kit_reliability": (
        "kit reliability",
        (
            "Failures by crossing and kit kind with cleared minutes and mean "
            "restore time; the evidence base for renewal proposals."
        ),
        "kit failure, renewal",
    ),
    "band_movement": (
        "band movement",
        (
            "First assessment band against latest, per crossing: improved, "
            "worsened or unchanged, showing whether work is landing."
        ),
        "risk band, assessment history",
    ),
    "desire_line": (
        "desire line",
        (
            "The worn path showing where people actually walk, "
            "often to a fence gap or informal crossing point."
        ),
        "trespass hotspot, fencing standard",
    ),
    "cess": (
        "cess",
        (
            "The strip beside the running line where staff walk; "
            "vegetation or debris forcing staff toward trains is "
            "a lineside defect, not an inconvenience."
        ),
        "lineside inspection, vegetation",
    ),
    "fouling_point": (
        "fouling point",
        (
            "The point beyond which a road vehicle or person "
            "would be struck by a passing train; stop lines and "
            "decision points sit clear of it."
        ),
        "decision point, road markings",
    ),
    "treadle": (
        "treadle",
        (
            "A trackside device detecting a passing wheel, used "
            "to start crossing warnings or prove a train has "
            "cleared the crossing."
        ),
        "kit failure, active crossing",
    ),
    "track_circuit": (
        "track circuit",
        (
            "Electrical detection using the rails themselves to "
            "prove a section occupied; crossing warnings depend "
            "on it detecting the approaching train in time."
        ),
        "treadle, route watch",
    ),
    "sighting_board": (
        "sighting board",
        (
            "A lineside board marking where a driver or road "
            "user should be able to see a signal or crossing, "
            "used to judge vegetation clearance."
        ),
        "sighting triangle, vegetation clearance",
    ),
    "refuge": (
        "pedestrian refuge",
        (
            "A protected waiting area between road and railway "
            "where people on foot can stop clear of both "
            "traffic streams before crossing."
        ),
        "pedestrian standard, decision point",
    ),
    "skirt": (
        "barrier skirt",
        (
            "The curtain under a barrier boom discouraging "
            "pedestrians from ducking under and making the "
            "closed road read as closed."
        ),
        "barriers, misuse",
    ),
    "boom": (
        "barrier boom",
        (
            "The horizontal arm that lowers across the road; "
            "bent, faded or skirtless booms invite drivers to "
            "treat barriers as advice."
        ),
        "barrier skirt, kit reliability",
    ),
    "cabinet": (
        "crossing cabinet",
        (
            "The lineside enclosure housing crossing controls, "
            "batteries and relays; water, vermin and vandal "
            "damage inside it are inspection findings."
        ),
        "power failure, kit failure",
    ),
    "relief_attendant": (
        "relief attendant",
        (
            "The named person who takes over road protection "
            "before the first attendant tires; degraded working "
            "without relief named is incomplete."
        ),
        "attendant, degraded working",
    ),
    "possession": (
        "possession",
        (
            "Engineering occupation of a section closing it to "
            "trains; crossings inside it need road arrangements "
            "stated beside the rail closure."
        ),
        "possession impact, diversion",
    ),
    "diversion_signing": (
        "diversion signing",
        (
            "Road signs directing traffic around a closed or "
            "possessed crossing, expected where daily vehicles "
            "make an unsigned closure unsafe."
        ),
        "possession impact, closure cost",
    ),
    "mean_restore_minutes": (
        "mean restore minutes",
        (
            "Average minutes from kit failure to clearance, "
            "by crossing and kit kind; the reliability figure "
            "renewal proposals cite."
        ),
        "kit reliability, kit failure",
    ),
    "value_of_time": (
        "value of time",
        (
            "Stated cents per vehicle-hour used to price road "
            "diversion delay in closure arithmetic, named in "
            "the answer rather than hidden."
        ),
        "closure cost, diversion minutes",
    ),
    "school_run_peak": (
        "school-run peak",
        (
            "The fixed morning and afternoon hours when "
            "children cross in groups; misuse and trespass "
            "evidence is read by hour to find it."
        ),
        "misuse profile, school route",
    ),
    "harvest_trailer": (
        "harvest trailer",
        (
            "Long agricultural trailer whose length and slow "
            "pace change sighting and clearance judgement at "
            "accommodation crossings."
        ),
        "accommodation crossing, closure cost",
    ),
    "freezing_fog": (
        "freezing fog",
        (
            "Fog depositing ice on lenses, signs and surfaces "
            "while closing sighting; winter checklist weather."
        ),
        "blind crossing, weather watch",
    ),
}

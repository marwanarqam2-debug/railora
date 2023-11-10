"""Crossing and lineside standards: what good looks like, stated.

The register records what is fitted; this module states what
should be fitted, so an assessment recommendation and a proposal
can cite a standard instead of an opinion. Recommended protection
rises with the traffic moment and line speed: a quiet farm crossing
on a slow line is honestly passive, a busy road crossing a fast
line wants barriers, and the steps between are lights, then lights
with bells. Fencing standards follow the neighbouring land use --
livestock fields, housing and schools each fail differently, and
the fence that keeps sheep off the cess is not the fence that
keeps children off it. Vegetation clearance is stated as the
sighting triangle that must stay open, by approach speed, so a
lineside inspection can judge a hedge against a number.
"""

from __future__ import annotations

from railora import values
from railora.errors import ValidationError

# (traffic moment ceiling, line speed ceiling, recommended protection)
_PROTECTION_LADDER: tuple[tuple[int, int, str], ...] = (
    (500, 60, "passive"),
    (5000, 80, "lights"),
    (25000, 100, "lights_and_bells"),
    (100000, 125, "barriers"),
    (10**9, 400, "barriers"),
)

FENCING_STANDARDS: dict[str, values.Report] = {
    "livestock": {
        "fence": "post-and-wire with stock netting",
        "height_m": 1.3,
        "inspection_interval_days": 90,
        "failure_mode": "stock pushes through slack wire or a rotted post",
        "remedial_days": 7,
    },
    "housing": {
        "fence": "close-boarded or welded mesh, anti-climb",
        "height_m": 1.8,
        "inspection_interval_days": 90,
        "failure_mode": "panels kicked out for a shortcut to the shops",
        "remedial_days": 7,
    },
    "school": {
        "fence": "welded mesh, anti-climb, no footholds",
        "height_m": 2.0,
        "inspection_interval_days": 30,
        "failure_mode": "climbing and ball retrieval on the cess",
        "remedial_days": 3,
    },
    "industrial": {
        "fence": "palisade steel",
        "height_m": 2.4,
        "inspection_interval_days": 180,
        "failure_mode": "vehicle strike and cut panels for cable theft",
        "remedial_days": 14,
    },
    "open_country": {
        "fence": "post-and-wire, three strands",
        "height_m": 1.2,
        "inspection_interval_days": 180,
        "failure_mode": "deer and fallen trees taking spans down",
        "remedial_days": 30,
    },
    "station_approach": {
        "fence": "welded mesh with gates at authorised access points",
        "height_m": 1.8,
        "inspection_interval_days": 30,
        "failure_mode": "gate left open after staff access",
        "remedial_days": 3,
    },
}

# Approach speed ceiling -> sighting triangle legs (rail metres,
# road metres) that vegetation must keep clear at a passive crossing.
_CLEARANCE_LADDER: tuple[tuple[int, int, int], ...] = (
    (40, 100, 15),
    (60, 150, 20),
    (80, 200, 25),
    (100, 250, 30),
    (125, 315, 35),
    (160, 400, 40),
    (400, 600, 50),
)


def recommended_protection(traffic_moment: int, line_speed_kmh: int) -> values.Report:
    """Minimum protection the standard expects for this exposure.

    Both ceilings must hold: a quiet crossing on a fast line still
    climbs the ladder, because the one vehicle a day meets a train
    it cannot outrun, and a busy crossing on a slow line climbs it
    because the encounters are constant even if each is survivable.
    """
    moment = values.int_range(traffic_moment, "traffic_moment", 0, 10**9)
    speed = values.int_range(line_speed_kmh, "line_speed_kmh", 5, 400)
    for moment_ceiling, speed_ceiling, protection in _PROTECTION_LADDER:
        if moment <= moment_ceiling and speed <= speed_ceiling:
            return {
                "traffic_moment": moment,
                "line_speed_kmh": speed,
                "recommended_protection": protection,
                "moment_ceiling": moment_ceiling,
                "speed_ceiling_kmh": speed_ceiling,
            }
    raise ValidationError("no protection standard covers this exposure", code="crossing_standard")


def protection_gap(fitted: str, traffic_moment: int, line_speed_kmh: int) -> values.Report:
    """Fitted protection judged against the standard, gap named."""
    order = ("passive", "lights", "bells", "lights_and_bells", "barriers")
    chosen = values.require_choice(fitted, order, field="protection")
    standard = recommended_protection(traffic_moment, line_speed_kmh)
    recommended = str(standard["recommended_protection"])
    gap = order.index(recommended) - order.index(chosen)
    return {
        **standard,
        "fitted_protection": chosen,
        "gap_steps": max(0, gap),
        "meets_standard": gap <= 0,
        "verdict": (
            "meets the standard"
            if gap <= 0
            else f"{gap} step(s) below the standard; upgrade or close"
        ),
    }


def fencing_standard(land_use: str) -> values.Report:
    """The fencing standard for neighbouring land use, or a refusal."""
    chosen = values.require_choice(land_use, tuple(FENCING_STANDARDS), field="land use")
    return {"land_use": chosen, **FENCING_STANDARDS[chosen]}


def vegetation_clearance(line_speed_kmh: int) -> values.Report:
    """Sighting triangle legs vegetation must keep clear at this speed."""
    speed = values.int_range(line_speed_kmh, "line_speed_kmh", 5, 400)
    for speed_ceiling, rail_m, road_m in _CLEARANCE_LADDER:
        if speed <= speed_ceiling:
            return {
                "line_speed_kmh": speed,
                "speed_ceiling_kmh": speed_ceiling,
                "rail_leg_m": rail_m,
                "road_leg_m": road_m,
                "max_vegetation_height_cm": 60,
                "note": (
                    "growth above knee height inside the triangle is "
                    "an obstruction, however healthy the hedge looks"
                ),
            }
    raise ValidationError("no clearance standard covers this speed", code="crossing_standard")


def standards_summary() -> values.Report:
    """Every standard in one answer, for the operator handbook."""
    return {
        "protection_ladder": [
            {
                "traffic_moment_ceiling": moment,
                "line_speed_ceiling_kmh": speed,
                "recommended_protection": protection,
            }
            for moment, speed, protection in _PROTECTION_LADDER
        ],
        "fencing_land_uses": sorted(FENCING_STANDARDS),
        "clearance_speeds_kmh": [row[0] for row in _CLEARANCE_LADDER],
    }

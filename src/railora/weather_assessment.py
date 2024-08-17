"""Weather assessment thresholds: what a reading warrants.

Split from :mod:`railora.weather` (which owns the readings
register) at the seam between recording weather and judging it:
severity ranking and the threshold assessment that names the
speed limit a phenomenon warrants, a closure where running at
any speed is unsafe, or nothing where weather is merely noted.
Names are re-exported from weather, so existing callers keep
one import surface.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

_SEVERITY_RANK = {"minor": 0, "major": 1, "critical": 2}


def severity_rank(severity: str) -> int:
    """Minor/major/critical as an orderable rank, for threshold checks."""
    return _SEVERITY_RANK[severity]


def windows_overlap(first: tuple[int, int], second: tuple[int, int]) -> bool:
    """Whether two same-day minute windows share any minute."""
    return first[0] < second[1] and second[0] < first[1]


@dataclass(frozen=True)
class Assessment:
    """What a reading warrants: a limit, a closure, or merely a note."""

    limit_kmh: int | None
    closure: bool
    rationale: str


def _banded(value: int, bands: tuple[tuple[int, int], ...]) -> int | None:
    """First limit whose threshold ``value`` reaches, bands worst-first."""
    for threshold, limit in bands:
        if value >= threshold:
            return limit
    return None


def assess(
    phenomenon: str, severity: str, measures: Mapping[str, int | None]
) -> Assessment:
    """The speed the weather warrants, from its defining measurement.

    Bands are stated per phenomenon; severity then floors the answer,
    so a critical reading never warrants more than 60 km/h and a
    major one never more than 90, however mild its single measured
    number looks. Flood, extreme gust and deep snow can warrant a
    closure outright.
    """
    temp_tenths_c = measures.get("temp_tenths_c")
    gust_kmh = measures.get("gust_kmh")
    precip_tenths_mm = measures.get("precip_tenths_mm")
    snow_cm = measures.get("snow_cm")
    visibility_m = measures.get("visibility_m")
    adhesion_risk = measures.get("adhesion_risk")
    limit: int | None = None
    closure = False
    if phenomenon == "wind" and gust_kmh is not None:
        closure = gust_kmh >= 140 and severity == "critical"
        limit = _banded(gust_kmh, ((110, 40), (90, 60), (75, 80), (60, 100)))
    elif phenomenon == "fog" and visibility_m is not None:
        limit = _banded(-visibility_m, ((-50, 30), (-200, 50), (-500, 65), (-1000, 80)))
    elif phenomenon == "snow" and snow_cm is not None:
        closure = snow_cm >= 40 and severity == "critical"
        limit = _banded(snow_cm, ((30, 40), (15, 50), (5, 65), (1, 80)))
    elif phenomenon == "ice" and temp_tenths_c is not None:
        limit = _banded(-temp_tenths_c, ((50, 50), (0, 65), (-20, 80)))
    elif phenomenon == "heat" and temp_tenths_c is not None:
        limit = _banded(temp_tenths_c, ((450, 40), (400, 55), (350, 70), (320, 85)))
    elif phenomenon == "leaf_fall" and adhesion_risk is not None:
        limit = _banded(
            adhesion_risk, ((85, 45), (70, 55), (55, 65), (40, 80), (25, 95))
        )
    elif phenomenon == "rain" and precip_tenths_mm is not None:
        limit = _banded(precip_tenths_mm, ((1000, 40), (500, 55), (250, 70), (100, 85)))
    elif phenomenon == "flood":
        closure = severity == "critical" or (precip_tenths_mm or 0) >= 1500
        limit = {"minor": 50, "major": 30, "critical": 30}[severity]
    floor = {"minor": None, "major": 90, "critical": 60}[severity]
    if floor is not None:
        limit = floor if limit is None else min(limit, floor)
    if closure:
        return Assessment(
            None,
            closure=True,
            rationale=f"{phenomenon} at {severity} severity warrants closure",
        )
    if limit is None:
        return Assessment(
            None,
            closure=False,
            rationale=f"{phenomenon} noted; no restriction warranted",
        )
    return Assessment(
        limit, closure=False, rationale=f"{phenomenon} warrants at most {limit} km/h"
    )

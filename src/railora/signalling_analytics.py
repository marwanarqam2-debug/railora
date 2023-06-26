"""Further signalling analytics: severity, restoration, demand, levels.

Split from the reliability and coverage modules at the size seam:
severity weighting and restoration speed read the same failure rows
reliability ranks, while the demand map and level matrix read the
same register and fitments coverage counts. Keeping them here lets
each module stay readable whole.
"""

from __future__ import annotations

from collections import Counter
from typing import cast

from railora import records, signalling, signalling_protection, values
from railora import signalling_coverage as coverage
from railora import signalling_reliability as reliability
from railora.store import Store


def severity_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Failures by severity over a range, weighted as reliability weighs them.

    Counts alone flatter a range with one wrong-side failure and
    many intermittent ones; the weighted share states how much of
    the risk each severity actually carried, and the open column
    separates history from what is still dark tonight.
    """
    sev_start, sev_end = reliability._range(from_date, to_date)
    rows = reliability._failure_rows(store, sev_start, sev_end)
    total = len(rows)
    total_weight = sum(reliability._SEVERITY_WEIGHT[str(row["severity"])] for row in rows)
    severities: list[dict[str, object]] = []
    for name in ("critical", "major", "minor"):
        named = [row for row in rows if row["severity"] == name]
        outage = sum(reliability._outage_minutes(row, sev_end) for row in named)
        weight = reliability._SEVERITY_WEIGHT[name] * len(named)
        severities.append(
            {
                "severity": name,
                "failures": len(named),
                "share_percent": values.ratio_percent(len(named), total),
                "weighted_score": weight,
                "weighted_share_percent": values.ratio_percent(weight, total_weight),
                "open": sum(1 for row in named if row["status"] == "open"),
                "restored": sum(1 for row in named if row["status"] == "restored"),
                "outage_minutes": outage,
                "mean_outage_minutes": reliability._mean(outage, len(named)),
                "signals_affected": len({str(row["signal_code"]) for row in named}),
                "modes": records.ranked_counter(Counter(str(row["mode"]) for row in named), "mode"),
            }
        )
    open_critical = severities[0]["open"]
    return values.range_entry(
        sev_start,
        sev_end,
        failures=total,
        weighted_score=total_weight,
        severities=severities,
        dominant_severity=max(severities, key=lambda entry: cast(int, entry["failures"]))[
            "severity"
        ]
        if total
        else None,
        partial=bool(open_critical),
    )


def restoration_summary(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """How quickly failures were restored: median, quartiles and slowest.

    The mean outage hides the long tail; the median and upper
    quartile state what a typical restoration and a bad one look
    like, and the slowest named failure is the one to ask about.
    Open failures are counted separately, never averaged in as if
    their outage had already ended.
    """
    res_start, res_end = reliability._range(from_date, to_date)
    rows = reliability._failure_rows(store, res_start, res_end)
    restored = [row for row in rows if row["status"] == "restored"]
    durations = sorted(reliability._outage_minutes(row, res_end) for row in restored)

    def percentile(fraction: float) -> int | None:
        if not durations:
            return None
        index = min(len(durations) - 1, int(fraction * len(durations)))
        return durations[index]

    slowest_row = max(
        restored, key=lambda row: reliability._outage_minutes(row, res_end), default=None
    )
    within_hour = sum(1 for minutes in durations if minutes <= 60)
    within_day = sum(1 for minutes in durations if minutes <= 1440)
    by_mode: dict[str, list[int]] = {}
    for row in restored:
        by_mode.setdefault(str(row["mode"]), []).append(reliability._outage_minutes(row, res_end))
    return values.range_entry(
        res_start,
        res_end,
        failures=len(rows),
        restored=len(restored),
        still_open=len(rows) - len(restored),
        restoration_percent=values.ratio_percent(len(restored), len(rows)),
        median_minutes=percentile(0.5),
        upper_quartile_minutes=percentile(0.75),
        slowest_minutes=durations[-1] if durations else None,
        fastest_minutes=durations[0] if durations else None,
        mean_minutes=reliability._mean(sum(durations), len(durations)),
        restored_within_hour=within_hour,
        restored_within_day=within_day,
        within_hour_percent=values.ratio_percent(within_hour, len(durations)),
        slowest_failure=(
            {
                "signal": slowest_row["signal_code"],
                "mode": slowest_row["mode"],
                "severity": slowest_row["severity"],
                "reported_on": slowest_row["reported_on"],
                "minutes": reliability._outage_minutes(slowest_row, res_end),
            }
            if slowest_row is not None
            else None
        ),
        by_mode=[
            {
                "mode": mode,
                "restored": len(minutes_list),
                "mean_minutes": reliability._mean(sum(minutes_list), len(minutes_list)),
                "slowest_minutes": max(minutes_list),
            }
            for mode, minutes_list in sorted(by_mode.items())
        ],
    )


def demand_map(store: Store, *, on_date: str) -> dict[str, object]:
    """Where protection demand sits: highest level by section and station.

    A route requirement is only ever the maximum over the places a
    service passes; this map states that maximum place by place, so
    the one section demanding ETCS is visible before a diagram is
    planned around stock that cannot cover it.
    """
    demand_day = values.on_day(on_date)
    places: dict[str, dict[str, object]] = {}
    for signal in signalling.list_signals(store, status="active"):
        place = signal.section or signal.station_code or "unplaced"
        entry = places.setdefault(
            place,
            {
                "place": place,
                "signals": 0,
                "highest_level": 0,
                "demanding_signals": [],
                "kinds": Counter(),
            },
        )
        entry["signals"] = cast(int, entry["signals"]) + 1
        cast(Counter[str], entry["kinds"])[signal.kind] += 1
        if signal.protection_level > cast(int, entry["highest_level"]):
            entry["highest_level"] = signal.protection_level
        if signal.protection_level > 0:
            cast(list[dict[str, object]], entry["demanding_signals"]).append(
                {
                    "signal": signal.code,
                    "kind": signal.kind,
                    "level": signal.protection_level,
                }
            )
    ranked = []
    for entry in places.values():
        ranked.append(
            {
                **entry,
                "kinds": records.ranked_counter(dict(cast(Counter[str], entry["kinds"])), "kind"),
            }
        )
    ranked.sort(key=lambda entry: (-cast(int, entry["highest_level"]), str(entry["place"])))
    return {
        "on": demand_day.isoformat(),
        "places": ranked,
        "places_with_demand": sum(1 for entry in ranked if cast(int, entry["highest_level"]) > 0),
        "highest_level_anywhere": max(
            (cast(int, entry["highest_level"]) for entry in ranked), default=0
        ),
        "most_demanding_place": ranked[0]["place"] if ranked else None,
    }


def level_matrix(store: Store, *, on_date: str) -> dict[str, object]:
    """Signals and fleet side by side at every protection level.

    The demand ladder and the supply ladder in one table: how many
    active signals demand each level, how many powered units carry
    it certified, and whether supply at the top of the ladder is
    thinner than the demand that needs it.
    """
    matrix_day = values.on_day(on_date)
    signals = signalling.list_signals(store, status="active")
    fitments = signalling_protection.list_fitments(store)
    levels: list[dict[str, object]] = []
    for level in range(4):
        demanding = [signal for signal in signals if signal.protection_level == level]
        carrying = [fitment for fitment in fitments if fitment.level == level]
        certified = [
            fitment
            for fitment in carrying
            if coverage._fitment_state(fitment, matrix_day) == "certified"
        ]
        levels.append(
            {
                "level": level,
                "signals_demanding": len(demanding),
                "signal_kinds": records.ranked_counter(
                    dict(Counter(signal.kind for signal in demanding)), "kind"
                ),
                "units_carrying": len(carrying),
                "units_certified": len(certified),
                "unit_systems": records.ranked_counter(
                    dict(Counter(fitment.system for fitment in carrying)), "system"
                ),
                "units": [fitment.unit_code for fitment in carrying],
            }
        )
    highest_demand = max((signal.protection_level for signal in signals), default=0)
    supply_at_demand = sum(
        cast(int, entry["units_certified"])
        for entry in levels
        if cast(int, entry["level"]) >= highest_demand
    )
    return {
        "on": matrix_day.isoformat(),
        "levels": levels,
        "highest_demand": highest_demand,
        "certified_units_at_or_above_demand": supply_at_demand,
        "demand_without_supply": bool(highest_demand and not supply_at_demand),
        "partial": bool(highest_demand and not supply_at_demand),
    }

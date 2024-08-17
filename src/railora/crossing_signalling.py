"""Crossings and signalling: routes, protection and degraded working.

An interlocking route set over a section crosses every level
crossing on that section, whether the signaller thinks about the
road or not. If a crossing's kit has failed, the route is being
set over an unprotected road; if degraded working is authorised
over the section, the pilotman inherits the crossing as well as
the trains. This module reads the signalling register beside the
crossing register: routes set over live crossings on a day, the
signals that protect each crossing by standing before it on the
section, degraded authorisations covering crossing sections, and
the crossings whose protection depends on a signal with an open
failure. Nothing is stored; a released route or a restored signal
stops appearing the moment the register says so.
"""

from __future__ import annotations

from railora import crossings, records, values
from railora.store import Store


def route_crossing_watch(store: Store, on_date: str) -> values.Report:
    """Routes set over live crossings on a day, unprotected first.

    A route over a degraded crossing, or one with an open kit
    failure, is the combination a signaller must see before the
    train is signalled, not after the road user reports it. Set
    routes only: released and cancelled routes no longer put a
    train over the road.
    """
    watch_day = values.judged_day(on_date)
    route_rows = records.dict_rows(
        store,
        "SELECT r.reference AS route, r.from_signal, r.to_signal, "
        "r.start_min, r.end_min, r.status AS route_status, "
        "c.code AS crossing, c.name AS crossing_name, c.kind AS crossing_kind, "
        "c.status AS crossing_status, c.position_m, "
        "(SELECT COUNT(*) FROM crossing_events e "
        "WHERE e.crossing_code = c.code AND e.status = 'open' "
        "AND e.kind IN ('barrier_failure', 'light_failure', 'bell_failure')) "
        "AS open_kit_failures "
        "FROM interlocking_routes r "
        "JOIN level_crossings c ON c.section_id = r.section_id "
        "WHERE r.route_date = ? AND r.status = 'set' AND c.status != 'closed' "
        "ORDER BY open_kit_failures DESC, r.start_min, c.code",
        (watch_day,),
    )
    watched: list[values.Report] = []
    for row in route_rows:
        watched.append(
            {
                **row,
                "start": values.format_clock(int(str(row["start_min"]))),
                "end": values.format_clock(int(str(row["end_min"]))),
                "unprotected": int(str(row["open_kit_failures"])) > 0
                or row["crossing_status"] == "degraded",
            }
        )
    return {
        "on": watch_day,
        "entries": watched,
        "routes_over_crossings": len({str(e["route"]) for e in watched}),
        "unprotected_crossings": sorted(
            {str(e["crossing"]) for e in watched if e["unprotected"]}
        ),
    }


def protecting_signals(store: Store, crossing_code: str) -> values.Report:
    """Signals standing before a crossing on its section, by direction.

    An up-direction signal before the crossing protects road users
    from up trains only if its overlap and the crossing's position
    leave the train somewhere to stop; this answer names the
    nearest signal each way and the distance from signal to
    crossing, so a crossing beyond every overlap is visible as
    relying on its own kit alone.
    """
    subject = crossings.get_crossing(store, crossing_code)
    signal_rows = records.dict_rows(
        store,
        "SELECT code, kind, direction, position_m, sighting_m, overlap_m, "
        "protection_level, status FROM signals "
        "WHERE section_id = ? AND status = 'active' "
        "ORDER BY direction, position_m",
        (subject.section_id,),
    )
    nearest: dict[str, values.Report] = {}
    for row in signal_rows:
        position = row["position_m"]
        if position is None:
            continue
        distance = subject.position_m - int(str(position))
        direction = str(row["direction"])
        entry = {
            **row,
            "distance_to_crossing_m": distance,
            "before_crossing": distance > 0,
            "overlap_reaches_crossing": (
                distance > 0 and int(str(row["overlap_m"])) >= distance
            ),
        }
        current = nearest.get(direction)
        if distance > 0 and (
            current is None or distance < int(str(current["distance_to_crossing_m"]))
        ):
            nearest[direction] = entry
    return {
        "crossing": subject.code,
        "section": subject.section,
        "position_m": subject.position_m,
        "signals_on_section": signal_rows,
        "nearest_before": nearest,
        "protected_by_signal": bool(nearest),
    }


def degraded_crossing_cover(store: Store, on_date: str) -> values.Report:
    """Degraded authorisations covering sections with live crossings.

    Pilotman and single-line working change who is in charge of
    the line; the crossings on the section need the same clarity
    for the road. Each authorisation is listed with the crossings
    it covers and whether any of them is already degraded, which
    is the pairing that leaves nobody clearly owning the road.
    """
    cover_day = values.judged_day(on_date)
    cover_rows = records.dict_rows(
        store,
        "SELECT d.reference AS authorisation, d.kind AS degraded_kind, "
        "d.pilotman, d.start_min, d.end_min, d.status AS degraded_status, "
        "c.code AS crossing, c.status AS crossing_status, c.kind AS crossing_kind "
        "FROM degraded_authorisations d "
        "JOIN level_crossings c ON c.section_id = d.section_id "
        "WHERE d.auth_date = ? AND d.status = 'active' AND c.status != 'closed' "
        "ORDER BY d.start_min, c.code",
        (cover_day,),
    )
    covered = [
        {
            **row,
            "start": values.format_clock(int(str(row["start_min"]))),
            "end": values.format_clock(int(str(row["end_min"]))),
            "both_degraded": row["crossing_status"] == "degraded",
        }
        for row in cover_rows
    ]
    return {
        "on": cover_day,
        "entries": covered,
        "authorisations": len({str(e["authorisation"]) for e in covered}),
        "both_degraded": sorted(
            {str(e["crossing"]) for e in covered if e["both_degraded"]}
        ),
    }

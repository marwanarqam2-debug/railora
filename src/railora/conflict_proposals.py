"""Resolution proposals for timetable conflicts, priced then applied.

Split from :mod:`railora.conflict_resolution` (diagnosis) because
pricing a way out of a clash is a different concern from explaining
it: retime the service, move it to another platform, hold it at the
crossing loop so the opposing train clears first, or cancel the
lowest-priority service in the clash. Every option is evaluated
against a hypothetical timetable and scored without applying
anything. Applying one re-derives it from the current timetable
inside the write transaction and revalidates afterwards, so a stale
proposal can never land on a timetable that has moved since pricing.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import cast

from railora import conflict_resolution, network, scheduling, timetable, values
from railora.errors import ConflictError, StateError
from railora.store import Store

_KIND_PRIORITY = {"passenger": 3, "freight": 2, "empty": 1}
_MAX_SHIFT_MIN = 90


def _moved_stop(stop: timetable.Stop, delta: int) -> timetable.Stop | None:
    """One stop shifted by ``delta``, or None if it leaves the day."""
    arrival = None if stop.arrival_min is None else stop.arrival_min + delta
    departure = None if stop.departure_min is None else stop.departure_min + delta
    if any(
        moment is not None and not 0 <= moment <= 2879
        for moment in (arrival, departure)
    ):
        return None
    return replace(stop, arrival_min=arrival, departure_min=departure)


def _shifted(service: timetable.Service, delta: int) -> timetable.Service | None:
    """The service retimed by ``delta`` minutes, or None out of bounds."""
    stops = [_moved_stop(stop, delta) for stop in service.stops]
    if any(stop is None for stop in stops):
        return None
    return replace(service, stops=tuple(stop for stop in stops if stop is not None))


def _held(
    service: timetable.Service, station_code: str, delta: int
) -> timetable.Service | None:
    """The service held at ``station_code``: dwell grows, later stops slip.

    This is the crossing-loop reorder: the train waits in the loop while
    the opposing movement clears the single-track section ahead, so its
    arrival at the loop is untouched and everything after it moves.
    """
    stops: list[timetable.Stop] = []
    holding = False
    for stop in service.stops:
        if stop.station_code == station_code and stop.departure_min is not None:
            holding = True
            stops.append(replace(stop, departure_min=stop.departure_min + delta))
        elif holding:
            moved = _moved_stop(stop, delta)
            if moved is None:
                return None
            stops.append(moved)
        else:
            stops.append(stop)
    return replace(service, stops=tuple(stops)) if holding else None


def _replatformed(
    service: timetable.Service, station_code: str, platform: int
) -> timetable.Service:
    stops = tuple(
        replace(stop, platform=platform) if stop.station_code == station_code else stop
        for stop in service.stops
    )
    return replace(service, stops=stops)


def _remaining(
    store: Store, hypothetical: timetable.Service | None, *, include_drafts: bool
) -> int | None:
    """Conflicts a hypothetical timetable would still have, if legal."""
    if hypothetical is None:
        return None
    found = scheduling.find_conflicts(
        store, hypothetical, include_drafts=include_drafts
    )
    return len(found)


def _proposal(
    proposal_id: str,
    action: str,
    description: str,
    remaining: int,
    cost: float,
    **fields: object,
) -> conflict_resolution.Report:
    """One scored proposal; feasible means it clears every conflict."""
    score = max(0.0, 100.0 - 30.0 * remaining - cost)
    return {
        "id": proposal_id,
        "action": action,
        "description": description,
        "feasible": remaining == 0,
        "remaining_conflicts": remaining,
        "cost": round(cost, 1),
        "score": round(score, 1),
        **fields,
    }


def _scan_shift(
    store: Store,
    candidates: Iterable[tuple[int, timetable.Service | None]],
    *,
    include_drafts: bool,
) -> tuple[int, int] | None:
    """Smallest shift clearing every conflict, else the best effort.

    Returns ``(delta, remaining)``: the first feasible shift in scan
    order when one exists, otherwise the shift leaving fewest conflicts
    (ties broken toward the smaller move, so the price stays honest).
    """
    best: tuple[int, int] | None = None
    for delta in candidates:
        remaining = _remaining(store, delta[1], include_drafts=include_drafts)
        if remaining is None:
            continue
        if remaining == 0:
            return delta[0], 0
        if best is None or (remaining, abs(delta[0])) < (best[1], abs(best[0])):
            best = delta[0], remaining
    return best


def _shift_proposals(
    store: Store,
    service: timetable.Service,
    conflicts: list[conflict_resolution.Report],
    *,
    include_drafts: bool,
) -> list[conflict_resolution.Report]:
    """Retimes both ways, plus a crossing-loop hold per single-track clash."""
    plans: list[
        tuple[
            str,
            str,
            float,
            conflict_resolution.Report,
            Iterable[tuple[int, timetable.Service | None]],
        ]
    ] = []
    for sign, word in ((1, "later"), (-1, "earlier")):
        plans.append(
            (
                "retime",
                f"retime {{code}} {{minutes}} minutes {word}",
                0.0,
                {},
                [
                    (sign * step, _shifted(service, sign * step))
                    for step in range(1, _MAX_SHIFT_MIN + 1)
                ],
            )
        )
    loops = sorted(
        {
            str(c["from"])
            for c in conflicts
            if c["kind"] == "section" and c.get("tracks") == 1
        }
    )
    for station_code in loops:
        plans.append(
            (
                "hold",
                f"hold {{code}} {{minutes}} minutes at {station_code} "
                "so the opposing train clears first",
                2.0,
                {"station": station_code},
                [
                    (step, _held(service, station_code, step))
                    for step in range(1, _MAX_SHIFT_MIN + 1)
                ],
            )
        )
    proposals = []
    for action, template, surcharge, extra, candidates in plans:
        scanned = _scan_shift(store, candidates, include_drafts=include_drafts)
        if scanned is None:
            continue
        delta, remaining = scanned
        where = f"{extra['station']}:" if extra else ""
        proposals.append(
            _proposal(
                f"{action}:{where}{delta:+d}",
                action,
                template.format(code=service.code, minutes=abs(delta)),
                remaining,
                abs(delta) * 0.5 + surcharge,
                delta_minutes=delta,
                **extra,
            )
        )
    return proposals


def _platform_proposals(
    store: Store,
    service: timetable.Service,
    clashes: list[conflict_resolution.Report],
    *,
    include_drafts: bool,
) -> list[conflict_resolution.Report]:
    proposals = []
    stations = sorted({str(c["station"]) for c in clashes if c["kind"] == "platform"})
    for station_code in stations:
        platform_station = network.get_station(store, station_code)
        current = next(
            stop.platform for stop in service.stops if stop.station_code == station_code
        )
        best: tuple[int, int] | None = None
        for platform in range(1, platform_station.platforms + 1):
            if platform == current:
                continue
            remaining = _remaining(
                store,
                _replatformed(service, station_code, platform),
                include_drafts=include_drafts,
            )
            if remaining is not None and (best is None or remaining < best[1]):
                best = platform, remaining
        if best is not None:
            proposals.append(
                _proposal(
                    f"platform:{station_code}:{best[0]}",
                    "platform",
                    f"move {service.code} at {station_code} to platform {best[0]}",
                    best[1],
                    3.0,
                    station=station_code,
                    platform=best[0],
                )
            )
    return proposals


def _cancel_proposal(
    store: Store,
    service: timetable.Service,
    conflicts: list[conflict_resolution.Report],
) -> conflict_resolution.Report | None:
    """Cancel the lowest-priority service in the clash, priced honestly."""
    codes = {service.code} | {
        str(c["with_service"]) for c in conflicts if c.get("with_service")
    }
    dated = [timetable.get_service(store, code, service.service_date) for code in codes]
    cancellable = [item for item in dated if item.status in ("draft", "published")]
    if not cancellable:
        return None

    def priority(item: timetable.Service) -> tuple[int, int]:
        first = item.stops[0].start_min if item.stops else 0
        return _KIND_PRIORITY[item.kind], -first

    victim = min(cancellable, key=priority)
    if victim.code == service.code:
        remaining, cost = 0, 60.0
    else:
        remaining = sum(1 for c in conflicts if c.get("with_service") != victim.code)
        cost = 40.0 if victim.status == "draft" else 55.0
    return _proposal(
        f"cancel:{victim.code}",
        "cancel",
        f"cancel {victim.code} ({victim.kind}, {victim.status}), "
        "the lowest-priority service in the clash",
        remaining,
        cost,
        cancel_service=victim.code,
    )


def proposals(
    store: Store, code: str, service_date: str, *, include_drafts: bool = False
) -> conflict_resolution.Report:
    """Scored resolution proposals for one service; nothing is applied."""
    service, conflicts = conflict_resolution.service_conflicts(
        store, code, service_date, include_drafts=include_drafts
    )
    options: list[conflict_resolution.Report] = []
    if conflicts:
        options.extend(
            _shift_proposals(store, service, conflicts, include_drafts=include_drafts)
        )
        options.extend(
            _platform_proposals(
                store, service, conflicts, include_drafts=include_drafts
            )
        )
        cancel = _cancel_proposal(store, service, conflicts)
        if cancel is not None:
            options.append(cancel)
    options.sort(key=lambda item: (not item["feasible"], -float(str(item["score"]))))
    return {
        **conflict_resolution.envelope(
            service, conflicts, include_drafts=include_drafts
        ),
        "proposals": options,
        "feasible_proposals": sum(1 for item in options if item["feasible"]),
        "partial": bool(conflicts) and not any(item["feasible"] for item in options),
    }


def _apply_stops(
    store: Store, service: timetable.Service, changed: timetable.Service
) -> None:
    for stop in changed.stops:
        store.execute(
            "UPDATE stops SET arrival_min = ?, departure_min = ?, platform = ? "
            "WHERE service_id = ? AND seq = ?",
            (stop.arrival_min, stop.departure_min, stop.platform, service.id, stop.seq),
        )


def apply_proposal(
    store: Store,
    actor: str | None,
    code: str,
    service_date: str,
    proposal_id: str,
    *,
    include_drafts: bool = False,
) -> conflict_resolution.Report:
    """Apply one feasible proposal, re-derived and revalidated in place.

    The proposal is regenerated from the timetable as it stands inside
    the write transaction; an id that no longer prices out feasible is
    refused as stale rather than applied on yesterday's arithmetic.
    After the change the service is re-scanned, and any conflict left
    standing rolls the whole application back.
    """
    wanted = values.require_text(proposal_id, field="proposal", max_length=80)
    with store.mutation(actor) as who:
        service = timetable.get_service(store, code, service_date)
        if service.status not in ("draft", "published"):
            raise StateError(
                f"{service.code} is {service.status}; conflicts are resolved "
                "on draft or published services",
                code="service_not_resolvable",
            )
        priced = proposals(store, code, service_date, include_drafts=include_drafts)
        options = cast("list[conflict_resolution.Report]", priced["proposals"])
        chosen = next((item for item in options if item["id"] == wanted), None)
        if chosen is None or not chosen["feasible"]:
            raise ConflictError(
                f"proposal {wanted} is not a feasible resolution for "
                f"{service.ref} on the current timetable",
                code="proposal_stale",
            )
        action = str(chosen["action"])
        if action == "cancel":
            victim = str(chosen["cancel_service"])
            scheduling.transition_service(
                store, who, victim, service.service_date, "cancelled"
            )
        else:
            delta = int(str(chosen.get("delta_minutes", 0)))
            if action == "retime":
                changed = _shifted(service, delta)
            elif action == "hold":
                changed = _held(service, str(chosen["station"]), delta)
            else:
                changed = _replatformed(
                    service, str(chosen["station"]), int(str(chosen["platform"]))
                )
            if changed is None:  # pragma: no cover - priced feasible above
                raise ConflictError(
                    f"proposal {wanted} left the timetable bounds",
                    code="proposal_stale",
                )
            _apply_stops(store, service, changed)
        store.audit(who, "service.conflict_apply", "service", service.ref, wanted)
        updated = timetable.get_service(store, code, service_date)
        left = scheduling.find_conflicts(store, updated, include_drafts=include_drafts)
        if left and updated.status != "cancelled":
            raise ConflictError(
                f"applying {wanted} left {len(left)} conflict(s): {left[0]['detail']}",
                code="proposal_revalidation_failed",
            )
    return {
        "applied": wanted,
        "action": action,
        "service": updated.to_dict(),
        "remaining_conflicts": 0,
        "partial": False,
    }

"""Capacity boards: bottlenecks, the daily digest, export and contract.

Boards gather what the registers hold into the planner's
questions. The bottleneck board ranks every section by
utilisation in one period, so enhancement money argues from the
fullest road first. The digest gathers one date's open work --
conflicted path requests, sections over their ceiling, fragile
services, unapproved access and allocations, unappraised
proposals -- into one attention list. Partial answers name the
work; they are information, not failure.

Export follows the shared register shape: one CSV per register,
and a snapshot of all seven validated against the data contract
in :mod:`railora.capacity_contract` before it leaves.
"""

from __future__ import annotations

from railora import (
    capacity,
    capacity_allocation,
    capacity_contract,
    capacity_enhancements,
    capacity_paths,
    capacity_robustness,
    network,
    records,
    register_export,
    values,
)
from railora.store import Store


def bottleneck_board(
    store: Store, *, on_date: str, period_kind: str = "peak"
) -> values.Report:
    """Every section ranked by utilisation in one period, fullest first."""
    day = values.parse_date(on_date, field="date").isoformat()
    period = values.require_choice(period_kind, capacity.PERIOD_KINDS, field="period")
    rows = [
        capacity.section_utilisation(
            store, section.from_code, section.to_code, on_date=day, period_kind=period
        )
        for section in network.list_sections(store)
    ]
    rows.sort(
        key=lambda row: (-(values.as_int(row["utilisation_bp"])), str(row["section"]))
    )
    return {
        "date": day,
        "period": period,
        "sections": rows,
        "over_ceiling": [row["section"] for row in rows if row["over_ceiling"]],
        "partial": any(bool(row["over_ceiling"]) for row in rows),
    }


def request_board(store: Store, *, on_date: str) -> values.Report:
    """One date's path requests by priority, open and conflicted named."""
    day = values.parse_date(on_date, field="date").isoformat()
    requests = capacity_paths.list_requests(store, travel_date=day)
    return {
        "date": day,
        "requests": [request.to_dict() for request in requests],
        "open": [request.reference for request in requests if request.open],
        "conflicted": [
            request.reference for request in requests if request.status == "conflicted"
        ],
        "accepted_paths": sum(
            1 for request in requests if request.status == "accepted"
        ),
        "partial": any(request.status == "conflicted" for request in requests),
    }


def digest(store: Store, *, on_date: str) -> values.Report:
    """One date's capacity attention list, every register judged."""
    day = values.parse_date(on_date, field="date").isoformat()
    bottlenecks = bottleneck_board(store, on_date=day)
    requests = request_board(store, on_date=day)
    robustness = capacity_robustness.robustness_board(store, on_date=day)
    allocations = capacity_allocation.allocation_board(store, on_date=day)
    access = capacity_enhancements.access_board(store, on_date=day)
    proposals = capacity_enhancements.proposal_board(store)
    attention: list[str] = []
    if bottlenecks["over_ceiling"]:
        attention.append(
            f"sections over ceiling: {', '.join(bottlenecks['over_ceiling'])}"
        )  # type: ignore[arg-type]
    if requests["conflicted"]:
        attention.append(f"conflicted path requests: {len(requests['conflicted'])}")  # type: ignore[arg-type]
    if robustness["fragile"]:
        attention.append(f"fragile services: {robustness['fragile']}")
    if allocations["unallocated_sections"]:
        attention.append(
            f"sections used without approved allocation: {len(allocations['unallocated_sections'])}"  # type: ignore[arg-type]
        )
    if access["unapproved"]:
        attention.append(f"unapproved engineering access: {len(access['unapproved'])}")  # type: ignore[arg-type]
    if proposals["unappraised"]:
        attention.append(f"unappraised proposals: {len(proposals['unappraised'])}")  # type: ignore[arg-type]
    return {
        "date": day,
        "over_ceiling": bottlenecks["over_ceiling"],
        "conflicted_requests": requests["conflicted"],
        "open_requests": requests["open"],
        "fragile_services": robustness["fragile"],
        "unallocated_sections": allocations["unallocated_sections"],
        "unapproved_access": access["unapproved"],
        "unappraised_proposals": proposals["unappraised"],
        "attention": attention,
        "partial": bool(attention),
    }


def _request_legs(store: Store) -> list[values.Report]:
    rows = records.dict_rows(
        store,
        "SELECT r.reference AS request_reference, l.seq, l.section_id, "
        "l.from_code, l.to_code, l.entry_min, l.exit_min "
        "FROM path_request_legs l JOIN path_requests r ON r.id = l.request_id "
        "ORDER BY r.reference, l.seq",
        (),
    )
    legs: list[values.Report] = []
    for row in rows:
        entry = values.as_int(row.pop("entry_min"))
        exit_min = values.as_int(row.pop("exit_min"))
        legs.append(
            {
                **row,
                "section": f"{row['from_code']}-{row['to_code']}",
                "entry": values.format_clock(entry),
                "exit": values.format_clock(exit_min),
                "minutes": exit_min - entry,
            }
        )
    return legs


REGISTERS: register_export.RegisterTable = {
    "capacity_profiles": (
        ("code", "section", "period_kind", "headway_min", "buffer_min", "status"),
        lambda store: register_export.rows_of(capacity.list_profiles, store),
    ),
    "path_requests": (
        ("reference", "kind", "origin", "destination", "travel_date", "status"),
        lambda store: register_export.rows_of(capacity_paths.list_requests, store),
    ),
    "path_request_legs": (
        ("request_reference", "seq", "section", "entry", "exit", "minutes"),
        _request_legs,
    ),
    "capacity_allocations": (
        ("reference", "section", "alloc_date", "total_paths", "status"),
        lambda store: register_export.rows_of(
            capacity_allocation.list_allocations, store
        ),
    ),
    "enhancement_proposals": (
        ("code", "title", "kind", "added_paths_per_hour", "cost", "status"),
        lambda store: register_export.rows_of(
            capacity_enhancements.list_proposals, store
        ),
    ),
    "engineering_access": (
        ("reference", "section", "access_date", "paths_displaced", "status"),
        lambda store: register_export.rows_of(capacity_enhancements.list_access, store),
    ),
    "robustness_assessments": (
        ("reference", "service", "date", "rating", "recovery_bp", "status"),
        lambda store: register_export.rows_of(
            capacity_robustness.list_assessments, store
        ),
    ),
}


def export_csv(store: Store, kind: str) -> str:
    """One capacity register as CSV text."""
    return register_export.export_csv(store, REGISTERS, kind)


def snapshot(store: Store) -> values.Report:
    """Every capacity register as one contract-validated snapshot."""
    return register_export.validated_snapshot(
        store, "railora-capacity", REGISTERS, capacity_contract.validate_snapshot
    )


def contract_check(store: Store) -> values.Report:
    """The live snapshot judged against its data contract."""
    payload = register_export.snapshot(store, "railora-capacity", REGISTERS)
    return capacity_contract.validate_snapshot(payload)

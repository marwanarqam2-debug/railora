"""Possession impact: what a planned closure would disturb.

Split from :mod:`railora.possessions` at the reporting seam: the
possession lifecycle stays there, while the read-only impact answer
-- affected services with tickets, freight, crew and units counted
in one batched aggregate, beside cost estimates and blocking safety
hazards -- lives here, so approval is an informed decision.
"""

from __future__ import annotations

import json

from railora import network, possessions, records, safety, scheduling, timetable, values
from railora.store import Store


def possession_impact(store: Store, possession_id: int) -> values.Report:
    """What a closure would disturb: services, sales, freight and crew.

    Draft and published services traversing the section inside the
    window are listed with the tickets sold, freight booked, crew
    rostered and units formed on them, so approval is an informed
    decision rather than a leap. Counts are one batched aggregate
    query over the affected services.
    """
    possession = possessions.get_possession(store, possession_id)
    impact_sections = network.sections_by_pair(store)
    affected: list[values.Report] = []
    service_ids: list[int] = []
    for service in timetable.list_services(
        store, service_date=possession.possession_date
    ):
        if service.status not in ("draft", "published"):
            continue
        for traversal in scheduling.traversals(store, service, impact_sections):
            if traversal.section_id != possession.section_id:
                continue
            if scheduling.overlaps(
                traversal.start_min,
                traversal.end_min,
                possession.start_min,
                possession.end_min,
                0,
            ):
                service_ids.append(service.id)
                affected.append(
                    {
                        "service": service.code,
                        "status": service.status,
                        "kind": service.kind,
                        "traverses": f"{traversal.from_code}-{traversal.to_code}",
                        "from": values.format_clock(traversal.start_min),
                        "to": values.format_clock(traversal.end_min),
                    }
                )
                break
    totals = {"tickets_sold": 0, "freight_kg": 0, "crew_rostered": 0, "units_formed": 0}
    if service_ids:
        row = records.require_row(
            store.fetchone(
                "SELECT "
                "(SELECT COUNT(*) FROM tickets WHERE status IN ('sold', 'used') "
                " AND service_id IN (SELECT value FROM json_each(?))) AS tickets_sold, "
                "(SELECT COALESCE(SUM(weight_kg), 0) FROM consignments "
                " WHERE status IN ('booked', 'loaded', 'in_transit') "
                " AND service_id IN (SELECT value FROM json_each(?))) AS freight_kg, "
                "(SELECT COUNT(*) FROM roster "
                " WHERE service_id IN (SELECT value FROM json_each(?))) AS crew_rostered, "
                "(SELECT COUNT(*) FROM formations "
                " WHERE service_id IN (SELECT value FROM json_each(?))) AS units_formed",
                (json.dumps(service_ids),) * 4,
            ),
            "possession impact aggregate",
        )
        totals = {name: int(row[name]) for name in totals}
    cost_row = records.require_row(
        store.fetchone(
            "SELECT "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM possession_estimates "
            " WHERE possession_id = ? AND status = 'approved') AS estimate_cents, "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM possession_cost_entries "
            " WHERE possession_id = ?) AS actual_cents",
            (possession.id, possession.id),
        ),
        "possession cost aggregate",
    )
    return {
        "possession": possession.to_dict(),
        "services_affected": len(affected),
        "services": affected,
        **totals,
        "cost_estimate_cents": int(cost_row["estimate_cents"]),
        "cost_actual_cents": int(cost_row["actual_cents"]),
        "safety_blocking_hazards": safety.blocking_hazards(
            store,
            possession_id=possession.id,
            section_id=possession.section_id,
            from_code=possession.from_code,
            to_code=possession.to_code,
        ),
        "partial": bool(affected),
    }

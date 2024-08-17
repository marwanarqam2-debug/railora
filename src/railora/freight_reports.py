"""Freight read models: event history, range report and listings.

Split from :mod:`railora.freight` at the read seam: booking, transitions,
delivery and amendment rules live there, while the derived views over
consignments -- the customer-visible event history, the commodity/status
range report and per-service listings -- live here. They share the
consignment select and row factory from the write module so a column
rename cannot drift between what is written and what is shown.
"""

from __future__ import annotations

import sqlite3

from railora import freight, records, timetable, values
from railora.store import Store


def consignment_events(store: Store, reference: str) -> list[freight.ConsignmentEvent]:
    consignment = freight.get_consignment(store, reference)
    return store.query(
        "SELECT c.reference AS reference, e.status AS status, e.actor AS actor, "
        "e.note AS note, e.created_at AS created_at "
        "FROM consignment_events e JOIN consignments c ON c.id = e.consignment_id "
        "WHERE e.consignment_id = ? ORDER BY e.id",
        (consignment.id,),
        lambda row: records.from_row(freight.ConsignmentEvent, row),
    )


_FREIGHT_REPORT_FIELDS = (
    "consignments",
    "weight_kg",
    "revenue_cents",
    "demurrage_cents",
)


def _report_group(row: sqlite3.Row) -> values.Report:
    group = records.dict_factory(
        "commodity",
        "status",
        *_FREIGHT_REPORT_FIELDS,
        int_fields=_FREIGHT_REPORT_FIELDS,
    )(row)
    group["revenue"] = values.format_money(records.as_int(group["revenue_cents"]))
    return group


def freight_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Consignments, weight and revenue by commodity and status over a range.

    Revenue excludes cancelled consignments; weight is reported for every
    status so cancelled tonnage is visible rather than silently dropped.
    Attribution is the service date, matching the revenue-range report.
    """
    freight_summary, _groups = records.range_report(
        store,
        "SELECT c.commodity AS commodity, c.status AS status, COUNT(*) AS consignments, "
        "COALESCE(SUM(c.weight_kg), 0) AS weight_kg, "
        "COALESCE(SUM(CASE WHEN c.status = 'cancelled' THEN 0 ELSE c.price_cents END), 0) "
        "AS revenue_cents, "
        "COALESCE(SUM(c.demurrage_cents), 0) AS demurrage_cents "
        "FROM consignments c JOIN services s ON s.id = c.service_id "
        "WHERE s.service_date BETWEEN ? AND ? "
        "GROUP BY c.commodity, c.status ORDER BY c.commodity, c.status",
        from_date,
        to_date,
        factory=_report_group,
        total_fields=("consignments", "weight_kg", "revenue_cents", "demurrage_cents"),
    )
    freight_summary["revenue"] = values.format_money(
        records.as_int(freight_summary["revenue_cents"])
    )
    freight_summary["demurrage"] = values.format_money(
        records.as_int(freight_summary["demurrage_cents"])
    )
    return freight_summary


def list_consignments(
    store: Store, service: timetable.Service, *, status: str | None = None
) -> list[freight.Consignment]:
    wanted = (
        values.require_choice(status, freight.CONSIGNMENT_STATUSES, field="status")
        if status
        else None
    )
    return store.query(
        freight.CONSIGNMENT_SELECT
        + "WHERE c.service_id = ? AND (? IS NULL OR c.status = ?) ORDER BY c.id",
        (service.id, wanted, wanted),
        freight.consignment_from_row,
    )

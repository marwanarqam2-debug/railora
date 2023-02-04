"""Station retail reporting: occupancy, rent roll and arrears.

All three reports are as-of a stated day and derive everything from
units, leases and invoices, so a renewal signed today for next year
shows in next year's rent roll and not in today's occupancy. Occupancy
is area-weighted as well as counted, because a vacant kiosk and a
vacant anchor shop are not the same problem. The rent roll prices
each live lease at its escalated rent for the day and names leases
expiring inside the notice horizon; arrears lists rent invoices past
due, oldest first, with the deposit held against each lease beside
the amount owed.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import leases, records, retail, values
from railora.store import Store


def _day(on_date: str) -> date:
    return values.parse_date(on_date, field="on_date")


def _live_leases(store: Store, day: date) -> list[leases.RetailLease]:
    """Active leases covering the day, in station and unit order."""
    covering = [
        lease
        for lease in leases.list_leases(store, status="active")
        if lease.starts_on <= day.isoformat() <= lease.ends_on
    ]
    return sorted(covering, key=lambda lease: (lease.station_code, lease.unit_code))


def occupancy_report(
    store: Store, on_date: str, *, station_code: str | None = None
) -> dict[str, object]:
    """Letting state of every unit on the day, by station and overall."""
    day = _day(on_date)
    units = retail.list_units(store, station_code=station_code)
    occupied_ids = {lease.unit_id for lease in _live_leases(store, day)}
    by_station: dict[str, dict[str, int]] = {}
    vacant: list[dict[str, object]] = []
    for unit in units:
        group = by_station.setdefault(
            unit.station_code,
            {
                "units": 0,
                "occupied": 0,
                "vacant": 0,
                "withdrawn": 0,
                "area_sqm": 0,
                "occupied_area_sqm": 0,
            },
        )
        group["units"] += 1
        group["area_sqm"] += unit.area_sqm
        if unit.id in occupied_ids:
            group["occupied"] += 1
            group["occupied_area_sqm"] += unit.area_sqm
        elif unit.status == "available":
            group["vacant"] += 1
            vacant.append(unit.to_dict())
        else:
            group["withdrawn"] += 1
    stations = [
        {
            "station": code,
            **counts,
            "occupancy_percent": (
                round(counts["occupied_area_sqm"] / counts["area_sqm"] * 100, 1)
                if counts["area_sqm"]
                else 0.0
            ),
        }
        for code, counts in sorted(by_station.items())
    ]
    total_area = sum(records.as_int(group["area_sqm"]) for group in stations)
    let_area = sum(records.as_int(group["occupied_area_sqm"]) for group in stations)
    return {
        "on_date": day.isoformat(),
        "stations": stations,
        "units": len(units),
        "occupied": len(occupied_ids & {unit.id for unit in units}),
        "vacant_units": vacant,
        "area_sqm": total_area,
        "occupied_area_sqm": let_area,
        "occupancy_percent": round(let_area / total_area * 100, 1) if total_area else 0.0,
        "partial": bool(vacant),
    }


def rent_roll(store: Store, on_date: str, *, expiring_within_days: int = 90) -> dict[str, object]:
    """Live leases priced at the day's escalated rent, with expiries."""
    day = _day(on_date)
    horizon = values.int_range(expiring_within_days, "expiring_within_days", 0, 3650)
    rows: list[dict[str, object]] = []
    monthly_total = 0
    held_total = 0
    expiring: list[dict[str, object]] = []
    for lease in _live_leases(store, day):
        monthly = leases.escalated_rent_cents(lease, day)
        monthly_total += monthly
        held_total += lease.deposit_held_cents
        row: dict[str, object] = {
            "lease": lease.reference,
            "station": lease.station_code,
            "unit": lease.unit_code,
            "tenant": lease.tenant_code,
            "ends_on": lease.ends_on,
            **records.money_presentation(rent_monthly=monthly),
            "annualised_cents": monthly * 12,
        }
        rows.append(row)
        if date.fromisoformat(lease.ends_on) <= day + timedelta(days=horizon):
            expiring.append(
                {
                    **{key: row[key] for key in ("lease", "tenant", "ends_on")},
                    "unit": f"{lease.station_code}/{lease.unit_code}",
                    "notice_days": lease.notice_days,
                }
            )
    return {
        "on_date": day.isoformat(),
        "leases": rows,
        "live_leases": len(rows),
        **records.money_presentation(monthly_rent=monthly_total, deposit_held=held_total),
        "annualised_cents": monthly_total * 12,
        "expiring_within_days": horizon,
        "expiring": expiring,
        "partial": bool(expiring),
    }


def arrears_report(store: Store, on_date: str) -> dict[str, object]:
    """Rent invoices past due on the day, oldest debt first."""
    day = _day(on_date)
    rent_rows = store.fetchall(
        "SELECT i.reference AS invoice, i.customer_code AS tenant, i.due_on, "
        "l.rent_period AS period, ls.reference AS lease, "
        "u.station_code AS station, u.code AS unit, "
        "l.amount_cents - COALESCE(pay.paid, 0) - COALESCE(cred.credited, 0) "
        "AS balance_cents, COALESCE(dep.held, 0) AS deposit_held_cents "
        "FROM freight_invoices i "
        "JOIN freight_invoice_lines l ON l.invoice_id = i.id AND l.lease_id IS NOT NULL "
        "JOIN retail_leases ls ON ls.id = l.lease_id "
        "JOIN retail_units u ON u.id = ls.unit_id "
        "LEFT JOIN (SELECT invoice_id, SUM(amount_cents) AS paid FROM freight_payments "
        "           GROUP BY invoice_id) pay ON pay.invoice_id = i.id "
        "LEFT JOIN (SELECT invoice_id, SUM(amount_cents) AS credited "
        "           FROM freight_credit_notes GROUP BY invoice_id) cred "
        "ON cred.invoice_id = i.id "
        "LEFT JOIN (SELECT lease_id, SUM(CASE kind WHEN 'received' THEN amount_cents "
        "           ELSE -amount_cents END) AS held FROM retail_deposit_events "
        "           GROUP BY lease_id) dep ON dep.lease_id = ls.id "
        "WHERE i.status IN ('issued', 'part_paid') AND i.due_on < ? "
        "ORDER BY i.due_on, i.id",
        (day.isoformat(),),
    )
    entries: list[dict[str, object]] = []
    by_tenant: dict[str, int] = {}
    for row in rent_rows:
        balance = int(row["balance_cents"])
        if balance <= 0:
            continue
        tenant = str(row["tenant"])
        by_tenant[tenant] = by_tenant.get(tenant, 0) + balance
        entries.append(
            {
                "invoice": row["invoice"],
                "lease": row["lease"],
                "tenant": tenant,
                "unit": f"{row['station']}/{row['unit']}",
                "period": row["period"],
                "due_on": row["due_on"],
                "days_overdue": (day - date.fromisoformat(str(row["due_on"]))).days,
                **records.money_presentation(balance=balance),
                "deposit_held_cents": int(row["deposit_held_cents"]),
                "deposit_covers": int(row["deposit_held_cents"]) >= balance,
            }
        )
    total = sum(by_tenant.values())
    return {
        "on_date": day.isoformat(),
        "overdue": entries,
        "tenants": [
            {"tenant": code, **records.money_presentation(owed=cents)}
            for code, cents in sorted(by_tenant.items(), key=lambda item: -item[1])
        ],
        **records.money_presentation(total_overdue=total),
        "partial": bool(entries),
    }

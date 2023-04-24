"""Inspection coverage and repeat-offender reporting.

Coverage is judged on published passenger services in the range: a
service counts as inspected when a check was recorded against a
shift working it, so a planned shift that never checked anyone does
not inflate the figure, and the uncovered services are named.
Invalid rate is invalid plus no-ticket checks over all checks.
Penalty recovery is cash paid (penalty plus late fee) over the
amount of linked penalties that still stand -- appeal-cancelled
notices leave both sides, so a successful appeal neither helps nor
hurts recovery, and is counted separately. Repeat offenders use
the same appeal feedback: a cancelled penalty is not an offence.
"""

from __future__ import annotations

from railora import records, values
from railora.store import Store


def _percent(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


def repeat_offenders(
    store: Store, from_date: str, to_date: str, *, min_offences: int = 2
) -> dict[str, object]:
    """Passengers with repeated offences in a range, appeals fed back."""
    start, end = values.parse_date_range(from_date, to_date, max_days=3660)
    floor = values.require_int_range(min_offences, field="min_offences", minimum=1, maximum=100)
    rows = records.dict_rows(
        store,
        "SELECT UPPER(c.passenger_name) AS passenger, COUNT(*) AS offences, "
        "SUM(c.outcome = 'warning') AS warnings, "
        "SUM(c.outcome = 'penalty') AS penalties, "
        "SUM(c.outcome = 'prosecution') AS prosecutions, "
        "MIN(c.checked_on) AS first_on, MAX(c.checked_on) AS last_on, "
        "COALESCE(SUM(CASE WHEN p.status = 'paid' "
        "THEN p.amount_cents + p.late_fee_cents ELSE 0 END), 0) AS paid_cents, "
        "COALESCE(SUM(CASE WHEN p.status IN ('issued', 'appealed', 'upheld') "
        "THEN p.amount_cents ELSE 0 END), 0) AS outstanding_cents "
        "FROM ticket_inspections c "
        "LEFT JOIN penalty_notices p ON p.reference = c.penalty_reference "
        "WHERE c.result != 'valid' AND c.checked_on BETWEEN ? AND ? "
        "AND COALESCE(p.status, '') != 'cancelled' "
        "GROUP BY UPPER(c.passenger_name) HAVING COUNT(*) >= ? "
        "ORDER BY offences DESC, passenger",
        (start.isoformat(), end.isoformat(), floor),
    )
    return {
        **values.range_fields(start, end),
        "min_offences": floor,
        "repeat_offenders": rows,
        "count": len(rows),
    }


def coverage_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Services inspected, invalid rate, penalty recovery, open faults."""
    start, end = values.parse_date_range(from_date, to_date, max_days=3660)
    first, last = start.isoformat(), end.isoformat()
    services = records.dict_rows(
        store,
        "SELECT s.code AS service, s.service_date AS date, "
        "EXISTS (SELECT 1 FROM inspection_shifts h "
        "JOIN ticket_inspections c ON c.shift_id = h.id "
        "WHERE h.service_id = s.id) AS inspected "
        "FROM services s WHERE s.kind = 'passenger' AND s.status = 'published' "
        "AND s.service_date BETWEEN ? AND ? ORDER BY s.service_date, s.code",
        (first, last),
    )
    inspected = sum(1 for row in services if row["inspected"])
    checks = records.dict_rows(
        store,
        "SELECT c.result AS result, c.outcome AS outcome, COUNT(*) AS checks "
        "FROM ticket_inspections c WHERE c.checked_on BETWEEN ? AND ? "
        "GROUP BY c.result, c.outcome ORDER BY c.result, c.outcome",
        (first, last),
    )
    total_checks = sum(int(str(row["checks"])) for row in checks)
    invalid = sum(int(str(row["checks"])) for row in checks if row["result"] != "valid")
    money = records.dict_rows(
        store,
        "SELECT COUNT(p.id) AS penalties, "
        "COALESCE(SUM(CASE WHEN p.status != 'cancelled' "
        "THEN p.amount_cents ELSE 0 END), 0) AS standing_cents, "
        "COALESCE(SUM(CASE WHEN p.status = 'paid' "
        "THEN p.amount_cents + p.late_fee_cents ELSE 0 END), 0) AS paid_cents, "
        "COALESCE(SUM(CASE WHEN p.status IN ('issued', 'appealed', 'upheld') "
        "THEN p.amount_cents ELSE 0 END), 0) AS outstanding_cents, "
        "COALESCE(SUM(p.status = 'cancelled'), 0) AS appeals_cancelled "
        "FROM ticket_inspections c "
        "JOIN penalty_notices p ON p.reference = c.penalty_reference "
        "WHERE c.checked_on BETWEEN ? AND ?",
        (first, last),
    )[0]
    shifts = records.dict_rows(
        store,
        "SELECT kind, status, COUNT(*) AS shifts FROM inspection_shifts "
        "WHERE shift_date BETWEEN ? AND ? GROUP BY kind, status ORDER BY kind, status",
        (first, last),
    )
    by_inspector = records.dict_rows(
        store,
        "SELECT h.inspector_code AS inspector, COUNT(DISTINCT h.id) AS shifts, "
        "COUNT(c.id) AS checks, "
        "COALESCE(SUM(c.result != 'valid'), 0) AS invalid "
        "FROM inspection_shifts h "
        "LEFT JOIN ticket_inspections c ON c.shift_id = h.id "
        "WHERE h.shift_date BETWEEN ? AND ? AND h.status != 'cancelled' "
        "GROUP BY h.inspector_code ORDER BY checks DESC, inspector",
        (first, last),
    )
    for row in by_inspector:
        row["invalid_rate_percent"] = _percent(int(str(row["invalid"])), int(str(row["checks"])))
    by_station = records.dict_rows(
        store,
        "SELECT station_code AS station, COUNT(*) AS checks, "
        "SUM(result != 'valid') AS invalid FROM ticket_inspections "
        "WHERE checked_on BETWEEN ? AND ? GROUP BY station_code "
        "ORDER BY checks DESC, station",
        (first, last),
    )
    faults = records.dict_rows(
        store,
        "SELECT status, COUNT(*) AS faults FROM validator_faults "
        "WHERE reported_on BETWEEN ? AND ? GROUP BY status ORDER BY status",
        (first, last),
    )
    open_faults = store.scalar_int(
        "SELECT COUNT(*) AS n FROM validator_faults WHERE status = 'open'", (), "n"
    )
    paid = int(str(money["paid_cents"]))
    standing = int(str(money["standing_cents"]))
    return {
        **values.range_fields(start, end),
        "services": len(services),
        "services_inspected": inspected,
        "coverage_percent": _percent(inspected, len(services)),
        "uncovered_services": [
            {"service": row["service"], "date": row["date"]}
            for row in services
            if not row["inspected"]
        ],
        "shifts": shifts,
        "checks": total_checks,
        "invalid_checks": invalid,
        "invalid_rate_percent": _percent(invalid, total_checks),
        "checks_by_result_outcome": checks,
        "penalties_issued": int(str(money["penalties"])),
        "penalty_standing_cents": standing,
        "penalty_paid_cents": paid,
        "penalty_paid": values.format_money(paid),
        "penalty_outstanding_cents": int(str(money["outstanding_cents"])),
        "penalty_recovery_percent": _percent(paid, standing),
        "appeals_cancelled": int(str(money["appeals_cancelled"])),
        "repeat_offenders": repeat_offenders(store, first, last)["repeat_offenders"],
        "by_inspector": by_inspector,
        "by_station": by_station,
        "faults_reported": faults,
        "open_faults": open_faults,
    }

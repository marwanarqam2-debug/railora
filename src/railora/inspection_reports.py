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

Two definitions deserve care because both are easy to inflate.
Coverage counts a service only when a check was recorded against a
shift working it: planning shifts that never check anyone, or
working a station shift while trains pass unchecked, does not move
the figure, and uncovered services are named so planners can target
the gaps rather than admire the percentage. Station and gateline
work still appears in the shift, inspector and station breakdowns,
where it belongs, without pretending to be onboard coverage.

Recovery is cash over standing liability. A penalty cancelled on
appeal leaves both the numerator and the denominator, because the
railway was never owed that money once the appeal succeeded, while
an upheld or still-appealed notice remains outstanding until paid.
Late fees count as recovered cash when they are actually paid, so
recovery can exceed the original penalty amount on a single notice
without ever exceeding one hundred percent of standing liability
plus the late fees that liability attracted.
"""

from __future__ import annotations

from railora import records, values
from railora.store import Store

# Penalty money fragments shared by the repeat and coverage queries,
# so paid/outstanding can never be defined two ways.
_PAID_CENTS = (
    "COALESCE(SUM(CASE WHEN p.status = 'paid' "
    "THEN p.amount_cents + p.late_fee_cents ELSE 0 END), 0) AS paid_cents, "
)
_OUTSTANDING_CENTS = (
    "COALESCE(SUM(CASE WHEN p.status IN ('issued', 'appealed', 'upheld') "
    "THEN p.amount_cents ELSE 0 END), 0) AS outstanding_cents "
)
_PENALTY_JOIN = (
    "FROM ticket_inspections c LEFT JOIN penalty_notices p ON p.reference = c.penalty_reference "
)


def _report_range(from_date: str, to_date: str) -> tuple[str, str, dict[str, object]]:
    """ISO bounds plus the range envelope both range reports carry."""
    start, end = values.parse_date_range(from_date, to_date, max_days=3660)
    return start.isoformat(), end.isoformat(), values.range_fields(start, end)


def _stamp_invalid_rate(row: dict[str, object]) -> None:
    row["invalid_rate_percent"] = values.ratio_percent(
        int(str(row["invalid"])), int(str(row["checks"]))
    )


def repeat_offenders(
    store: Store, from_date: str, to_date: str, *, min_offences: int = 2
) -> dict[str, object]:
    """Passengers with repeated offences in a range, appeals fed back."""
    first, last, envelope = _report_range(from_date, to_date)
    floor = values.require_int_range(min_offences, field="min_offences", minimum=1, maximum=100)
    rows = records.dict_rows(
        store,
        "SELECT UPPER(c.passenger_name) AS passenger, COUNT(*) AS offences, "
        "SUM(c.outcome = 'warning') AS warnings, "
        "SUM(c.outcome = 'penalty') AS penalties, "
        "SUM(c.outcome = 'prosecution') AS prosecutions, "
        "MIN(c.checked_on) AS first_on, MAX(c.checked_on) AS last_on, "
        + _PAID_CENTS
        + _OUTSTANDING_CENTS
        + _PENALTY_JOIN
        + "WHERE c.result != 'valid' AND c.checked_on BETWEEN ? AND ? "
        "AND COALESCE(p.status, '') != 'cancelled' "
        "GROUP BY UPPER(c.passenger_name) HAVING COUNT(*) >= ? "
        "ORDER BY offences DESC, passenger",
        (first, last, floor),
    )
    return {
        **envelope,
        "min_offences": floor,
        "repeat_offenders": rows,
        "count": len(rows),
    }


def coverage_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Services inspected, invalid rate, penalty recovery, open faults."""
    first, last, envelope = _report_range(from_date, to_date)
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
        + _PAID_CENTS
        + _OUTSTANDING_CENTS.rstrip()
        + ", "
        + "COALESCE(SUM(p.status = 'cancelled'), 0) AS appeals_cancelled "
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
        _stamp_invalid_rate(row)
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
        **envelope,
        "services": len(services),
        "services_inspected": inspected,
        "coverage_percent": values.ratio_percent(inspected, len(services)),
        "uncovered_services": [
            {"service": row["service"], "date": row["date"]}
            for row in services
            if not row["inspected"]
        ],
        "shifts": shifts,
        "checks": total_checks,
        "invalid_checks": invalid,
        "invalid_rate_percent": values.ratio_percent(invalid, total_checks),
        "checks_by_result_outcome": checks,
        "penalties_issued": int(str(money["penalties"])),
        "penalty_standing_cents": standing,
        "penalty_paid_cents": paid,
        "penalty_paid": values.format_money(paid),
        "penalty_outstanding_cents": int(str(money["outstanding_cents"])),
        "penalty_recovery_percent": values.ratio_percent(paid, standing),
        "appeals_cancelled": int(str(money["appeals_cancelled"])),
        "repeat_offenders": repeat_offenders(store, first, last)["repeat_offenders"],
        "by_inspector": by_inspector,
        "by_station": by_station,
        "faults_reported": faults,
        "open_faults": open_faults,
    }


def daily_board(store: Store, on_date: str) -> dict[str, object]:
    """One day's inspection work: every shift, its checks, open faults.

    The board a revenue-protection manager opens in the morning: who
    is working which service or station, how much checking each
    shift has actually done, and which device faults are still open
    at the stations being worked. Shifts are ordered by start time
    so the board reads as the day unfolds, inspector by inspector.
    A shift with no checks yet is shown with zeroes rather than
    omitted, because an inspector who has checked nobody by midday
    is exactly the gap the board exists to reveal. Faults reported
    after the board date are excluded, so a historical board shows
    the railway as it stood that morning, not as it stands now.
    Cancelled shifts stay on the board with their status shown,
    since a cancelled shift explains an uncovered service better
    than a missing row ever could.
    """
    daily_day = values.parse_date(on_date, field="date")
    shifts = records.dict_rows(
        store,
        "SELECT h.reference AS shift, h.inspector_code AS inspector, "
        "h.kind AS kind, h.status AS status, h.starts_min AS starts_min, "
        "h.ends_min AS ends_min, s.code AS service, h.station_code AS station, "
        "COUNT(c.id) AS checks, "
        "COALESCE(SUM(c.result != 'valid'), 0) AS invalid, "
        "COALESCE(SUM(c.outcome = 'penalty'), 0) AS penalties, "
        "COALESCE(SUM(c.outcome = 'prosecution'), 0) AS prosecutions "
        "FROM inspection_shifts h "
        "LEFT JOIN services s ON s.id = h.service_id "
        "LEFT JOIN ticket_inspections c ON c.shift_id = h.id "
        "WHERE h.shift_date = ? GROUP BY h.id "
        "ORDER BY h.starts_min, h.inspector_code, h.reference",
        (daily_day.isoformat(),),
    )
    for row in shifts:
        row["starts"] = values.format_clock(int(str(row["starts_min"])))
        row["ends"] = values.format_clock(int(str(row["ends_min"])))
        _stamp_invalid_rate(row)
    faults = records.dict_rows(
        store,
        "SELECT reference, station_code AS station, device_code AS device, "
        "kind, fault, reported_on FROM validator_faults "
        "WHERE status = 'open' AND reported_on <= ? "
        "ORDER BY reported_on, station_code, device_code",
        (daily_day.isoformat(),),
    )
    for fault in faults:
        reported = values.parse_date(str(fault["reported_on"]), field="reported date")
        fault["age_days"] = (daily_day - reported).days
    return {
        "date": daily_day.isoformat(),
        "shifts": shifts,
        "inspectors": len({str(row["inspector"]) for row in shifts}),
        "checks": sum(int(str(row["checks"])) for row in shifts),
        "invalid": sum(int(str(row["invalid"])) for row in shifts),
        "open_faults": faults,
        "partial": bool(faults),
    }

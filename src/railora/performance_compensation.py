"""Compensation linkage: claims judged against the delay that happened.

A compensation claim freezes the incident delay at filing, which
is right for money already promised. But the incident delay is an
estimate made during the disruption, and the running record is
what actually happened to the train. This module cross-checks the
two: claims whose frozen delay disagrees with the measured final
arrival, claims whose percent would differ on the measured delay,
and -- the exposure nobody has claimed yet -- sold tickets on
trains that arrived past a compensation threshold with no live
claim against them. Nothing here rewrites a claim; it names the
mismatch so a person can decide whether the frozen figure stands.
"""

from __future__ import annotations

from railora import compensation, values
from railora.store import Store

#: Frozen and measured delay may differ by this much before the
#: mismatch is worth a human look; incident estimates are rough.
MISMATCH_TOLERANCE_MIN = 5


def _final_delays(store: Store, first: str, last: str) -> dict[int, int]:
    """Measured final-arrival delay per service id in a range."""
    delay_rows = store.fetchall(
        "SELECT r.service_id AS sid, r.delay_min AS delay, r.stop_seq AS seq "
        "FROM running_records r JOIN services s ON s.id = r.service_id "
        "WHERE r.status = 'live' AND r.event_kind = 'arrival' "
        "AND s.service_date BETWEEN ? AND ? "
        "AND r.stop_seq = (SELECT MAX(st.seq) FROM stops st "
        "WHERE st.service_id = r.service_id AND st.arrival_min IS NOT NULL)",
        (first, last),
    )
    return {int(row["sid"]): int(row["delay"]) for row in delay_rows}


def linkage_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Every live claim in a range, cross-checked against the facts."""
    first, last = values.year_range_text(from_date, to_date)
    actual = _final_delays(store, first, last)
    claim_rows = store.fetchall(
        "SELECT c.id AS claim_id, c.delay_min AS claim_delay, "
        "c.percent AS percent, c.amount_cents AS amount_cents, "
        "c.status AS status, t.reference AS ticket, s.id AS service_id, "
        "s.code AS service, s.service_date AS date, s.status AS service_status "
        "FROM compensation_claims c "
        "JOIN tickets t ON t.id = c.ticket_id "
        "JOIN incidents i ON i.id = c.incident_id "
        "JOIN services s ON s.id = i.service_id "
        "WHERE c.status <> 'rejected' AND s.service_date BETWEEN ? AND ? "
        "ORDER BY s.service_date, s.code, c.id",
        (first, last),
    )
    claims: list[values.Report] = []
    flagged = 0
    for row in claim_rows:
        measured = actual.get(int(row["service_id"]))
        flags: list[str] = []
        if row["service_status"] == "cancelled":
            flags.append("service_cancelled")
        if measured is None:
            flags.append("no_actual_record")
            measured_percent = None
        else:
            measured_percent = compensation.compensation_percent(measured)
            if abs(measured - int(row["claim_delay"])) > MISMATCH_TOLERANCE_MIN:
                flags.append("delay_mismatch")
            if measured_percent != int(row["percent"]):
                flags.append("percent_mismatch")
        if flags:
            flagged += 1
        claims.append(
            {
                "claim_id": int(row["claim_id"]),
                "ticket": row["ticket"],
                "service": row["service"],
                "date": row["date"],
                "status": row["status"],
                "claim_delay_min": int(row["claim_delay"]),
                "measured_final_delay_min": measured,
                "claim_percent": int(row["percent"]),
                "measured_percent": measured_percent,
                "amount_cents": int(row["amount_cents"]),
                "amount": values.format_money(int(row["amount_cents"])),
                "flags": flags,
            }
        )
    return values.range_entry(
        first,
        last,
        claims=claims,
        claim_count=len(claims),
        flagged=flagged,
        clean=len(claims) - flagged,
        tolerance_min=MISMATCH_TOLERANCE_MIN,
    )


def eligible_unclaimed(store: Store, from_date: str, to_date: str) -> values.Report:
    """Sold tickets past a compensation threshold with no live claim.

    Eligibility is judged on the measured final delay where one
    exists and on the worst incident delay otherwise, and the
    basis is stated per ticket: an estimate of exposure must not
    dress an incident guess as a measured fact.
    """
    first, last = values.year_range_text(from_date, to_date)
    actual = _final_delays(store, first, last)
    incident_rows = store.fetchall(
        "SELECT i.service_id AS sid, MAX(i.delay_min) AS delay FROM incidents i "
        "JOIN services s ON s.id = i.service_id "
        "WHERE s.service_date BETWEEN ? AND ? GROUP BY i.service_id",
        (first, last),
    )
    incident_delay = {int(row["sid"]): int(row["delay"]) for row in incident_rows}
    ticket_rows = store.fetchall(
        "SELECT t.reference AS ticket, t.price_cents AS price_cents, "
        "t.class_change_cents AS class_change_cents, t.status AS status, "
        "s.id AS service_id, s.code AS service, s.service_date AS date "
        "FROM tickets t JOIN services s ON s.id = t.service_id "
        "WHERE t.status IN ('sold', 'used') "
        "AND s.service_date BETWEEN ? AND ? "
        "AND NOT EXISTS (SELECT 1 FROM compensation_claims c "
        "WHERE c.ticket_id = t.id AND c.status <> 'rejected') "
        "ORDER BY s.service_date, s.code, t.reference",
        (first, last),
    )
    eligible: list[values.Report] = []
    exposure_cents = 0
    for row in ticket_rows:
        service_id = int(row["service_id"])
        if service_id in actual:
            delay, basis = actual[service_id], "measured"
        elif service_id in incident_delay:
            delay, basis = incident_delay[service_id], "incident"
        else:
            continue
        percent = compensation.compensation_percent(delay)
        if not percent:
            continue
        net_paid = int(row["price_cents"]) + int(row["class_change_cents"])
        amount = values.percent_of(net_paid, percent)
        exposure_cents += amount
        eligible.append(
            {
                "ticket": row["ticket"],
                "service": row["service"],
                "date": row["date"],
                "delay_min": delay,
                "basis": basis,
                "percent": percent,
                "net_paid_cents": net_paid,
                "estimated_cents": amount,
                "estimated": values.format_money(amount),
            }
        )
    return values.range_entry(
        first,
        last,
        eligible=eligible,
        eligible_tickets=len(eligible),
        exposure_cents=exposure_cents,
        exposure=values.format_money(exposure_cents),
    )


def compensation_linkage(store: Store, from_date: str, to_date: str) -> values.Report:
    """Linkage checks and unclaimed exposure as one answer."""
    first, last = values.year_range_text(from_date, to_date)
    linkage = linkage_report(store, first, last)
    unclaimed = eligible_unclaimed(store, first, last)
    return values.range_entry(
        first,
        last,
        claims_checked=linkage["claim_count"],
        claims_flagged=linkage["flagged"],
        claims=linkage["claims"],
        eligible_tickets=unclaimed["eligible_tickets"],
        exposure_cents=unclaimed["exposure_cents"],
        exposure=unclaimed["exposure"],
        eligible=unclaimed["eligible"],
    )

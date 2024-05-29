"""Delay attribution: who owns the minutes a train lost.

A running record states that a train was twelve minutes late and
why, in one word. Attribution is the argument that follows: how
many of those minutes belong to the signal failure, how many to
the late inbound set, and whose account each part lands on --
operator, infrastructure manager, a third party, the weather, the
passengers themselves, or shared where no honest split exists.
Splits are several rows against one running record whose minutes
sum to at most the delay; unattributed minutes stay visible as
unattributed rather than being quietly assigned to whoever is not
in the room.

The lifecycle is the negotiation. A proposal is agreed or
disputed by a second party, a disputed row can be re-agreed once
the evidence lands, and agreed rows become final when the period
closes. Withdrawn rows stay for audit but free their minutes and
their (cause, responsibility) slot, so a corrected proposal is a
new row, not an edit of the old claim.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from railora import records, running, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store, utc_now_iso

#: Running-record delay reasons (minus ``none``: an on-time train
#: has nothing to attribute) plus the causes attribution adds
#: because responsibility arguments need finer words than the
#: first report did.
ATTRIBUTION_CAUSES = (
    *(reason for reason in running.DELAY_REASONS if reason != "none"),
    "trespass",
    "level_crossing",
    "power",
    "possession",
)
RESPONSIBILITIES = (
    "operator",
    "infrastructure",
    "third_party",
    "weather",
    "passenger",
    "shared",
)
ATTRIBUTION_STATUSES = ("proposed", "agreed", "disputed", "final", "withdrawn")
_TRANSITIONS: Transitions = {
    "proposed": ("agreed", "disputed", "withdrawn"),
    "disputed": ("agreed", "withdrawn"),
    "agreed": ("final", "disputed"),
    "final": (),
    "withdrawn": (),
}
#: Statuses whose minutes count against the delay they explain.
_LIVE_STATUSES = ("proposed", "agreed", "disputed", "final")


@dataclass(frozen=True)
class DelayAttribution(records.ReferencedRecord):
    id: int
    reference: str
    running_reference: str
    service_code: str
    service_date: str
    station_code: str
    delay_min: int
    incident_id: int | None
    cause: str
    responsibility: str
    minutes: int
    status: str
    note: str
    proposed_by: str
    proposed_at: str
    decided_by: str | None
    decided_at: str | None
    decision_note: str

    presentation_drop_extra = ("incident_id",)
    presentation_rename: ClassVar[dict[str, str]] = {"station_code": "station"}


_SELECT = (
    "SELECT a.*, r.reference AS running_reference, r.delay_min AS delay_min, "
    "r.station_code AS station_code, s.code AS service_code, "
    "s.service_date AS service_date FROM delay_attributions a "
    "JOIN running_records r ON r.id = a.running_record_id "
    "JOIN services s ON s.id = r.service_id "
)
_from_row = records.row_factory(DelayAttribution)

get_attribution = records.reference_getter(
    _SELECT + "WHERE a.reference = ?", _from_row, "delay attribution"
)

list_attributions = records.list_factory(
    _SELECT,
    _from_row,
    "s.service_date, s.code, a.id",
    (
        records.date_filter("on_date", "s.service_date", field="date"),
        records.code_filter("service_code", "s.code", field="service code"),
        *records.choice_filters(
            ("status", "a.status", ATTRIBUTION_STATUSES),
            ("cause", "a.cause", ATTRIBUTION_CAUSES),
            ("responsibility", "a.responsibility", RESPONSIBILITIES),
        ),
    ),
)


def attributed_minutes(store: Store, running_record_id: int) -> int:
    """Live attributed minutes against one running record."""
    return store.scalar_int(
        "SELECT COALESCE(SUM(minutes), 0) AS n FROM delay_attributions "
        "WHERE running_record_id = ? AND status <> 'withdrawn'",
        (running_record_id,),
        "n",
    )


@dataclass(frozen=True)
class AttributionProposal:
    """One proposed split of one delay, as the proposer states it."""

    cause: str
    responsibility: str
    minutes: int
    incident_id: int | None = None
    note: str = ""


def propose_attribution(
    store: Store,
    actor: str | None,
    running_reference: str,
    proposal: AttributionProposal,
) -> DelayAttribution:
    """Propose that part of a recorded delay belongs to one cause.

    The running record must be live -- attributing a superseded
    first report would explain a delay that, on correction, never
    happened -- and the live splits may not exceed the delay.
    """
    cause = values.require_choice(proposal.cause, ATTRIBUTION_CAUSES, field="cause")
    responsibility = values.require_choice(
        proposal.responsibility, RESPONSIBILITIES, field="responsibility"
    )
    minutes = values.int_range(proposal.minutes, "minutes", 1, 1440)
    note = values.optional_text(proposal.note, field="note", max_length=300)
    with store.mutation(actor) as who:
        record = running.get_record(store, running_reference)
        if record.status != "live":
            raise StateError(
                f"running record {record.reference} is {record.status}; "
                "attribute the live correction instead",
                code="attribution_not_live",
            )
        if record.delay_min <= 0:
            raise ConflictError(
                f"{record.reference} ran {record.delay_min:+d} minutes; "
                "there is no delay to attribute",
                code="attribution_no_delay",
            )
        if proposal.incident_id is not None:
            incident = store.fetchone(
                "SELECT service_id FROM incidents WHERE id = ?", (proposal.incident_id,)
            )
            if incident is None:
                raise ConflictError(
                    f"incident {proposal.incident_id} does not exist",
                    code="attribution_no_incident",
                )
            if int(incident["service_id"]) != record.service_id:
                raise ConflictError(
                    f"incident {proposal.incident_id} is not on "
                    f"{record.service_code} {record.service_date}",
                    code="attribution_wrong_service",
                )
        already = attributed_minutes(store, record.id)
        if already + minutes > record.delay_min:
            raise ConflictError(
                f"{already} of {record.delay_min} minutes already attributed; "
                f"{minutes} more would over-explain the delay",
                code="attribution_over_delay",
            )
        clash = store.fetchone(
            "SELECT reference FROM delay_attributions WHERE running_record_id = ? "
            "AND cause = ? AND responsibility = ? AND status <> 'withdrawn'",
            (record.id, cause, responsibility),
        )
        if clash is not None:
            raise ConflictError(
                f"{clash['reference']} already attributes {cause} minutes "
                f"to {responsibility} for this delay",
                code="attribution_duplicate",
            )
        reference = records.new_reference(store, "delay_attributions", "ATT")
        store.insert_audited(
            who,
            "INSERT INTO delay_attributions(reference, running_record_id, "
            "incident_id, cause, responsibility, minutes, note, "
            "proposed_by, proposed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                record.id,
                proposal.incident_id,
                cause,
                responsibility,
                minutes,
                note,
            ),
            (
                "attribution.propose",
                "delay_attribution",
                reference,
                f"{record.reference} {minutes}m {cause}/{responsibility}",
            ),
        )
    return get_attribution(store, reference)


def transition_attribution(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    note: str = "",
) -> DelayAttribution:
    """Agree, dispute, finalise or withdraw one attribution.

    Agreement and dispute are second-party acts: whoever proposed
    the split cannot also accept it on the other side's behalf.
    Finalising is the period close and may be done by either
    party once the row is agreed.
    """
    wanted = values.require_choice(target, ATTRIBUTION_STATUSES, field="status")
    decision_note = values.optional_text(note, field="note", max_length=300)
    with store.mutation(actor) as who:
        current = get_attribution(store, reference)
        require_transition(
            f"delay attribution {current.reference}", current.status, wanted, _TRANSITIONS
        )
        if wanted in ("agreed", "disputed") and who == current.proposed_by:
            raise ConflictError(
                f"{who} proposed {current.reference}; the other party "
                f"must {wanted[:-1] if wanted == 'agreed' else 'dispute'} it",
                code="attribution_second_party",
            )
        store.execute(
            "UPDATE delay_attributions SET status = ?, decided_by = ?, "
            "decided_at = ?, decision_note = ? WHERE id = ?",
            (wanted, who, utc_now_iso(), decision_note, current.id),
        )
        store.audit(
            who,
            f"attribution.{wanted}",
            "delay_attribution",
            current.reference,
            f"{current.minutes}m {current.cause}/{current.responsibility}",
        )
    return get_attribution(store, reference)


def attribution_coverage(store: Store, from_date: str, to_date: str) -> values.Report:
    """How much recorded delay is explained, and by whom.

    Judged over live running records with a positive delay: total
    delay minutes, live attributed minutes, the unattributed
    remainder, and the split by cause, responsibility and status.
    Disputed minutes are stated separately -- they are explained
    on paper and contested in fact.
    """
    first, last = values.year_range_text(from_date, to_date)
    delay_row = store.fetchone(
        "SELECT COUNT(*) AS records, COALESCE(SUM(r.delay_min), 0) AS minutes "
        "FROM running_records r JOIN services s ON s.id = r.service_id "
        "WHERE r.status = 'live' AND r.delay_min > 0 "
        "AND s.service_date BETWEEN ? AND ?",
        (first, last),
    )
    total_records = int(delay_row["records"]) if delay_row else 0
    total_minutes = int(delay_row["minutes"]) if delay_row else 0
    split_rows = store.fetchall(
        "SELECT a.cause AS cause, a.responsibility AS responsibility, "
        "a.status AS status, a.minutes AS minutes "
        "FROM delay_attributions a "
        "JOIN running_records r ON r.id = a.running_record_id "
        "JOIN services s ON s.id = r.service_id "
        "WHERE a.status <> 'withdrawn' AND r.status = 'live' "
        "AND s.service_date BETWEEN ? AND ?",
        (first, last),
    )
    by_cause: dict[str, int] = {}
    by_responsibility: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in split_rows:
        minutes = int(row["minutes"])
        by_cause[str(row["cause"])] = by_cause.get(str(row["cause"]), 0) + minutes
        party = str(row["responsibility"])
        by_responsibility[party] = by_responsibility.get(party, 0) + minutes
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + minutes
    attributed = sum(by_status.values())
    settled = by_status.get("agreed", 0) + by_status.get("final", 0)
    return values.range_entry(
        first,
        last,
        late_records=total_records,
        delay_minutes=total_minutes,
        attributed_minutes=attributed,
        unattributed_minutes=total_minutes - attributed,
        attributed_percent=(
            None if total_minutes == 0 else round(attributed / total_minutes * 100, 1)
        ),
        settled_minutes=settled,
        disputed_minutes=by_status.get("disputed", 0),
        proposed_minutes=by_status.get("proposed", 0),
        by_cause=[
            {"cause": cause, "minutes": minutes}
            for cause, minutes in sorted(by_cause.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        by_responsibility=[
            {"responsibility": party, "minutes": minutes}
            for party, minutes in sorted(by_responsibility.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        by_status=[
            {"status": status, "minutes": by_status.get(status, 0)} for status in _LIVE_STATUSES
        ],
    )


def unattributed_delays(
    store: Store, from_date: str, to_date: str, *, minimum_min: int = 5
) -> list[values.Report]:
    """Late live records whose delay is not fully explained, worst first."""
    first, last = values.year_range_text(from_date, to_date)
    floor = values.int_range(minimum_min, "minimum_min", 1, 1440)
    gap_rows = store.fetchall(
        "SELECT r.reference AS reference, s.code AS service, "
        "s.service_date AS date, r.station_code AS station, "
        "r.event_kind AS event, r.delay_min AS delay, r.reason AS reason, "
        "COALESCE(SUM(CASE WHEN a.status <> 'withdrawn' THEN a.minutes END), 0) "
        "AS attributed FROM running_records r "
        "JOIN services s ON s.id = r.service_id "
        "LEFT JOIN delay_attributions a ON a.running_record_id = r.id "
        "WHERE r.status = 'live' AND r.delay_min >= ? "
        "AND s.service_date BETWEEN ? AND ? "
        "GROUP BY r.id HAVING attributed < r.delay_min "
        "ORDER BY (r.delay_min - attributed) DESC, s.service_date, s.code",
        (floor, first, last),
    )
    return [
        {
            "reference": row["reference"],
            "service": row["service"],
            "date": row["date"],
            "station": row["station"],
            "event": row["event"],
            "delay_min": int(row["delay"]),
            "reason": row["reason"],
            "attributed_minutes": int(row["attributed"]),
            "unattributed_minutes": int(row["delay"]) - int(row["attributed"]),
        }
        for row in gap_rows
    ]

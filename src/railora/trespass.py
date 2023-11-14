"""Trespass and lineside-incursion reports.

Split from lineside inspections at the seam the domain already had:
inspections grade the boundary, trespass reports record the moments
the boundary failed -- a person, livestock or debris on the line, a
gate left open, a near miss. Each report pins a measured position on
one section, optionally names the crossing it happened at and the
incident it became, and stays open until closed with a note; the
hotspot report ranks sections by repeat incursions so fencing money
goes where the fence is actually being beaten.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import crossings, incidents, network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

TRESPASS_KINDS = (
    "trespass",
    "vandalism",
    "near_miss",
    "gate_left_open",
    "livestock",
    "debris",
)
TRESPASS_STATUSES = ("open", "closed")


@dataclass(frozen=True)
class TrespassReport(records.Record):
    id: int
    reference: str
    section_id: int
    position_m: int
    kind: str
    reported_on: str
    reported_min: int
    description: str
    crossing_code: str | None
    incident_id: int | None
    status: str
    closed_on: str | None
    closed_by: str | None
    closure_note: str
    created_by: str
    section: str = ""

    presentation_drop = ("section_id",)

    def presentation_extra(self) -> values.Report:
        return {"reported_at": values.format_clock(self.reported_min)}


_TRESPASS_SELECT = (
    "SELECT tr.*, sec.from_code || '-' || sec.to_code AS section "
    "FROM trespass_reports tr JOIN sections sec ON sec.id = tr.section_id "
)
_trespass_from_row = records.row_factory(TrespassReport)

get_trespass = records.reference_getter(
    _TRESPASS_SELECT + "WHERE tr.reference = ?", _trespass_from_row, "trespass report"
)


def report_trespass(
    store: Store,
    actor: str | None,
    section_from: str,
    section_to: str,
    *,
    position_m: int,
    kind: str,
    reported_on: str,
    reported_min: int,
    description: str,
    crossing_code: str | None = None,
    incident_id: int | None = None,
) -> TrespassReport:
    """Report trespass or its cousins at a measured place on a section."""

    report_kind = values.require_choice(kind, TRESPASS_KINDS, field="trespass kind")
    position = values.int_range(position_m, "position_m", 0, 500000)
    reported_day = values.parse_date(reported_on, field="reported_on")
    minute = values.int_range(reported_min, "reported_min", 0, 1439)
    text = values.require_text(description, field="description", max_length=500)
    with store.mutation(actor) as who:
        section = network.require_section(store, section_from, section_to)
        if position > section.length_m:
            raise ValidationError(
                f"position {position}m is past the {section.length_m}m section",
                code="trespass_position",
            )
        named_crossing = None
        if crossing_code:
            crossing = crossings.get_crossing(store, crossing_code)
            if crossing.section_id != section.id:
                raise ConflictError(
                    f"crossing {crossing.code} is on {crossing.section}, not {section.label}",
                    code="trespass_crossing_section",
                )
            named_crossing = crossing.code
        linked_incident = None
        if incident_id is not None:
            linked_incident = incidents.get_incident(store, incident_id).id
        reference = records.new_reference(store, "trespass_reports", "TR")
        reported_at = utc_now_iso()
        store.execute(
            "INSERT INTO trespass_reports(reference, section_id, position_m, kind, "
            "reported_on, reported_min, description, crossing_code, incident_id, "
            "status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                reference,
                section.id,
                position,
                report_kind,
                reported_day.isoformat(),
                minute,
                text,
                named_crossing,
                linked_incident,
                who,
                reported_at,
            ),
        )
        store.audit(
            who,
            "lineside.trespass",
            "section",
            section.label,
            f"{report_kind} at {position}m {reference}",
        )
    return get_trespass(store, reference)


def close_trespass(
    store: Store, actor: str | None, reference: str, *, closed_on: str, note: str = ""
) -> TrespassReport:
    """Close a trespass report once the place is made safe or watched."""
    closed_day = values.parse_date(closed_on, field="closed_on")
    closure_note = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        report = get_trespass(store, reference)
        if report.status == "closed":
            raise StateError(
                f"trespass report {report.reference} is already closed",
                code="trespass_closed",
            )
        if closed_day.isoformat() < report.reported_on:
            raise ValidationError(
                "a report cannot close before it was reported",
                code="trespass_closure_date",
            )
        store.execute(
            "UPDATE trespass_reports SET status = 'closed', closed_on = ?, "
            "closed_by = ?, closure_note = ? WHERE reference = ?",
            (closed_day.isoformat(), who, closure_note, report.reference),
        )
        store.audit(
            who,
            "lineside.trespass_close",
            "section",
            report.section,
            report.reference,
        )
    return get_trespass(store, reference)


def list_trespass(
    store: Store,
    *,
    report_kind: str | None = None,
    report_status: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    report_crossing: str | None = None,
) -> list[TrespassReport]:
    """Trespass reports, open and newest first, optionally filtered."""
    filters = (
        values.choice_or_none(report_kind, TRESPASS_KINDS, field="trespass kind"),
        values.choice_or_none(report_status, TRESPASS_STATUSES, field="status"),
        network.section_filter_id(store, section_from, section_to),
        crossings.crossing_code_or_none(store, report_crossing),
    )
    report_listing = records.filtered_list
    return report_listing(
        store,
        _TRESPASS_SELECT,
        ("tr.kind", "tr.status", "tr.section_id", "tr.crossing_code"),
        filters,
        "CASE tr.status WHEN 'open' THEN 0 ELSE 1 END, "
        "tr.reported_on DESC, tr.reported_min DESC, tr.id DESC",
        _trespass_from_row,
    )


def trespass_hotspots(
    store: Store, from_date: str, to_date: str, *, bucket_m: int = 1000
) -> values.Report:
    """Where trespass clusters: reports bucketed along each section.

    A hotspot is a place, not a count: reports are bucketed into
    ``bucket_m`` stretches of their section over the range, weighted
    with near misses counting treble, so fencing money follows the
    gap people actually use. Open reports are named beside the
    totals because a watched hotspot and an ignored one differ.
    """
    hotspot_start, hotspot_end = values.year_range_text(from_date, to_date)
    bucket = values.int_range(bucket_m, "bucket_m", 100, 100000)
    hotspot_rows = records.dict_rows(
        store,
        "SELECT sec.from_code || '-' || sec.to_code AS section, "
        "(tr.position_m / ?) * ? AS bucket_from_m, "
        "COUNT(*) AS reports, "
        "SUM(tr.kind = 'near_miss') AS near_misses, "
        "SUM(tr.status = 'open') AS open_reports, "
        "COUNT(DISTINCT tr.crossing_code) AS crossings_named, "
        "MAX(tr.reported_on) AS latest_on "
        "FROM trespass_reports tr JOIN sections sec ON sec.id = tr.section_id "
        "WHERE tr.reported_on BETWEEN ? AND ? "
        "GROUP BY tr.section_id, bucket_from_m "
        "ORDER BY reports + 2 * near_misses DESC, section, bucket_from_m",
        (bucket, bucket, hotspot_start, hotspot_end),
    )
    hotspots: list[values.Report] = []
    for row in hotspot_rows:
        weighted = int(str(row["reports"])) + 2 * int(str(row["near_misses"]))
        hotspots.append(
            {
                **row,
                "bucket_to_m": int(str(row["bucket_from_m"])) + bucket,
                "weighted_score": weighted,
                "hotspot": weighted >= 5,
            }
        )
    return {
        **values.range_fields(hotspot_start, hotspot_end),
        "bucket_m": bucket,
        "hotspots": hotspots,
        "hotspot_count": sum(1 for entry in hotspots if entry["hotspot"]),
        "total_reports": sum(int(str(entry["reports"])) for entry in hotspots),
    }

"""Lineside safety: fencing, boundary and vegetation inspections.

The boundary is what keeps the road, livestock and trespassers off
the line, and vegetation is what quietly takes a crossing's sighting
away. Inspections walk a measured stretch of one section on one side
and grade what they find; anything worse than good names its defects
and carries a remedial due date -- a week for critical, a month for
poor, a quarter for fair unless the inspector states tighter -- so
an open remedial past its date is a visible debt, not a note in a
book. A vegetation inspection that finds sighting obstructed must
name the crossing it blinds, on the same section, which is how a
hedge becomes a crossing-safety fact instead of scenery. Trespass
reports and their hotspots follow in this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import assets, crossings, incidents, network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

INSPECTION_KINDS = ("fencing", "boundary", "vegetation")
SIDES = ("up", "down", "both")
REMEDIAL_STATUSES = ("none", "open", "done")
_REMEDIAL_DAYS = {"fair": 90, "poor": 30, "critical": 7}


@dataclass(frozen=True)
class LinesideInspection(records.Record):
    id: int
    reference: str
    section_id: int
    kind: str
    side: str
    from_m: int
    to_m: int
    condition_grade: str
    defects: str
    vegetation_height_cm: int | None
    crossing_code: str | None
    sighting_obstructed: bool
    inspected_on: str
    inspector: str
    remedial_due_on: str | None
    remedial_status: str
    remedial_done_on: str | None
    created_by: str
    section: str = ""

    presentation_drop = ("section_id",)

    @property
    def length_m(self) -> int:
        return self.to_m - self.from_m

    def dated_dict(self, on_day: date) -> values.Report:
        """Presentation as of a day, with remedial debt judged."""
        entry = self.to_dict()
        entry["length_m"] = self.length_m
        overdue = (
            self.remedial_status == "open"
            and self.remedial_due_on is not None
            and self.remedial_due_on < on_day.isoformat()
        )
        entry["remedial_overdue"] = overdue
        entry["remedial_overdue_days"] = (
            (on_day - date.fromisoformat(self.remedial_due_on)).days
            if overdue and self.remedial_due_on
            else 0
        )
        return entry


_INSPECTION_SELECT = (
    "SELECT li.*, sec.from_code || '-' || sec.to_code AS section "
    "FROM lineside_inspections li JOIN sections sec ON sec.id = li.section_id "
)
_inspection_from_row = records.row_factory(LinesideInspection)

get_inspection = records.reference_getter(
    _INSPECTION_SELECT + "WHERE li.reference = ?",
    _inspection_from_row,
    "lineside inspection",
)


def record_inspection(
    store: Store,
    actor: str | None,
    from_station: str,
    to_station: str,
    *,
    inspection_kind: str,
    from_m: int,
    to_m: int,
    condition_grade: str,
    inspected_on: str,
    inspector: str,
    side: str = "both",
    defects: str = "",
    vegetation_height_cm: int | None = None,
    crossing_code: str | None = None,
    sighting_obstructed: bool = False,
    remedial_due_on: str | None = None,
) -> LinesideInspection:
    """Record one lineside inspection over a measured stretch."""
    chosen_kind = values.require_choice(inspection_kind, INSPECTION_KINDS, field="inspection kind")
    chosen_side = values.require_choice(side, SIDES, field="side")
    grade = assets.require_condition(condition_grade)
    start_m = values.int_range(from_m, "from_m", 0, 500000)
    end_m = values.int_range(to_m, "to_m", 0, 500000)
    if end_m <= start_m:
        raise ValidationError(
            "an inspection stretch must end past where it starts",
            code="lineside_stretch",
        )
    inspected_day = values.parse_date(inspected_on, field="inspected_on")
    examiner = values.require_text(inspector, field="inspector", max_length=80)
    defect_text = values.optional_text(defects, field="defects", max_length=500)
    if grade == "good" and defect_text:
        raise ValidationError(
            "a good inspection names no defects; grade it fair or worse",
            code="lineside_defects",
        )
    if grade != "good" and not defect_text:
        raise ValidationError(
            f"a {grade} inspection must name its defects",
            code="lineside_defects",
        )
    height = None
    if vegetation_height_cm is not None:
        if chosen_kind != "vegetation":
            raise ValidationError(
                "vegetation height belongs to a vegetation inspection",
                code="lineside_vegetation_height",
            )
        height = values.int_range(vegetation_height_cm, "vegetation_height_cm", 0, 3000)
    if sighting_obstructed and chosen_kind != "vegetation":
        raise ValidationError(
            "only vegetation obstructs sighting; fencing and boundary "
            "defects are recorded as defects",
            code="lineside_sighting_kind",
        )
    if sighting_obstructed and not crossing_code:
        raise ValidationError(
            "obstructed sighting must name the crossing it blinds",
            code="lineside_sighting_crossing",
        )
    stated_due = (
        values.parse_date(remedial_due_on, field="remedial_due_on") if remedial_due_on else None
    )
    if grade == "good" and stated_due is not None:
        raise ValidationError(
            "a good inspection carries no remedial work",
            code="lineside_remedial",
        )
    due_day = stated_due
    if grade != "good" and due_day is None:
        due_day = inspected_day + timedelta(days=_REMEDIAL_DAYS[grade])
    if due_day is not None and due_day < inspected_day:
        raise ValidationError(
            "remedial work cannot fall due before the inspection",
            code="lineside_remedial_date",
        )
    with store.mutation(actor) as who:
        section = network.require_section(store, from_station, to_station)
        if end_m > section.length_m:
            raise ValidationError(
                f"stretch ends at {end_m}m, past the {section.length_m}m section",
                code="lineside_stretch",
            )
        linked_crossing = None
        if crossing_code:
            crossing = crossings.get_crossing(store, crossing_code)
            if crossing.section_id != section.id:
                raise ConflictError(
                    f"crossing {crossing.code} is on {crossing.section}, not {section.label}",
                    code="lineside_crossing_section",
                )
            if not (start_m <= crossing.position_m <= end_m):
                raise ConflictError(
                    f"crossing {crossing.code} stands at {crossing.position_m}m, "
                    f"outside the {start_m}-{end_m}m stretch",
                    code="lineside_crossing_stretch",
                )
            linked_crossing = crossing.code
        reference = records.new_reference(store, "lineside_inspections", "LI")
        inspected_at = utc_now_iso()
        store.execute(
            "INSERT INTO lineside_inspections(reference, section_id, kind, side, "
            "from_m, to_m, condition_grade, defects, vegetation_height_cm, "
            "crossing_code, sighting_obstructed, inspected_on, inspector, "
            "remedial_due_on, remedial_status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                section.id,
                chosen_kind,
                chosen_side,
                start_m,
                end_m,
                grade,
                defect_text,
                height,
                linked_crossing,
                int(sighting_obstructed),
                inspected_day.isoformat(),
                examiner,
                due_day.isoformat() if due_day else None,
                "open" if due_day else "none",
                who,
                inspected_at,
            ),
        )
        store.audit(
            who,
            "lineside.inspect",
            "section",
            section.label,
            f"{inspection_kind} {grade} {reference}",
        )
    return get_inspection(store, reference)


def complete_remedial(
    store: Store, actor: str | None, reference: str, *, done_on: str, note: str = ""
) -> LinesideInspection:
    """Mark an inspection's remedial work done, dated and noted."""
    done_day = values.parse_date(done_on, field="done_on")
    completion_note = values.optional_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        inspection = get_inspection(store, reference)
        if inspection.remedial_status != "open":
            raise StateError(
                f"inspection {inspection.reference} has remedial status "
                f"{inspection.remedial_status}, not open",
                code="lineside_remedial_status",
            )
        if done_day.isoformat() < inspection.inspected_on:
            raise ValidationError(
                "remedial work cannot finish before the inspection",
                code="lineside_remedial_date",
            )
        store.execute(
            "UPDATE lineside_inspections SET remedial_status = 'done', "
            "remedial_done_on = ? WHERE reference = ?",
            (done_day.isoformat(), inspection.reference),
        )
        store.audit(
            who,
            "lineside.remedial_done",
            "section",
            inspection.section,
            f"{inspection.reference} {completion_note}".strip(),
        )
    return get_inspection(store, reference)


def list_inspections(
    store: Store,
    *,
    inspection_kind: str | None = None,
    remedial: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    inspection_crossing: str | None = None,
) -> list[LinesideInspection]:
    """Lineside inspections, open remedial debt first, optionally filtered."""
    filters = (
        values.choice_or_none(inspection_kind, INSPECTION_KINDS, field="inspection kind"),
        values.choice_or_none(remedial, REMEDIAL_STATUSES, field="remedial status"),
        network.section_filter_id(store, section_from, section_to),
        crossings.crossing_code_or_none(store, inspection_crossing),
    )
    inspection_listing = records.filtered_list
    return inspection_listing(
        store,
        _INSPECTION_SELECT,
        ("li.kind", "li.remedial_status", "li.section_id", "li.crossing_code"),
        filters,
        "CASE li.remedial_status WHEN 'open' THEN 0 ELSE 1 END, "
        "li.remedial_due_on, li.inspected_on DESC, li.id DESC",
        _inspection_from_row,
    )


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

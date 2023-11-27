"""Station cleaning and presentation inspections.

An inspection scores one area 0-100 -- optionally one named facility
or retail unit, so a dirty cafe and a dirty concourse are
distinguishable -- and the grade band is derived from the score so
it cannot be flattered independently of it. A score under 70 must
name its defects and carries a remedial due date (a week when poor,
a fortnight when merely fair, unless the inspector states tighter);
an open remedial past its date is a visible debt in the report, not
a note in a book.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from railora import facilities, network, records, retail, values
from railora.errors import ConflictError
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, parse_date, require_choice, require_int_range

CLEANING_AREAS = (
    "concourse",
    "platform",
    "toilets",
    "waiting_room",
    "ticket_hall",
    "subway",
    "retail",
    "facility",
)
REMEDIAL_STATUSES = ("none", "open", "done")


def cleaning_grade(score: int) -> str:
    """Presentation band for a 0-100 cleaning score."""
    if score >= 90:
        return "excellent"
    if score >= 75:
        return "good"
    if score >= 60:
        return "fair"
    return "poor"


@dataclass(frozen=True)
class CleaningInspection(records.Record):
    id: int
    reference: str
    station_code: str
    area: str
    facility_code: str | None
    retail_unit_code: str | None
    score: int
    inspector: str
    inspected_on: str
    defects: str
    remedial_due_on: str | None
    remedial_status: str
    remedial_done_on: str | None
    created_by: str

    presentation_drop = ("id",)

    @property
    def grade(self) -> str:
        return cleaning_grade(self.score)

    def presentation_extra(self) -> values.Report:
        return {"grade": self.grade}


_CLEANING_SELECT = "SELECT * FROM cleaning_inspections "
_cleaning_from_row = records.row_factory(CleaningInspection)
get_cleaning = records.reference_getter(
    _CLEANING_SELECT + "WHERE reference = ?", _cleaning_from_row, "cleaning inspection"
)


def record_cleaning(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    area: str,
    score: int,
    inspector: str,
    inspected_on: str,
    facility_code: str | None = None,
    retail_unit_code: str | None = None,
    defects: str = "",
    remedial_days: int | None = None,
) -> CleaningInspection:
    """Score one area's presentation; a poor score creates a remedial."""
    chosen_area = require_choice(area, CLEANING_AREAS, field="area")
    points = require_int_range(score, field="score", minimum=0, maximum=100)
    who_inspected = values.require_text(inspector, field="inspector")
    day = parse_date(inspected_on, field="inspected_on")
    defect_text = values.optional_text(defects, field="defects", max_length=1000)
    if points < 70 and not defect_text:
        raise ConflictError("a score under 70 must name its defects", code="cleaning_defects")
    if (chosen_area == "facility") != bool(facility_code):
        raise ConflictError(
            "a facility inspection names its facility, and only that area does",
            code="cleaning_facility_area",
        )
    if (chosen_area == "retail") != bool(retail_unit_code):
        raise ConflictError(
            "a retail inspection names its unit, and only that area does",
            code="cleaning_retail_area",
        )
    remedial_due: str | None = None
    remedial_status = "none"
    if points < 70 or remedial_days is not None:
        days = values.inspection_interval(7 if points < 60 else 14, remedial_days)
        remedial_due = (day + timedelta(days=days)).isoformat()
        remedial_status = "open"
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        facility = (
            facilities.get_facility(store, station, facility_code).code if facility_code else None
        )
        unit = retail.get_unit(store, station, retail_unit_code).code if retail_unit_code else None
        reference = records.new_reference(store, "cleaning_inspections", "CL")
        store.execute(
            "INSERT INTO cleaning_inspections(reference, station_code, area, "
            "facility_code, retail_unit_code, score, inspector, inspected_on, "
            "defects, remedial_due_on, remedial_status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                chosen_area,
                facility,
                unit,
                points,
                who_inspected,
                day.isoformat(),
                defect_text,
                remedial_due,
                remedial_status,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "cleaning.inspect",
            "cleaning_inspection",
            reference,
            f"{chosen_area} {points} {cleaning_grade(points)}",
        )
    return get_cleaning(store, reference)


def complete_remedial(
    store: Store, actor: str | None, reference: str, *, done_on: str
) -> CleaningInspection:
    day = parse_date(done_on, field="done_on").isoformat()
    with store.mutation(actor) as who:
        inspection = get_cleaning(store, reference)
        if inspection.remedial_status != "open":
            raise ConflictError(
                f"cleaning remedial is {inspection.remedial_status}, not open",
                code="cleaning_remedial_state",
            )
        if day < inspection.inspected_on:
            raise ConflictError(
                "a remedial cannot complete before the inspection",
                code="cleaning_remedial_date",
            )
        store.execute(
            "UPDATE cleaning_inspections SET remedial_status = 'done', "
            "remedial_done_on = ? WHERE id = ?",
            (day, inspection.id),
        )
        store.audit(who, "cleaning.remedial.done", "cleaning_inspection", reference, day)
    return get_cleaning(store, reference)


def list_cleaning(
    store: Store,
    *,
    station_code: str | None = None,
    area: str | None = None,
    remedial_status: str | None = None,
) -> list[CleaningInspection]:
    station = network.station_code_or_none(store, station_code)
    return records.filtered_list(
        store,
        _CLEANING_SELECT,
        ("station_code", "area", "remedial_status"),
        (
            station,
            choice_or_none(area, CLEANING_AREAS, field="area"),
            choice_or_none(remedial_status, REMEDIAL_STATUSES, field="remedial_status"),
        ),
        "inspected_on DESC, station_code, area",
        _cleaning_from_row,
    )


def cleaning_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Presentation scores and remedial debt by station over a range."""
    first, last = values.year_range_text(from_date, to_date)
    items = [item for item in list_cleaning(store) if first <= item.inspected_on <= last]
    by_station: dict[str, list[CleaningInspection]] = {}
    for item in items:
        by_station.setdefault(item.station_code, []).append(item)
    stations = [
        {
            "station": station,
            "inspections": len(group),
            "mean_score": values.mean_or_none(sum(item.score for item in group), len(group)),
            "poor": sum(1 for item in group if item.grade == "poor"),
            "remedial_open": sum(1 for item in group if item.remedial_status == "open"),
            "remedial_overdue": sum(
                1
                for item in group
                if item.remedial_status == "open"
                and item.remedial_due_on is not None
                and item.remedial_due_on < last
            ),
        }
        for station, group in sorted(by_station.items())
    ]
    return {**values.range_fields(first, last), "stations": stations}

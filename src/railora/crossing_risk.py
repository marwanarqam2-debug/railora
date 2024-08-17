"""Crossing risk assessment: exposure, sighting, speed and history.

The score is arithmetic an assessor can argue with, not a black box:
the traffic moment (trains times road vehicles a day) on a log scale,
the sighting shortfall against nine seconds of train approach, train
and road speed, a credit for the protection kit fitted, and the
weighted misuse, near-miss and collision history of the year before
the assessment. Bands set the review clock -- an intolerable crossing
is looked at again within the month, a low one within the year -- and
a high or intolerable band must carry a recommendation, because a
score nobody acts on is decoration. Measured inputs default from the
register and may be overridden with what the assessor found on site;
the assessment stores what was judged, so a later register edit does
not rewrite history.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import timedelta

from railora import crossings, records, values
from railora.errors import ValidationError
from railora.store import Store, utc_now_iso

RISK_BANDS = ("low", "medium", "high", "intolerable")
_REVIEW_DAYS = {"low": 365, "medium": 180, "high": 90, "intolerable": 30}
_PROTECTION_CREDIT = {
    "barriers": 15,
    "lights_and_bells": 10,
    "lights": 7,
    "bells": 7,
    "passive": 0,
}


def risk_band(score: int) -> str:
    """The band a 0-100 score falls in."""
    if score < 25:
        return "low"
    if score < 50:
        return "medium"
    if score < 75:
        return "high"
    return "intolerable"


def _speed_points(train_speed_kmh: int, road_speed_kmh: int) -> int:
    """Speed exposure: faster trains and faster roads both shorten gaps."""
    train = (
        0
        if train_speed_kmh <= 40
        else 5
        if train_speed_kmh <= 80
        else 10
        if train_speed_kmh <= 120
        else 15
        if train_speed_kmh <= 160
        else 20
    )
    road = (
        0
        if road_speed_kmh <= 30
        else 4
        if road_speed_kmh <= 50
        else 7
        if road_speed_kmh <= 70
        else 10
    )
    return train + road


def score_crossing(
    *,
    trains_per_day: int,
    road_vehicles_per_day: int,
    sight_distance_m: int,
    train_speed_kmh: int,
    road_speed_kmh: int,
    protection: str,
    misuse_events: int = 0,
    near_misses: int = 0,
    collisions: int = 0,
) -> values.Report:
    """Score one crossing from stated facts, with the parts named.

    Every component is returned beside the total so the assessor --
    and a later auditor -- can see whether exposure, sighting, speed
    or history is what makes this crossing dangerous, which is also
    what decides whether the remedy is barriers, vegetation clearance
    or closure.
    """
    moment = trains_per_day * road_vehicles_per_day
    exposure = min(35, round(7 * math.log10(moment))) if moment > 0 else 0
    required = crossings.required_sight_distance_m(train_speed_kmh)
    shortfall = max(0, required - sight_distance_m)
    sighting = min(25, math.ceil(25 * shortfall / required)) if required else 0
    speed = _speed_points(train_speed_kmh, road_speed_kmh)
    history = min(15, misuse_events * 2 + near_misses * 5 + collisions * 15)
    credit = _PROTECTION_CREDIT.get(protection, 0)
    total = max(0, min(100, exposure + sighting + speed + history - credit))
    return {
        "risk_score": total,
        "risk_band": risk_band(total),
        "traffic_moment": moment,
        "required_sight_distance_m": required,
        "sighting_shortfall_m": shortfall,
        "components": {
            "exposure": exposure,
            "sighting": sighting,
            "speed": speed,
            "history": history,
            "protection_credit": credit,
        },
    }


@dataclass(frozen=True)
class CrossingAssessment(records.Record):
    id: int
    reference: str
    crossing_code: str
    assessed_on: str
    assessor: str
    sight_distance_m: int
    trains_per_day: int
    train_speed_kmh: int
    road_speed_kmh: int
    road_vehicles_per_day: int
    risk_score: int
    risk_band: str
    recommendation: str
    next_review_on: str
    created_by: str

    def presentation_extra(self) -> values.Report:
        scored = score_crossing(
            trains_per_day=self.trains_per_day,
            road_vehicles_per_day=self.road_vehicles_per_day,
            sight_distance_m=self.sight_distance_m,
            train_speed_kmh=self.train_speed_kmh,
            road_speed_kmh=self.road_speed_kmh,
            protection="passive",
        )
        return {
            "traffic_moment": scored["traffic_moment"],
            "sighting_shortfall_m": scored["sighting_shortfall_m"],
        }


_ASSESSMENT_SELECT = "SELECT * FROM crossing_assessments "
_assessment_from_row = records.row_factory(CrossingAssessment)

get_assessment = records.reference_getter(
    _ASSESSMENT_SELECT + "WHERE reference = ?",
    _assessment_from_row,
    "crossing assessment",
)


def _history_counts(
    store: Store, crossing_code: str, assessed_on: str
) -> tuple[int, int, int]:
    """Misuse, near-miss and collision counts in the prior year."""
    row = records.require_row(
        store.fetchone(
            "SELECT "
            "SUM(kind = 'misuse') AS misuse, "
            "SUM(kind = 'near_miss') AS near_miss, "
            "SUM(kind = 'collision') AS collision "
            "FROM crossing_events WHERE crossing_code = ? "
            "AND occurred_on <= ? AND occurred_on > date(?, '-365 days')",
            (crossing_code, assessed_on, assessed_on),
        ),
        "crossing history",
    )
    return (
        int(row["misuse"] or 0),
        int(row["near_miss"] or 0),
        int(row["collision"] or 0),
    )


def assess_crossing(
    store: Store,
    actor: str | None,
    crossing_code: str,
    *,
    assessed_on: str,
    assessor: str,
    sight_distance_m: int | None = None,
    trains_per_day: int | None = None,
    train_speed_kmh: int | None = None,
    road_speed_kmh: int | None = None,
    road_vehicles_per_day: int | None = None,
    recommendation: str = "",
    next_review_on: str | None = None,
) -> CrossingAssessment:
    """Assess one crossing; measured inputs default from the register."""
    assessed_day = values.parse_date(assessed_on, field="assessed_on")
    examiner = values.require_text(assessor, field="assessor", max_length=80)
    advice = values.optional_text(
        recommendation, field="recommendation", max_length=500
    )
    stated_review = (
        values.parse_date(next_review_on, field="next_review_on")
        if next_review_on
        else None
    )
    with store.mutation(actor) as who:
        crossing = crossings.live_crossing(store, crossing_code, "assessed")
        if assessed_day.isoformat() < crossing.installed_on:
            raise ValidationError(
                f"crossing {crossing.code} was installed on {crossing.installed_on}",
                code="assessment_before_install",
            )
        sighting = values.int_range(
            crossing.sight_distance_m if sight_distance_m is None else sight_distance_m,
            "sight_distance_m",
            0,
            5000,
        )
        trains = values.int_range(
            crossing.trains_per_day if trains_per_day is None else trains_per_day,
            "trains_per_day",
            0,
            2000,
        )
        train_speed = values.int_range(
            crossing.section_max_speed_kmh
            if train_speed_kmh is None
            else train_speed_kmh,
            "train_speed_kmh",
            5,
            400,
        )
        road_speed = values.int_range(
            crossing.road_speed_kmh if road_speed_kmh is None else road_speed_kmh,
            "road_speed_kmh",
            5,
            130,
        )
        vehicles = values.int_range(
            crossing.road_vehicles_per_day
            if road_vehicles_per_day is None
            else road_vehicles_per_day,
            "road_vehicles_per_day",
            0,
            200000,
        )
        misuse, near_misses, collisions = _history_counts(
            store, crossing.code, assessed_day.isoformat()
        )
        scored = score_crossing(
            trains_per_day=trains,
            road_vehicles_per_day=vehicles,
            sight_distance_m=sighting,
            train_speed_kmh=train_speed,
            road_speed_kmh=road_speed,
            protection=crossing.protection,
            misuse_events=misuse,
            near_misses=near_misses,
            collisions=collisions,
        )
        band = str(scored["risk_band"])
        if band in ("high", "intolerable") and not advice:
            raise ValidationError(
                f"a {band} assessment must carry a recommendation",
                code="assessment_recommendation",
            )
        review_day = stated_review or assessed_day + timedelta(days=_REVIEW_DAYS[band])
        if review_day <= assessed_day:
            raise ValidationError(
                "next review must fall after the assessment",
                code="assessment_review_date",
            )
        reference = records.new_reference(store, "crossing_assessments", "CA")
        assessed_at = utc_now_iso()
        store.execute(
            "INSERT INTO crossing_assessments(reference, crossing_code, assessed_on, "
            "assessor, sight_distance_m, trains_per_day, train_speed_kmh, "
            "road_speed_kmh, road_vehicles_per_day, risk_score, risk_band, "
            "recommendation, next_review_on, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                crossing.code,
                assessed_day.isoformat(),
                examiner,
                sighting,
                trains,
                train_speed,
                road_speed,
                vehicles,
                int(str(scored["risk_score"])),
                band,
                advice,
                review_day.isoformat(),
                who,
                assessed_at,
            ),
        )
        store.audit(
            who,
            "crossing.assess",
            "level_crossing",
            crossing.code,
            f"{band} {scored['risk_score']} {reference}",
        )
    return get_assessment(store, reference)


def list_assessments(
    store: Store,
    *,
    assessed_crossing: str | None = None,
    band: str | None = None,
) -> list[CrossingAssessment]:
    """Assessments, highest score first, optionally filtered."""
    filters = (
        crossings.crossing_code_or_none(store, assessed_crossing),
        values.choice_or_none(band, RISK_BANDS, field="risk band"),
    )
    assessment_listing = records.filtered_list
    return assessment_listing(
        store,
        _ASSESSMENT_SELECT,
        ("crossing_code", "risk_band"),
        filters,
        "risk_score DESC, assessed_on DESC, id DESC",
        _assessment_from_row,
    )


def preview_assessment(
    store: Store,
    crossing_code: str,
    *,
    sight_distance_m: int | None = None,
    trains_per_day: int | None = None,
    road_vehicles_per_day: int | None = None,
    protection: str | None = None,
) -> values.Report:
    """What the score would be with different sighting, traffic or kit.

    The what-if an upgrade case is built from: clear the vegetation,
    fit barriers, divert the road -- each previewed against the
    register facts without writing an assessment nobody performed.
    """
    preview_subject = crossings.get_crossing(store, crossing_code)
    chosen_protection = (
        values.require_choice(
            protection,
            ("passive", "lights", "bells", "lights_and_bells", "barriers"),
            field="protection",
        )
        if protection
        else preview_subject.protection
    )
    scored = score_crossing(
        trains_per_day=preview_subject.trains_per_day
        if trains_per_day is None
        else trains_per_day,
        road_vehicles_per_day=(
            preview_subject.road_vehicles_per_day
            if road_vehicles_per_day is None
            else road_vehicles_per_day
        ),
        sight_distance_m=(
            preview_subject.sight_distance_m
            if sight_distance_m is None
            else sight_distance_m
        ),
        train_speed_kmh=preview_subject.section_max_speed_kmh,
        road_speed_kmh=preview_subject.road_speed_kmh,
        protection=chosen_protection,
    )
    return {"crossing": preview_subject.code, "protection": chosen_protection, **scored}

"""Seasonal activations: a plan switched on by weather, priced by day.

Activation is where a seasonal plan meets the sky: a qualifying
reading that meets every stated threshold switches the plan on, or
a person does, with a second person's authority and a stated
reason. One live activation per kind keeps two leaf-fall timetables
from running at once. While an activation covers a day its speed
cap joins the effective speed on every section and its extra
minutes price into the day's published services leg by leg, so the
seasonal timetable is a measured allowance, not a hope.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, scheduling, timetable, values, weather
from railora.errors import ConflictError, StateError, ValidationError, second_person
from railora.records import store_filter
from railora.store import Store, utc_now_iso
from railora.weather_seasons import SeasonalPlan, get_plan

ACTIVATION_STATUSES = ("active", "ended")


@dataclass(frozen=True)
class SeasonalActivation(records.ReferencedRecord):
    id: int
    reference: str
    plan_code: str
    plan_kind: str
    speed_cap_kmh: int | None
    extra_minutes_per_leg: int
    reading_id: int | None
    reading_reference: str | None
    status: str
    activated_on: str
    activated_min: int
    ended_on: str | None
    ended_min: int | None
    activated_by: str
    authorised_by: str | None
    ended_by: str | None
    reason: str

    presentation_drop_extra = ("reading_id", "activated_min", "ended_min")

    @property
    def starts_at(self) -> int:
        return weather.moment(self.activated_on, self.activated_min)

    def covers_day(self, day: str) -> bool:
        return self.activated_on <= day and (
            self.ended_on is None or day <= self.ended_on
        )

    def presentation_extra(self) -> values.Report:
        return {
            "activated_at": values.format_clock(self.activated_min),
            "ended_at": values.format_clock(self.ended_min)
            if self.ended_min is not None
            else None,
            "manual": self.reading_id is None,
        }


_ACTIVATION_SELECT = (
    "SELECT a.*, p.kind AS plan_kind, p.speed_cap_kmh AS speed_cap_kmh, "
    "p.extra_minutes_per_leg AS extra_minutes_per_leg, "
    "w.reference AS reading_reference FROM seasonal_activations a "
    "JOIN seasonal_plans p ON p.code = a.plan_code "
    "LEFT JOIN weather_readings w ON w.id = a.reading_id "
)
_activation_from_row = records.row_factory(SeasonalActivation)
get_activation = records.reference_getter(
    _ACTIVATION_SELECT + "WHERE a.reference = ?",
    _activation_from_row,
    "seasonal activation",
)


def threshold_failures(
    plan: SeasonalPlan, reading: weather.WeatherReading
) -> list[str]:
    """Every stated threshold a reading fails, named for the refusal."""
    failures = []
    if reading.phenomenon != plan.trigger_phenomenon:
        failures.append(
            f"phenomenon {reading.phenomenon} is not the plan's {plan.trigger_phenomenon}"
        )
    if weather.severity_rank(reading.severity) < weather.severity_rank(
        plan.trigger_severity
    ):
        failures.append(f"severity {reading.severity} is under {plan.trigger_severity}")
    activations_checks = (
        (
            "adhesion_risk_at_least",
            reading.adhesion_risk,
            plan.adhesion_risk_at_least,
            ">=",
        ),
        (
            "temp_at_least_tenths",
            reading.temp_tenths_c,
            plan.temp_at_least_tenths,
            ">=",
        ),
        ("temp_at_most_tenths", reading.temp_tenths_c, plan.temp_at_most_tenths, "<="),
        ("gust_at_least_kmh", reading.gust_kmh, plan.gust_at_least_kmh, ">="),
        (
            "precip_at_least_tenths_mm",
            reading.precip_tenths_mm,
            plan.precip_at_least_tenths_mm,
            ">=",
        ),
    )
    for field_name, measured, threshold, sense in activations_checks:
        if threshold is None:
            continue
        met = measured is not None and (
            measured >= threshold if sense == ">=" else measured <= threshold
        )
        if not met:
            failures.append(f"{field_name} {threshold} not met by {measured}")
    return failures


def activate_plan(
    store: Store,
    actor: str | None,
    plan_code: str,
    *,
    activated_on: str,
    activated_min: int,
    reading_reference: values.MaybeStr = None,
    authorised_by: values.MaybeStr = None,
    reason: str = "",
) -> SeasonalActivation:
    """Activate a plan on a qualifying reading, or by hand with authority."""
    day = values.parse_date(activated_on, field="activated_on")
    start = values.int_range(activated_min, "activated_min", 0, 1439)
    why = values.note_text(reason, max_length=500)
    with store.mutation(actor) as who:
        activations_plan = get_plan(store, plan_code)
        if activations_plan.status != "active":
            raise StateError(
                f"plan {activations_plan.code} is {activations_plan.status}; "
                "only an approved plan activates",
                code="season_state",
            )
        if not activations_plan.covers(day):
            raise ValidationError(
                f"{day} is outside plan {activations_plan.code} validity "
                f"{activations_plan.valid_from} to {activations_plan.valid_to}",
                code="season_validity",
            )
        activations_live = [
            activations_row
            for activations_row in list_activations(store, status="active")
            if activations_row.plan_code == activations_plan.code
            or activations_row.plan_kind == activations_plan.kind
        ]
        if activations_live:
            raise ConflictError(
                f"activation {activations_live[0].reference} already runs "
                f"the {activations_plan.kind} season",
                code="season_already_active",
            )
        activations_reading: weather.WeatherReading | None = None
        if reading_reference:
            activations_reading = weather.active_reading(
                store, reading_reference, "activating a season"
            )
            failures = threshold_failures(activations_plan, activations_reading)
            if failures:
                raise ValidationError(
                    f"reading {activations_reading.reference} does not trigger "
                    f"{activations_plan.code}: " + "; ".join(failures),
                    code="season_threshold",
                )
            reading_start = weather.moment(
                activations_reading.valid_on, activations_reading.start_min
            )
            activation_at = weather.moment(day.isoformat(), start)
            if not activation_at - 1440 <= reading_start <= activation_at + 48 * 60:
                raise ValidationError(
                    "the triggering reading is neither current nor forecast within 48 hours",
                    code="season_threshold",
                )
        else:
            if not why:
                raise ValidationError(
                    "manual activation states its reason", code="season_manual"
                )
            second_person(who, authorised_by, "manual activation needs an authoriser")
        reference = records.new_reference(store, "seasonal_activations", "SA")
        store.execute(
            "INSERT INTO seasonal_activations(reference, plan_code, reading_id, status, "
            "activated_on, activated_min, activated_by, authorised_by, reason, "
            "created_at) VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)",
            (
                reference,
                activations_plan.code,
                activations_reading.id if activations_reading else None,
                day.isoformat(),
                start,
                who,
                authorised_by if activations_reading is None else None,
                why,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "weather.season_activate",
            "seasonal_plan",
            activations_plan.code,
            reference,
        )
    return get_activation(store, reference)


def end_activation(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    ended_on: str,
    ended_min: int,
    note: str = "",
) -> SeasonalActivation:
    """End a live activation when the season's weather passes."""
    finish_day = values.parse_date(ended_on, field="ended_on").isoformat()
    finish_min = values.int_range(ended_min, "ended_min", 0, 1439)
    end_remark = values.note_text(note)
    with store.mutation(actor) as who:
        activation = get_activation(store, reference)
        if activation.status != "active":
            raise StateError(
                f"activation {activation.reference} has already ended",
                code="season_state",
            )
        if weather.moment(finish_day, finish_min) <= activation.starts_at:
            raise ValidationError(
                "an activation ends after it starts", code="season_window"
            )
        store.execute(
            "UPDATE seasonal_activations SET status = 'ended', ended_on = ?, "
            "ended_min = ?, ended_by = ?, reason = ? WHERE id = ?",
            (
                finish_day,
                finish_min,
                who,
                end_remark or activation.reason,
                activation.id,
            ),
        )
        store.audit(
            who, "weather.season_end", "seasonal_plan", activation.plan_code, reference
        )
    return get_activation(store, reference)


list_activations = records.list_factory(
    _ACTIVATION_SELECT,
    _activation_from_row,
    "a.activated_on, a.activated_min, a.reference",
    (
        store_filter(
            "plan_code",
            "a.plan_code",
            lambda store, code: get_plan(store, code).code if code else None,
        ),
        records.choice_filter(
            "status", "a.status", ACTIVATION_STATUSES, field="status"
        ),
    ),
)


def covering_activations(store: Store, on_date: str) -> list[SeasonalActivation]:
    """Activations covering a covering_day, live or since ended, for dated answers."""
    covering_day = values.judged_day(on_date)
    return [
        activations_row
        for activations_row in list_activations(store)
        if activations_row.covers_day(covering_day)
    ]


def seasonal_impact(store: Store, on_date: str) -> values.Report:
    """One season_day's published services priced against the running seasons.

    Extra minutes accumulate per leg; a speed cap is judged leg by
    leg, with the allowance absorbing what it can. A service whose
    worst leg still does not fit is named a conflict, not averaged
    away across the season_day.
    """
    season_day = values.judged_day(on_date)
    covering = covering_activations(store, season_day)
    caps = [
        activations_row.speed_cap_kmh
        for activations_row in covering
        if activations_row.speed_cap_kmh is not None
    ]
    cap = min(caps) if caps else None
    extra_per_leg = sum(
        activations_row.extra_minutes_per_leg for activations_row in covering
    )
    sections = network.sections_by_pair(store)
    leg_entries: list[values.Report] = []
    for activations_service in timetable.list_services(
        store, service_date=season_day, status="published"
    ):
        legs = scheduling.traversals(store, activations_service, sections)
        if not legs:
            continue
        worst_slack: float | None = None
        for leg in legs:
            activations_section = sections[(leg.from_code, leg.to_code)]
            speed = (
                min(activations_section.max_speed_kmh, cap)
                if cap
                else activations_section.max_speed_kmh
            )
            needed = activations_section.length_m / 1000.0 / speed * 60.0
            slack = (leg.end_min - leg.start_min) + extra_per_leg - needed
            worst_slack = slack if worst_slack is None else min(worst_slack, slack)
        leg_entries.append(
            {
                **activations_service.identity_fields(),
                "legs": len(legs),
                "extra_minutes": len(legs) * extra_per_leg,
                "worst_slack_minutes": round(worst_slack or 0.0, 1),
                "verdict": "conflict" if (worst_slack or 0.0) < 0 else "ok",
            }
        )
    return {
        "on_date": season_day,
        "activations": [activations_row.to_dict() for activations_row in covering],
        "speed_cap_kmh": cap,
        "extra_minutes_per_leg": extra_per_leg,
        "services": leg_entries,
        "extra_minutes_total": sum(
            records.as_int(activations_entry["extra_minutes"])
            for activations_entry in leg_entries
        ),
        "conflicts": sum(
            1
            for activations_entry in leg_entries
            if activations_entry["verdict"] == "conflict"
        ),
        "partial": any(
            activations_entry["verdict"] == "conflict"
            for activations_entry in leg_entries
        ),
    }

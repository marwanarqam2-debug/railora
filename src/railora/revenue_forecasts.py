"""Revenue forecasts and evasion surveys.

Forecasts state what a period should earn on a named basis with
claimed confidence, judged against retained actuals from the
allocation register. Evasion surveys record tickets checked and
found invalid at the average fare evaded; accepted surveys are
the leakage figure management quotes.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values
from railora import revenue_allocation as allocation
from railora.errors import ConflictError
from railora.revenue_allocation_base import (
    _FORECAST_TRANSITIONS,
    _SURVEY_TRANSITIONS,
    FORECAST_BASES,
    FORECAST_STATUSES,
    SURVEY_STATUSES,
)
from railora.store import Store


@dataclass(frozen=True)
class RevenueForecast(records.ReferencedRecord):
    id: int
    reference: str
    period_from: str
    period_to: str
    basis: str
    expected_tickets: int
    expected_cents: int
    confidence_bp: int
    status: str
    note: str
    created_by: str

    presentation_money = (("expected", "expected_cents"),)


_forecast_from_row = records.row_factory(RevenueForecast)

get_forecast = records.reference_getter(
    "SELECT * FROM revenue_forecasts WHERE reference = ?",
    _forecast_from_row,
    "revenue forecast",
)

list_forecasts = records.list_factory(
    "SELECT * FROM revenue_forecasts ",
    _forecast_from_row,
    "period_from, reference",
    (
        *records.choice_filters(
            ("status", "status", FORECAST_STATUSES),
            ("basis", "basis", FORECAST_BASES),
        ),
    ),
)


@dataclass(frozen=True)
class ForecastDraft:
    """A revenue forecast as its author states it."""

    period_from: str
    period_to: str
    basis: str
    expected_tickets: int
    expected_cents: int
    confidence_bp: int = 5000
    note: str = ""


def create_forecast(store: Store, actor: str | None, draft: ForecastDraft) -> RevenueForecast:
    """Draft one period forecast on a stated basis."""
    first, last = values.year_range_text(draft.period_from, draft.period_to)
    basis = values.require_choice(draft.basis, FORECAST_BASES, field="basis")
    expected_tickets = values.int_range(draft.expected_tickets, "expected_tickets", 0, 10000000)
    expected = values.int_range(draft.expected_cents, "expected_cents", 0, 10**11)
    confidence = values.int_range(draft.confidence_bp, "confidence_bp", 0, 10000)
    note = values.note_text(draft.note)
    with store.mutation(actor) as who:
        reference = records.new_reference(store, "revenue_forecasts", "FCT")
        records.insert_register(
            store,
            who,
            "revenue_forecasts",
            {
                "reference": reference,
                "period_from": first,
                "period_to": last,
                "basis": basis,
                "expected_tickets": expected_tickets,
                "expected_cents": expected,
                "confidence_bp": confidence,
                "status": "draft",
                "note": note,
            },
            (
                "revenue.forecast_create",
                "revenue_forecast",
                reference,
                f"{basis} {first}..{last} {values.format_money(expected)}",
            ),
        )
    return get_forecast(store, reference)


def set_forecast_status(
    store: Store, actor: str | None, reference: str, target: str
) -> RevenueForecast:
    """Publish a forecast or supersede it; published is the quoted one."""
    spec = records.TransitionSpec(
        statuses=FORECAST_STATUSES,
        transitions=_FORECAST_TRANSITIONS,
        table="revenue_forecasts",
        label="revenue forecast",
        action_prefix="revenue.forecast",
        entity="revenue_forecast",
    )
    return spec.move(
        store,
        actor,
        target,
        lambda: get_forecast(store, reference),
        lambda forecast, _wanted: f"{forecast.basis} {forecast.period_from}..{forecast.period_to}",
    )


def forecast_view(store: Store, reference: str) -> values.Report:
    """One forecast judged against retained actuals for its period."""
    forecast = get_forecast(store, reference)
    actual_cents = allocation.retained_revenue_cents(
        store, forecast.period_from, forecast.period_to
    )
    actual_tickets = allocation.ticket_count(store, forecast.period_from, forecast.period_to)
    variance = records.variance_fields(forecast.expected_cents, actual_cents)
    accuracy_bp = None
    if forecast.expected_cents:
        error_bp = abs(actual_cents - forecast.expected_cents) * 10000 // (forecast.expected_cents)
        accuracy_bp = max(10000 - error_bp, 0)
    return {
        **forecast.to_dict(),
        "actual_tickets": actual_tickets,
        **records.money_presentation(actual=actual_cents),
        **variance,
        "accuracy_bp": accuracy_bp,
        "confidence_met": (accuracy_bp is not None and accuracy_bp >= forecast.confidence_bp),
        "partial": forecast.status != "published",
    }


@dataclass(frozen=True)
class EvasionSurvey(records.ReferencedRecord):
    id: int
    reference: str
    surveyed_on: str
    station_code: str | None
    checked_count: int
    invalid_count: int
    average_fare_cents: int
    status: str
    note: str
    created_by: str

    presentation_drop_extra = ("average_fare_cents",)
    presentation_money = (("average_fare", "average_fare_cents"),)

    @property
    def invalid_rate_bp(self) -> int:
        return self.invalid_count * 10000 // self.checked_count

    @property
    def estimated_loss_cents(self) -> int:
        """Loss inside the sample itself: invalid tickets at the fare."""
        return self.invalid_count * self.average_fare_cents

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "invalid_rate_bp": self.invalid_rate_bp,
            **records.money_presentation(estimated_loss=self.estimated_loss_cents),
        }


_survey_from_row = records.row_factory(EvasionSurvey)

get_survey = records.reference_getter(
    "SELECT * FROM evasion_surveys WHERE reference = ?", _survey_from_row, "evasion survey"
)

list_surveys = records.list_factory(
    "SELECT * FROM evasion_surveys ",
    _survey_from_row,
    "surveyed_on, reference",
    (
        records.choice_filter("status", "status", SURVEY_STATUSES, field="status"),
        records.station_filter("station_code"),
    ),
)


@dataclass(frozen=True)
class SurveyDraft:
    """An evasion survey as the inspection team states it."""

    surveyed_on: str
    checked_count: int
    invalid_count: int
    average_fare_cents: int
    station_code: str | None = None
    note: str = ""


def record_survey(store: Store, actor: str | None, draft: SurveyDraft) -> EvasionSurvey:
    """Record one evasion survey; acceptance makes it quotable."""
    surveyed = values.parse_date(draft.surveyed_on, field="surveyed_on")
    checked = values.int_range(draft.checked_count, "checked_count", 1, 1000000)
    invalid = values.int_range(draft.invalid_count, "invalid_count", 0, 1000000)
    if invalid > checked:
        raise ConflictError(
            f"{invalid} invalid of {checked} checked is impossible",
            code="survey_invalid_above_checked",
        )
    average = values.int_range(draft.average_fare_cents, "average_fare_cents", 0, 1000000)
    note = values.note_text(draft.note)
    with store.mutation(actor) as who:
        station = (
            network.get_station(store, draft.station_code).code if draft.station_code else None
        )
        reference = records.new_reference(store, "evasion_surveys", "EVS")
        records.insert_register(
            store,
            who,
            "evasion_surveys",
            {
                "reference": reference,
                "surveyed_on": surveyed.isoformat(),
                "station_code": station,
                "checked_count": checked,
                "invalid_count": invalid,
                "average_fare_cents": average,
                "status": "recorded",
                "note": note,
            },
            (
                "revenue.survey_record",
                "evasion_survey",
                reference,
                f"{invalid}/{checked} invalid on {surveyed}",
            ),
        )
    return get_survey(store, reference)


def set_survey_status(
    store: Store, actor: str | None, reference: str, target: str
) -> EvasionSurvey:
    """Accept a survey as the quoted figure, or void it."""
    spec = records.TransitionSpec(
        statuses=SURVEY_STATUSES,
        transitions=_SURVEY_TRANSITIONS,
        table="evasion_surveys",
        label="evasion survey",
        action_prefix="revenue.survey",
        entity="evasion_survey",
    )
    return spec.move(
        store,
        actor,
        target,
        lambda: get_survey(store, reference),
        lambda survey, _wanted: (
            f"{survey.invalid_count}/{survey.checked_count} invalid on {survey.surveyed_on}"
        ),
    )

"""Forecast and survey vocabularies shared by allocation modules."""

from __future__ import annotations

from railora.errors import Transitions

FORECAST_BASES = ("trend", "seasonal", "timetable", "manual")
FORECAST_STATUSES = ("draft", "published", "superseded")
SURVEY_STATUSES = ("recorded", "accepted", "void")

_FORECAST_TRANSITIONS: Transitions = {
    "draft": ("published", "superseded"),
    "published": ("superseded",),
    "superseded": (),
}
_SURVEY_TRANSITIONS: Transitions = {
    "recorded": ("accepted", "void"),
    "accepted": ("void",),
    "void": (),
}

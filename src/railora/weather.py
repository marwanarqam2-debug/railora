"""Weather readings: forecasts and observations pinned to a place.

A reading is one phenomenon -- wind, rain, snow, ice, heat, fog,
leaf-fall or flood -- forecast or observed at exactly one station or
on exactly one section for a dated window, carrying the measurement
that defines it: gust for wind, visibility for fog, adhesion risk
for leaf-fall, temperature for heat and ice, precipitation for rain
and flood. A reading whose numbers contradict its phenomenon (heat
at 12 degrees, fog with 5 km visibility) is refused at the boundary,
so everything downstream -- restrictions in
:mod:`railora.weather_restrictions`, treatment runs, seasonal
activation -- can trust the register.

Each reading is assessed against stated thresholds: the assessment
names the speed limit the weather warrants, or a closure where
running at any speed is unsafe, or nothing where the weather is
merely noted. Imposing a restriction looser than the assessment is
refused there; this module owns the thresholds themselves.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from railora import network, records, values
from railora.errors import ConflictError, StateError, ValidationError, require_second_person
from railora.store import Store, utc_now_iso

READING_KINDS = ("forecast", "observed")
PHENOMENA = ("wind", "rain", "snow", "ice", "heat", "fog", "leaf_fall", "flood")
WEATHER_SEVERITIES = ("minor", "major", "critical")
READING_STATUSES = ("active", "superseded", "withdrawn")
_SEVERITY_RANK = {"minor": 0, "major": 1, "critical": 2}
# phenomenon -> (field, lowest, highest) for every measured quantity.
_MEASURES: dict[str, tuple[int, int]] = {
    "temp_tenths_c": (-600, 600),
    "wind_kmh": (0, 300),
    "gust_kmh": (0, 350),
    "precip_tenths_mm": (0, 20000),
    "snow_cm": (0, 500),
    "visibility_m": (0, 100000),
    "adhesion_risk": (0, 100),
}


def severity_rank(severity: str) -> int:
    """Minor/major/critical as an orderable rank, for threshold checks."""
    return _SEVERITY_RANK[severity]


moment = values.moment


def windows_overlap(first: tuple[int, int], second: tuple[int, int]) -> bool:
    """Whether two same-day minute windows share any minute."""
    return first[0] < second[1] and second[0] < first[1]


@dataclass(frozen=True)
class Assessment:
    """What a reading warrants: a limit, a closure, or merely a note."""

    limit_kmh: int | None
    closure: bool
    rationale: str


def _banded(value: int, bands: tuple[tuple[int, int], ...]) -> int | None:
    """First limit whose threshold ``value`` reaches, bands worst-first."""
    for threshold, limit in bands:
        if value >= threshold:
            return limit
    return None


def assess(phenomenon: str, severity: str, measures: Mapping[str, int | None]) -> Assessment:
    """The speed the weather warrants, from its defining measurement.

    Bands are stated per phenomenon; severity then floors the answer,
    so a critical reading never warrants more than 60 km/h and a
    major one never more than 90, however mild its single measured
    number looks. Flood, extreme gust and deep snow can warrant a
    closure outright.
    """
    temp_tenths_c = measures.get("temp_tenths_c")
    gust_kmh = measures.get("gust_kmh")
    precip_tenths_mm = measures.get("precip_tenths_mm")
    snow_cm = measures.get("snow_cm")
    visibility_m = measures.get("visibility_m")
    adhesion_risk = measures.get("adhesion_risk")
    limit: int | None = None
    closure = False
    if phenomenon == "wind" and gust_kmh is not None:
        closure = gust_kmh >= 140 and severity == "critical"
        limit = _banded(gust_kmh, ((110, 40), (90, 60), (75, 80), (60, 100)))
    elif phenomenon == "fog" and visibility_m is not None:
        limit = _banded(-visibility_m, ((-50, 30), (-200, 50), (-500, 65), (-1000, 80)))
    elif phenomenon == "snow" and snow_cm is not None:
        closure = snow_cm >= 40 and severity == "critical"
        limit = _banded(snow_cm, ((30, 40), (15, 50), (5, 65), (1, 80)))
    elif phenomenon == "ice" and temp_tenths_c is not None:
        limit = _banded(-temp_tenths_c, ((50, 50), (0, 65), (-20, 80)))
    elif phenomenon == "heat" and temp_tenths_c is not None:
        limit = _banded(temp_tenths_c, ((450, 40), (400, 55), (350, 70), (320, 85)))
    elif phenomenon == "leaf_fall" and adhesion_risk is not None:
        limit = _banded(adhesion_risk, ((85, 45), (70, 55), (55, 65), (40, 80), (25, 95)))
    elif phenomenon == "rain" and precip_tenths_mm is not None:
        limit = _banded(precip_tenths_mm, ((1000, 40), (500, 55), (250, 70), (100, 85)))
    elif phenomenon == "flood":
        closure = severity == "critical" or (precip_tenths_mm or 0) >= 1500
        limit = {"minor": 50, "major": 30, "critical": 30}[severity]
    floor = {"minor": None, "major": 90, "critical": 60}[severity]
    if floor is not None:
        limit = floor if limit is None else min(limit, floor)
    if closure:
        return Assessment(
            None, closure=True, rationale=f"{phenomenon} at {severity} severity warrants closure"
        )
    if limit is None:
        return Assessment(
            None, closure=False, rationale=f"{phenomenon} noted; no restriction warranted"
        )
    return Assessment(limit, closure=False, rationale=f"{phenomenon} warrants at most {limit} km/h")


@dataclass(frozen=True)
class WeatherReading(records.Record):
    id: int
    reference: str
    kind: str
    phenomenon: str
    severity: str
    station_code: str | None
    section_id: int | None
    section: str | None
    valid_on: str
    start_min: int
    end_min: int
    temp_tenths_c: int | None
    wind_kmh: int | None
    gust_kmh: int | None
    precip_tenths_mm: int | None
    snow_cm: int | None
    visibility_m: int | None
    adhesion_risk: int | None
    source: str
    status: str
    supersedes_id: int | None
    recorded_by: str
    withdrawn_by: str | None
    withdraw_note: str

    presentation_drop = ("id", "section_id", "start_min", "end_min", "supersedes_id")

    @property
    def place(self) -> str:
        return self.section or self.station_code or ""

    @property
    def assessment(self) -> Assessment:
        return assess(
            self.phenomenon,
            self.severity,
            {
                "temp_tenths_c": self.temp_tenths_c,
                "gust_kmh": self.gust_kmh,
                "precip_tenths_mm": self.precip_tenths_mm,
                "snow_cm": self.snow_cm,
                "visibility_m": self.visibility_m,
                "adhesion_risk": self.adhesion_risk,
            },
        )

    def summary(self) -> values.Report:
        """The reading in one register line, assessment included."""
        judged = self.assessment
        return {
            "reference": self.reference,
            "kind": self.kind,
            "phenomenon": self.phenomenon,
            "severity": self.severity,
            "place": self.place,
            "valid_on": self.valid_on,
            "window": values.clock_window(self.start_min, self.end_min),
            "recommended_limit_kmh": judged.limit_kmh,
            "closure_recommended": judged.closure,
            "rationale": judged.rationale,
        }

    @property
    def adhesion_band(self) -> str | None:
        """Leaf-fall/ice adhesion risk as a word, where one was measured."""
        if self.adhesion_risk is None:
            return None
        for threshold, band in ((85, "severe"), (70, "high"), (55, "elevated"), (40, "moderate")):
            if self.adhesion_risk >= threshold:
                return band
        return "low"

    def covers(self, day: str, minute: int) -> bool:
        """Whether the reading's window contains a dated minute."""
        start = moment(self.valid_on, self.start_min)
        return start <= moment(day, minute) < moment(self.valid_on, self.end_min)

    def presentation_extra(self) -> values.Report:
        judged = self.assessment
        return {
            "place": self.place,
            "window": values.clock_window(self.start_min, self.end_min),
            "temp_c": (self.temp_tenths_c / 10 if self.temp_tenths_c is not None else None),
            "precip_mm": (
                self.precip_tenths_mm / 10 if self.precip_tenths_mm is not None else None
            ),
            "adhesion_band": self.adhesion_band,
            "recommended_limit_kmh": judged.limit_kmh,
            "closure_recommended": judged.closure,
            "rationale": judged.rationale,
        }


def touched_places(store: Store, readings: list[WeatherReading]) -> tuple[set[int], set[str]]:
    """Section ids and station codes readings touch, station sections included."""
    sections = network.list_sections(store)
    section_ids: set[int] = set()
    station_codes: set[str] = set()
    for reading in readings:
        if reading.section_id is not None:
            section_ids.add(reading.section_id)
        if reading.station_code is not None:
            station_codes.add(reading.station_code)
            section_ids.update(
                section.id
                for section in sections
                if reading.station_code in (section.from_code, section.to_code)
            )
    return section_ids, station_codes


_READING_SELECT = (
    "SELECT w.*, CASE WHEN s.id IS NULL THEN NULL "
    "ELSE s.from_code || '-' || s.to_code END AS section "
    "FROM weather_readings w LEFT JOIN sections s ON s.id = w.section_id "
)
_reading_from_row = records.row_factory(WeatherReading)
get_reading = records.reference_getter(
    _READING_SELECT + "WHERE w.reference = ?", _reading_from_row, "weather reading"
)


def _checked_measures(phenomenon: str, given: dict[str, int | None]) -> dict[str, int | None]:
    """Range-check every measure, then judge it against its phenomenon."""
    checked = {
        field: (values.int_range(value, field, *_MEASURES[field]) if value is not None else None)
        for field, value in given.items()
    }
    temp = checked["temp_tenths_c"]
    precip = checked["precip_tenths_mm"]
    required: dict[str, tuple[str, bool, str]] = {
        "wind": ("gust_kmh", checked["gust_kmh"] is not None, "wind needs a gust speed"),
        "rain": ("precip_tenths_mm", bool(precip), "rain needs precipitation above zero"),
        "snow": ("snow_cm", bool(checked["snow_cm"]), "snow needs a depth above zero"),
        "ice": ("temp_tenths_c", temp is not None and temp <= 20, "ice needs temperature <= 2.0C"),
        "heat": ("temp_tenths_c", temp is not None and temp >= 300, "heat needs >= 30.0C"),
        "fog": (
            "visibility_m",
            checked["visibility_m"] is not None and checked["visibility_m"] <= 1000,
            "fog needs visibility of 1000m or less",
        ),
        "leaf_fall": (
            "adhesion_risk",
            checked["adhesion_risk"] is not None,
            "leaf-fall needs an adhesion risk score",
        ),
        "flood": ("precip_tenths_mm", bool(precip), "flood needs precipitation above zero"),
    }
    _field, satisfied, message = required[phenomenon]
    if not satisfied:
        raise ValidationError(message, code="weather_measure")
    if phenomenon == "snow" and temp is not None and temp > 50:
        raise ValidationError(
            "snow at over 5.0C is rain; record it as rain", code="weather_measure"
        )
    gust, wind = checked["gust_kmh"], checked["wind_kmh"]
    if gust is not None and wind is not None and gust < wind:
        raise ValidationError("gust cannot be below the sustained wind", code="weather_measure")
    return checked


def record_reading(
    store: Store,
    actor: str | None,
    *,
    kind: str,
    phenomenon: str,
    severity: str,
    valid_on: str,
    start_min: int,
    end_min: int,
    station_code: values.MaybeStr = None,
    section_from: values.MaybeStr = None,
    section_to: values.MaybeStr = None,
    source: str = "",
    supersedes: values.MaybeStr = None,
    temp_tenths_c: int | None = None,
    wind_kmh: int | None = None,
    gust_kmh: int | None = None,
    precip_tenths_mm: int | None = None,
    snow_cm: int | None = None,
    visibility_m: int | None = None,
    adhesion_risk: int | None = None,
) -> WeatherReading:
    """Record one forecast or observation, judged coherent at the boundary.

    One active reading per kind, phenomenon and place may cover a
    minute: a revised forecast supersedes the one it replaces by
    reference, and the replaced forecast stays on record as history.
    """
    reading_kind = values.require_choice(kind, READING_KINDS, field="reading kind")
    weather = values.require_choice(phenomenon, PHENOMENA, field="phenomenon")
    level = values.require_choice(severity, WEATHER_SEVERITIES, field="severity")
    day = values.parse_date(valid_on, field="valid_on")
    window_start = values.int_range(start_min, "start_min", 0, 1439)
    window_end = values.int_range(end_min, "end_min", 1, 2879)
    if window_end <= window_start or window_end - window_start > 1440:
        raise ValidationError(
            "a reading window runs forward at most 24 hours", code="weather_window"
        )
    measures = _checked_measures(
        weather,
        {
            "temp_tenths_c": temp_tenths_c,
            "wind_kmh": wind_kmh,
            "gust_kmh": gust_kmh,
            "precip_tenths_mm": precip_tenths_mm,
            "snow_cm": snow_cm,
            "visibility_m": visibility_m,
            "adhesion_risk": adhesion_risk,
        },
    )
    origin = values.optional_text(source, field="source", max_length=120)
    with store.mutation(actor) as who:
        section, station = network.resolve_location(
            store, station_code, section_from, section_to, noun="weather reading"
        )
        replaced: WeatherReading | None = None
        if supersedes:
            if reading_kind != "forecast":
                raise ValidationError(
                    "only a forecast supersedes a forecast", code="weather_supersede"
                )
            replaced = get_reading(store, supersedes)
            same_place = (replaced.section_id, replaced.station_code) == (
                section.id if section else None,
                station,
            )
            if replaced.kind != "forecast" or replaced.status != "active":
                raise StateError(
                    f"reading {replaced.reference} is not an active forecast to supersede",
                    code="weather_supersede",
                )
            if replaced.phenomenon != weather or not same_place:
                raise ConflictError(
                    "a superseding forecast keeps the phenomenon and place it replaces",
                    code="weather_supersede",
                )
        clash = store.fetchone(
            "SELECT reference FROM weather_readings WHERE kind = ? AND phenomenon = ? "
            "AND status = 'active' AND valid_on = ? AND section_id IS ? "
            "AND station_code IS ? AND start_min < ? AND ? < end_min AND id <> ?",
            (
                reading_kind,
                weather,
                day.isoformat(),
                section.id if section else None,
                station,
                window_end,
                window_start,
                replaced.id if replaced else -1,
            ),
        )
        if clash is not None:
            raise ConflictError(
                f"active {reading_kind} {clash['reference']} already covers {weather} "
                "there then; supersede or withdraw it first",
                code="weather_duplicate",
            )
        reference = records.new_reference(store, "weather_readings", "WX")
        store.execute(
            "INSERT INTO weather_readings(reference, kind, phenomenon, severity, "
            "station_code, section_id, valid_on, start_min, end_min, temp_tenths_c, "
            "wind_kmh, gust_kmh, precip_tenths_mm, snow_cm, visibility_m, "
            "adhesion_risk, source, status, supersedes_id, recorded_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                reference,
                reading_kind,
                weather,
                level,
                station,
                section.id if section else None,
                day.isoformat(),
                window_start,
                window_end,
                measures["temp_tenths_c"],
                measures["wind_kmh"],
                measures["gust_kmh"],
                measures["precip_tenths_mm"],
                measures["snow_cm"],
                measures["visibility_m"],
                measures["adhesion_risk"],
                origin,
                replaced.id if replaced else None,
                who,
                utc_now_iso(),
            ),
        )
        if replaced is not None:
            store.execute(
                "UPDATE weather_readings SET status = 'superseded' WHERE id = ?", (replaced.id,)
            )
        store.audit(who, f"weather.{reading_kind}", "weather_reading", reference, weather)
    return get_reading(store, reference)


def withdraw_reading(
    store: Store, actor: str | None, reference: str, *, note: str
) -> WeatherReading:
    """Withdraw a reading as wrong; a second person, and never under a live restriction."""
    remark = values.require_text(note, field="note", max_length=500)
    with store.mutation(actor) as who:
        withdrawn_reading = get_reading(store, reference)
        if withdrawn_reading.status != "active":
            raise StateError(
                f"reading {withdrawn_reading.reference} is {withdrawn_reading.status}, not active",
                code="weather_state",
            )
        require_second_person(
            who, withdrawn_reading.recorded_by, "withdrawal needs a second person"
        )
        live = store.scalar_int(
            "SELECT COUNT(*) AS n FROM weather_restrictions "
            "WHERE reading_id = ? AND status = 'active'",
            (withdrawn_reading.id,),
            "n",
        )
        if live:
            raise ConflictError(
                f"reading {withdrawn_reading.reference} carries {live} active restriction(s); "
                "lift them first",
                code="weather_live_restriction",
            )
        store.execute(
            "UPDATE weather_readings SET status = 'withdrawn', withdrawn_by = ?, "
            "withdraw_note = ? WHERE id = ?",
            (who, remark, withdrawn_reading.id),
        )
        store.audit(who, "weather.withdraw", "weather_reading", withdrawn_reading.reference, remark)
    return get_reading(store, reference)


def list_readings(
    store: Store,
    *,
    kind: values.MaybeStr = None,
    phenomenon: values.MaybeStr = None,
    severity: values.MaybeStr = None,
    status: values.MaybeStr = None,
    on_date: values.MaybeStr = None,
    station_code: values.MaybeStr = None,
    section_from: values.MaybeStr = None,
    section_to: values.MaybeStr = None,
) -> list[WeatherReading]:
    """The reading register, severest first within a day, optionally filtered."""
    reading_section_id = network.section_filter_id(store, section_from, section_to)
    reading_filters = (
        values.choice_or_none(kind, READING_KINDS, field="reading kind"),
        values.choice_or_none(phenomenon, PHENOMENA, field="phenomenon"),
        values.choice_or_none(severity, WEATHER_SEVERITIES, field="severity"),
        values.choice_or_none(status, READING_STATUSES, field="status"),
        values.date_or_none(on_date, field="on"),
        network.station_code_or_none(store, station_code),
        reading_section_id,
    )
    return records.filtered_list(
        store,
        _READING_SELECT,
        (
            "w.kind",
            "w.phenomenon",
            "w.severity",
            "w.status",
            "w.valid_on",
            "w.station_code",
            "w.section_id",
        ),
        reading_filters,
        "w.valid_on, w.start_min, w.reference",
        _reading_from_row,
    )


def active_reading(store: Store, reference: str, action: str) -> WeatherReading:
    """A reading still in force; superseded and withdrawn ones are history."""
    live_reading = get_reading(store, reference)
    if live_reading.status != "active":
        raise StateError(
            f"reading {live_reading.reference} is {live_reading.status}, cannot be {action}",
            code="weather_state",
        )
    return live_reading


def section_for_reading(
    store: Store, reading: WeatherReading, section_from: str | None, section_to: str | None
) -> network.Section:
    """The section a reading acts on: its own, or a named neighbour of its station."""
    if reading.section_id is not None:
        section = network.get_section(store, reading.section_id)
        if section_from or section_to:
            named = network.require_section(store, section_from or "", section_to or "")
            if named.id != section.id:
                raise ConflictError(
                    f"reading {reading.reference} is on {section.from_code}-{section.to_code}, "
                    f"not {named.from_code}-{named.to_code}",
                    code="weather_section",
                )
        return section
    if not section_from or not section_to:
        raise ValidationError(
            f"reading {reading.reference} is at station {reading.station_code}; "
            "name the section it acts on",
            code="weather_section",
        )
    section = network.require_section(store, section_from, section_to)
    if reading.station_code not in (section.from_code, section.to_code):
        raise ConflictError(
            f"section {section.from_code}-{section.to_code} does not touch "
            f"station {reading.station_code}",
            code="weather_section",
        )
    return section


def reading_detail(store: Store, reference: str) -> values.Report:
    """One reading with the restrictions and treatment runs it triggered."""
    detailed_reading = get_reading(store, reference)
    restrictions = records.dict_rows(
        store,
        "SELECT r.reference AS reference, r.kind AS kind, r.limit_kmh AS limit_kmh, "
        "r.status AS status, s.from_code || '-' || s.to_code AS section "
        "FROM weather_restrictions r JOIN sections s ON s.id = r.section_id "
        "WHERE r.reading_id = ? ORDER BY r.imposed_on, r.imposed_min, r.reference",
        (detailed_reading.id,),
    )
    treatments = records.dict_rows(
        store,
        "SELECT reference, kind, status, run_on FROM treatment_runs "
        "WHERE reading_id = ? ORDER BY run_on, start_min, reference",
        (detailed_reading.id,),
    )
    return {
        "detailed_reading": detailed_reading.to_dict(),
        "restrictions": restrictions,
        "treatments": treatments,
    }

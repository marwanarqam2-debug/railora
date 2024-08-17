"""Weather speed restrictions and closures imposed on a section.

A restriction slows one section for a dated window because a reading
warrants it: never looser than the reading's assessment, never where
the assessment warrants nothing, and never as a mere restriction
where the assessment warrants closure. A closure -- flood washout,
extreme gust, deep snow -- stops the section outright and can carry
the operational paperwork with it: the weather disruption declared
for passengers and the possession proposed for the engineers who
will inspect the line before it reopens. Lifting is a second
person's act, and lifting a closure can resolve its disruption in
the same breath.

Effective speed and timetable impact live in
:mod:`railora.weather_impact`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import disruptions, network, possessions, records, values, weather
from railora.errors import ConflictError, StateError, ValidationError, second_person
from railora.store import Store, utc_now_iso

RESTRICTION_KINDS = ("restriction", "closure")
WEATHER_RESTRICTION_STATUSES = ("active", "lifted")
_DISRUPTION_SEVERITY = {"minor": "minor", "major": "major", "critical": "severe"}


@dataclass(frozen=True)
class WeatherRestriction(records.ReferencedRecord):
    id: int
    reference: str
    reading_id: int
    reading_reference: str
    phenomenon: str
    section_id: int
    section: str
    kind: str
    limit_kmh: int | None
    reason: str
    imposed_on: str
    imposed_min: int
    expires_on: str
    expires_min: int
    status: str
    imposed_by: str
    lifted_by: str | None
    lifted_on: str | None
    lifted_min: int | None
    lift_note: str
    disruption_id: int | None
    disruption_reference: str | None
    possession_id: int | None

    presentation_drop_extra = (
        "reading_id",
        "section_id",
        "imposed_min",
        "expires_min",
        "lifted_min",
        "disruption_id",
    )

    @property
    def starts_at(self) -> int:
        return weather.moment(self.imposed_on, self.imposed_min)

    @property
    def ends_at(self) -> int:
        """When it stops biting: lifted, else expiry, as an absolute minute."""
        if self.lifted_on is not None and self.lifted_min is not None:
            return weather.moment(self.lifted_on, self.lifted_min)
        return weather.moment(self.expires_on, self.expires_min)

    def in_force(self, day: str, minute: int) -> bool:
        return self.status == "active" and self.starts_at <= weather.moment(
            day, minute
        ) < (weather.moment(self.expires_on, self.expires_min))

    def presentation_extra(self) -> values.Report:
        return {
            "imposed_at": values.format_clock(self.imposed_min),
            "expires_at": values.format_clock(self.expires_min),
            "lifted_at": (
                values.format_clock(self.lifted_min)
                if self.lifted_min is not None
                else None
            ),
            "duration_minutes": self.ends_at - self.starts_at,
        }


_RESTRICTION_SELECT = (
    "SELECT r.*, w.reference AS reading_reference, w.phenomenon AS phenomenon, "
    "s.from_code || '-' || s.to_code AS section, d.reference AS disruption_reference "
    "FROM weather_restrictions r JOIN weather_readings w ON w.id = r.reading_id "
    "JOIN sections s ON s.id = r.section_id "
    "LEFT JOIN disruptions d ON d.id = r.disruption_id "
)
_restriction_from_row = records.row_factory(WeatherRestriction)
get_restriction = records.reference_getter(
    _RESTRICTION_SELECT + "WHERE r.reference = ?",
    _restriction_from_row,
    "weather restriction",
)


def _judged_limit(
    reading: weather.WeatherReading,
    section: network.Section,
    limit_kmh: int | None,
    *,
    closure: bool,
) -> int | None:
    """The limit a reading warrants on this section, or the refusal why not."""
    assessed = reading.assessment
    if closure:
        if limit_kmh is not None:
            raise ValidationError(
                "a closure has no speed limit", code="weather_closure"
            )
        if not assessed.closure:
            raise ValidationError(
                f"{reading.phenomenon} reading {reading.reference} does not warrant closure: "
                f"{assessed.rationale}",
                code="weather_closure_unwarranted",
            )
        return None
    if assessed.closure:
        raise ValidationError(
            f"reading {reading.reference} warrants closure, not a restriction; "
            "running trains under it at any speed is refused",
            code="weather_closure_required",
        )
    if limit_kmh is None:
        raise ValidationError("a restriction needs --limit-kmh", code="weather_limit")
    limit = values.int_range(limit_kmh, "limit_kmh", 5, 350)
    if limit >= section.max_speed_kmh:
        raise ValidationError(
            f"{limit} km/h does not slow {section.from_code}-{section.to_code} "
            f"(line speed {section.max_speed_kmh})",
            code="weather_not_slower",
        )
    if assessed.limit_kmh is None:
        raise ValidationError(
            f"reading {reading.reference} warrants no restriction: {assessed.rationale}",
            code="weather_unjustified",
        )
    if limit > assessed.limit_kmh:
        raise ValidationError(
            f"{limit} km/h is looser than the {assessed.limit_kmh} km/h "
            f"{reading.phenomenon} warrants here",
            code="weather_too_loose",
        )
    return limit


def _linked_disruption(
    store: Store,
    who: str,
    reading: weather.WeatherReading,
    section: network.Section,
    imposed_on: str,
    imposed_min: int,
    expires_at: int,
) -> int:
    """The live weather disruption for this section, declared if none is live."""
    restrictions_live = store.fetchone(
        "SELECT id FROM disruptions WHERE cause = 'weather' "
        "AND status IN ('declared', 'active') AND section_id = ? ORDER BY id LIMIT 1",
        (section.id,),
    )
    if restrictions_live is not None:
        return int(restrictions_live["id"])
    expected = expires_at - weather.moment(imposed_on, 0)
    declared = disruptions.declare_disruption(
        store,
        who,
        cause="weather",
        severity=_DISRUPTION_SEVERITY[reading.severity],
        title=f"Weather {reading.phenomenon} on {section.from_code}-{section.to_code}",
        declared_on=imposed_on,
        declared_min=imposed_min,
        section_from=section.from_code,
        section_to=section.to_code,
        expected_end_min=expected if imposed_min < expected <= 2879 else None,
    )
    return declared.id


def impose_restriction(
    store: Store,
    actor: str | None,
    reading_reference: str,
    *,
    imposed_on: str,
    imposed_min: int,
    expires_on: str,
    expires_min: int,
    reason: str,
    limit_kmh: int | None = None,
    closure: bool = False,
    section_from: values.MaybeStr = None,
    section_to: values.MaybeStr = None,
    declare_disruption: bool = False,
    propose_possession: bool = False,
) -> WeatherRestriction:
    """Impose a weather restriction or closure a reading warrants.

    The window must overlap the reading's own window and run at most
    72 hours -- longer weather is a seasonal plan, not a restriction.
    A closure may declare (or link) its weather disruption and
    propose the possession under which the section is inspected.
    """
    imposed_day = values.parse_date(imposed_on, field="imposed_on").isoformat()
    expires_day = values.parse_date(expires_on, field="expires_on").isoformat()
    start = values.int_range(imposed_min, "imposed_min", 0, 1439)
    end = values.int_range(expires_min, "expires_min", 0, 2879)
    why = values.require_text(reason, field="reason", max_length=500)
    starts_at = weather.moment(imposed_day, start)
    expires_at = weather.moment(expires_day, end)
    if expires_at <= starts_at or expires_at - starts_at > 72 * 60:
        raise ValidationError(
            "a weather restriction runs forward at most 72 hours", code="weather_window"
        )
    if propose_possession and not closure:
        raise ValidationError(
            "only a closure proposes an inspection possession",
            code="weather_possession",
        )
    with store.mutation(actor) as who:
        restrictions_reading = weather.active_reading(
            store, reading_reference, "restricted under"
        )
        restrictions_section = weather.section_for_reading(
            store, restrictions_reading, section_from, section_to
        )
        limit = _judged_limit(
            restrictions_reading, restrictions_section, limit_kmh, closure=closure
        )
        reading_start = weather.moment(
            restrictions_reading.valid_on, restrictions_reading.start_min
        )
        reading_end = weather.moment(
            restrictions_reading.valid_on, restrictions_reading.end_min
        )
        if not (starts_at < reading_end and reading_start < expires_at):
            raise ValidationError(
                f"the window does not overlap reading {restrictions_reading.reference} "
                f"({restrictions_reading.valid_on} "
                f"{values.format_clock(restrictions_reading.start_min)}-"
                f"{values.format_clock(restrictions_reading.end_min)})",
                code="weather_window",
            )
        overlapping = [
            restrictions_row
            for restrictions_row in list_restrictions(
                store,
                status="active",
                section_from=restrictions_section.from_code,
                section_to=restrictions_section.to_code,
            )
            if restrictions_row.starts_at < expires_at
            and starts_at < restrictions_row.ends_at
        ]
        for other in overlapping:
            if other.reading_id == restrictions_reading.id:
                raise ConflictError(
                    f"restriction {other.reference} from this reading already covers "
                    "that section then",
                    code="weather_duplicate",
                )
            if closure or other.kind == "closure":
                raise ConflictError(
                    f"section {restrictions_section.from_code}-"
                    f"{restrictions_section.to_code} is already under "
                    f"{other.kind} {other.reference} then",
                    code="weather_already_closed",
                )
        disruption_id = (
            _linked_disruption(
                store,
                who,
                restrictions_reading,
                restrictions_section,
                imposed_day,
                start,
                expires_at,
            )
            if declare_disruption
            else None
        )
        possession_id: int | None = None
        if propose_possession:
            possession_end = expires_at - weather.moment(imposed_day, 0)
            if possession_end > 2879:
                raise ValidationError(
                    "the closure outruns a single possession window; propose it by hand",
                    code="weather_possession",
                )
            proposed = possessions.propose_possession(
                store,
                who,
                restrictions_section.from_code,
                restrictions_section.to_code,
                imposed_day,
                start_min=start,
                end_min=possession_end,
                reason=f"weather closure inspection: {why}",
            )
            possession_id = proposed.id
        reference = records.new_reference(store, "weather_restrictions", "WR")
        store.execute(
            "INSERT INTO weather_restrictions(reference, reading_id, section_id, kind, "
            "limit_kmh, reason, imposed_on, imposed_min, expires_on, expires_min, "
            "status, imposed_by, disruption_id, possession_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (
                reference,
                restrictions_reading.id,
                restrictions_section.id,
                "closure" if closure else "restriction",
                limit,
                why,
                imposed_day,
                start,
                expires_day,
                end,
                who,
                disruption_id,
                possession_id,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "weather.closure" if closure else "weather.restrict",
            "weather_restriction",
            reference,
            f"{restrictions_section.from_code}-{restrictions_section.to_code} {limit or 'closed'}",
        )
    return get_restriction(store, reference)


def lift_restriction(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    on_date: str,
    at_min: int,
    note: str = "",
    resolve_disruption: bool = False,
) -> WeatherRestriction:
    """Lift a restriction early; a second person, never its imposer."""
    lifted_day = values.parse_date(on_date, field="on_date").isoformat()
    lifted_min = values.int_range(at_min, "at_min", 0, 1439)
    lift_remark = values.note_text(note)
    with store.mutation(actor) as who:
        restriction = get_restriction(store, reference)
        if restriction.status != "active":
            raise StateError(
                f"weather restriction {restriction.reference} is already lifted",
                code="weather_state",
            )
        second_person(who, restriction.imposed_by, "lifting needs a second person")
        if weather.moment(lifted_day, lifted_min) < restriction.starts_at:
            raise ValidationError(
                "a restriction cannot be lifted before it was imposed",
                code="weather_window",
            )
        if resolve_disruption:
            if restriction.disruption_reference is None:
                raise ValidationError(
                    "this restriction carries no disruption to resolve",
                    code="weather_disruption",
                )
            linked = disruptions.get_disruption(store, restriction.disruption_reference)
            if linked.live:
                disruptions.transition_disruption(
                    store,
                    who,
                    linked.reference,
                    "resolved",
                    on_date=lifted_day,
                    at_min=lifted_min,
                )
        store.execute(
            "UPDATE weather_restrictions SET status = 'lifted', lifted_by = ?, "
            "lifted_on = ?, lifted_min = ?, lift_note = ? WHERE id = ?",
            (who, lifted_day, lifted_min, lift_remark, restriction.id),
        )
        store.audit(
            who,
            "weather.lift",
            "weather_restriction",
            restriction.reference,
            lift_remark,
        )
    return get_restriction(store, reference)


def list_restrictions(
    store: Store,
    *,
    status: values.MaybeStr = None,
    kind: values.MaybeStr = None,
    phenomenon: values.MaybeStr = None,
    section_from: values.MaybeStr = None,
    section_to: values.MaybeStr = None,
    on_date: values.MaybeStr = None,
    at_min: int | None = None,
) -> list[WeatherRestriction]:
    """Weather restrictions, closures first, optionally only those in force."""
    restriction_section_id = network.section_filter_id(store, section_from, section_to)
    restriction_filters = (
        values.choice_or_none(status, WEATHER_RESTRICTION_STATUSES, field="status"),
        values.choice_or_none(kind, RESTRICTION_KINDS, field="kind"),
        values.choice_or_none(phenomenon, weather.PHENOMENA, field="phenomenon"),
        restriction_section_id,
    )
    restrictions_rows = records.filtered_list(
        store,
        _RESTRICTION_SELECT,
        ("r.status", "r.kind", "w.phenomenon", "r.section_id"),
        restriction_filters,
        "CASE r.kind WHEN 'closure' THEN 0 ELSE 1 END, r.imposed_on, r.imposed_min, r.reference",
        _restriction_from_row,
    )
    if on_date is not None:
        day = values.judged_day(on_date)
        minute = values.int_range(at_min or 0, "at_min", 0, 2879)
        restrictions_rows = [
            restrictions_row
            for restrictions_row in restrictions_rows
            if restrictions_row.in_force(day, minute)
        ]
    return restrictions_rows

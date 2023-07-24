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

The effective speed on a section combines line speed, asset
restrictions in force that day, weather restrictions in force
that minute and any seasonal cap covering the day, so control asks
one question and gets one answer.
Service impact prices a limit against the published timetable: the
extra minutes a leg needs at the restricted speed, and whether the
scheduled leg still contains them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from railora import (
    asset_restrictions,
    disruptions,
    network,
    possessions,
    records,
    scheduling,
    timetable,
    values,
    weather,
    weather_activations,
)
from railora.errors import ConflictError, StateError, ValidationError, require_second_person
from railora.store import Store, utc_now_iso

RESTRICTION_KINDS = ("restriction", "closure")
WEATHER_RESTRICTION_STATUSES = ("active", "lifted")
_DISRUPTION_SEVERITY = {"minor": "minor", "major": "major", "critical": "severe"}


@dataclass(frozen=True)
class WeatherRestriction(records.Record):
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

    presentation_drop = (
        "id",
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
        return self.status == "active" and self.starts_at <= weather.moment(day, minute) < (
            weather.moment(self.expires_on, self.expires_min)
        )

    def presentation_extra(self) -> dict[str, object]:
        return {
            "imposed_at": values.format_clock(self.imposed_min),
            "expires_at": values.format_clock(self.expires_min),
            "lifted_at": (
                values.format_clock(self.lifted_min) if self.lifted_min is not None else None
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
    _RESTRICTION_SELECT + "WHERE r.reference = ?", _restriction_from_row, "weather restriction"
)


def _judged_limit(
    reading: weather.WeatherReading,
    section: network.Section,
    limit_kmh: int | None,
    *,
    closure: bool,
) -> int | None:
    """The limit a reading warrants on this section, or the refusal why not."""
    judged = reading.assessment
    if closure:
        if limit_kmh is not None:
            raise ValidationError("a closure has no speed limit", code="weather_closure")
        if not judged.closure:
            raise ValidationError(
                f"{reading.phenomenon} reading {reading.reference} does not warrant closure: "
                f"{judged.rationale}",
                code="weather_closure_unwarranted",
            )
        return None
    if judged.closure:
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
    if judged.limit_kmh is None:
        raise ValidationError(
            f"reading {reading.reference} warrants no restriction: {judged.rationale}",
            code="weather_unjustified",
        )
    if limit > judged.limit_kmh:
        raise ValidationError(
            f"{limit} km/h is looser than the {judged.limit_kmh} km/h "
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
    live = store.fetchone(
        "SELECT id FROM disruptions WHERE cause = 'weather' "
        "AND status IN ('declared', 'active') AND section_id = ? ORDER BY id LIMIT 1",
        (section.id,),
    )
    if live is not None:
        return int(live["id"])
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
    section_from: str | None = None,
    section_to: str | None = None,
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
            "only a closure proposes an inspection possession", code="weather_possession"
        )
    with store.mutation(actor) as who:
        reading = weather.active_reading(store, reading_reference, "restricted under")
        section = weather.section_for_reading(store, reading, section_from, section_to)
        limit = _judged_limit(reading, section, limit_kmh, closure=closure)
        reading_start = weather.moment(reading.valid_on, reading.start_min)
        reading_end = weather.moment(reading.valid_on, reading.end_min)
        if not (starts_at < reading_end and reading_start < expires_at):
            raise ValidationError(
                f"the window does not overlap reading {reading.reference} "
                f"({reading.valid_on} {values.format_clock(reading.start_min)}-"
                f"{values.format_clock(reading.end_min)})",
                code="weather_window",
            )
        overlapping = [
            row
            for row in list_restrictions(
                store, status="active", section_from=section.from_code, section_to=section.to_code
            )
            if row.starts_at < expires_at and starts_at < row.ends_at
        ]
        for other in overlapping:
            if other.reading_id == reading.id:
                raise ConflictError(
                    f"restriction {other.reference} from this reading already covers "
                    "that section then",
                    code="weather_duplicate",
                )
            if closure or other.kind == "closure":
                raise ConflictError(
                    f"section {section.from_code}-{section.to_code} is already under "
                    f"{other.kind} {other.reference} then",
                    code="weather_already_closed",
                )
        disruption_id = (
            _linked_disruption(store, who, reading, section, imposed_day, start, expires_at)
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
                section.from_code,
                section.to_code,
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
                reading.id,
                section.id,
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
            f"{section.from_code}-{section.to_code} {limit or 'closed'}",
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
    remark = values.note_text(note, max_length=500)
    with store.mutation(actor) as who:
        restriction = get_restriction(store, reference)
        if restriction.status != "active":
            raise StateError(
                f"weather restriction {restriction.reference} is already lifted",
                code="weather_state",
            )
        require_second_person(
            who,
            restriction.imposed_by,
            "a weather restriction must be lifted by someone other than its imposer",
        )
        if weather.moment(lifted_day, lifted_min) < restriction.starts_at:
            raise ValidationError(
                "a restriction cannot be lifted before it was imposed", code="weather_window"
            )
        if resolve_disruption:
            if restriction.disruption_reference is None:
                raise ValidationError(
                    "this restriction carries no disruption to resolve", code="weather_disruption"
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
            (who, lifted_day, lifted_min, remark, restriction.id),
        )
        store.audit(who, "weather.lift", "weather_restriction", restriction.reference, remark)
    return get_restriction(store, reference)


def list_restrictions(
    store: Store,
    *,
    status: str | None = None,
    kind: str | None = None,
    phenomenon: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    on_date: str | None = None,
    at_min: int | None = None,
) -> list[WeatherRestriction]:
    """Weather restrictions, closures first, optionally only those in force."""
    section_id: int | None = None
    if section_from or section_to:
        if not section_from or not section_to:
            raise ValidationError("a section filter needs both ends", code="weather_location")
        section_id = network.require_section(store, section_from, section_to).id
    filters = (
        values.choice_or_none(status, WEATHER_RESTRICTION_STATUSES, field="status"),
        values.choice_or_none(kind, RESTRICTION_KINDS, field="kind"),
        values.choice_or_none(phenomenon, weather.PHENOMENA, field="phenomenon"),
        section_id,
    )
    rows = records.filtered_list(
        store,
        _RESTRICTION_SELECT,
        ("r.status", "r.kind", "w.phenomenon", "r.section_id"),
        filters,
        "CASE r.kind WHEN 'closure' THEN 0 ELSE 1 END, r.imposed_on, r.imposed_min, r.reference",
        _restriction_from_row,
    )
    if on_date is not None:
        day = values.parse_date(on_date, field="on").isoformat()
        minute = values.int_range(at_min or 0, "at_min", 0, 2879)
        rows = [row for row in rows if row.in_force(day, minute)]
    return rows


def effective_limit(
    store: Store, section_from: str, section_to: str, *, on_date: str, at_min: int = 0
) -> dict[str, object]:
    """Line speed as slowed by asset and weather restrictions together."""
    day = values.parse_date(on_date, field="on").isoformat()
    minute = values.int_range(at_min, "at_min", 0, 2879)
    section = network.require_section(store, section_from, section_to)
    weather_live = list_restrictions(
        store,
        status="active",
        section_from=section.from_code,
        section_to=section.to_code,
        on_date=day,
        at_min=minute,
    )
    asset_live = [
        row
        for row in asset_restrictions.list_restrictions(
            store, section_from=section.from_code, section_to=section.to_code
        )
        if row.in_force_on(values.parse_date(day, field="on"))
    ]
    covering = weather_activations.covering_activations(store, day)
    seasonal_caps = [row.speed_cap_kmh for row in covering if row.speed_cap_kmh is not None]
    closed = any(row.kind == "closure" for row in weather_live)
    limits = [section.max_speed_kmh, *seasonal_caps]
    limits += [row.limit_kmh for row in weather_live if row.limit_kmh is not None]
    limits += [row.limit_kmh for row in asset_live]
    return {
        "section": f"{section.from_code}-{section.to_code}",
        "on_date": day,
        "at": values.format_clock(minute),
        "line_speed_kmh": section.max_speed_kmh,
        "closed": closed,
        "effective_kmh": None if closed else min(limits),
        "weather_restrictions": [row.to_dict() for row in weather_live],
        "asset_restrictions": [row.to_dict() for row in asset_live],
        "seasonal_cap_kmh": min(seasonal_caps) if seasonal_caps else None,
        "seasonal_activations": [row.to_dict() for row in covering],
        "partial": closed,
    }


def _leg_minutes(length_m: int, speed_kmh: int) -> float:
    return length_m / 1000.0 / speed_kmh * 60.0


def service_impact(
    store: Store,
    section_from: str,
    section_to: str,
    *,
    on_date: str,
    start_min: int,
    end_min: int,
    limit_kmh: int | None = None,
    closure: bool = False,
) -> dict[str, object]:
    """Published services a limit or closure would catch, priced in minutes.

    With no limit stated the section's effective limit at the window
    start is judged, so the same command previews a proposed
    restriction and audits one already imposed.
    """
    day = values.parse_date(on_date, field="on").isoformat()
    start = values.int_range(start_min, "start_min", 0, 2879)
    end = values.int_range(end_min, "end_min", 1, 2879)
    if end <= start:
        raise ValidationError("the impact window runs forward", code="weather_window")
    section = network.require_section(store, section_from, section_to)
    if limit_kmh is None and not closure:
        effective = effective_limit(
            store, section.from_code, section.to_code, on_date=day, at_min=min(start, 1439)
        )
        closure = bool(effective["closed"])
        stated = effective["effective_kmh"]
        limit_kmh = stated if isinstance(stated, int) else None
    if limit_kmh is not None:
        limit_kmh = values.int_range(limit_kmh, "limit_kmh", 5, 350)
    sections = network.sections_by_pair(store)
    entries: list[dict[str, object]] = []
    for service in timetable.list_services(store, service_date=day, status="published"):
        for leg in scheduling.traversals(store, service, sections):
            if leg.section_id != section.id:
                continue
            if not weather.windows_overlap((leg.start_min, leg.end_min), (start, end)):
                continue
            scheduled = leg.end_min - leg.start_min
            entry: dict[str, object] = {
                **service.identity_fields(),
                "leg": f"{leg.from_code}-{leg.to_code}",
                "departs": values.format_clock(leg.start_min),
                "scheduled_minutes": scheduled,
            }
            if closure or limit_kmh is None:
                entry.update(
                    verdict="must_cancel_or_divert", extra_minutes=None, slack_minutes=None
                )
            else:
                needed = _leg_minutes(section.length_m, limit_kmh)
                slack = scheduled - needed
                entry.update(
                    verdict="conflict" if slack < 0 else "tight" if slack < 2 else "ok",
                    extra_minutes=max(
                        0, math.ceil(needed - _leg_minutes(section.length_m, section.max_speed_kmh))
                    ),
                    slack_minutes=round(slack, 1),
                )
            entries.append(entry)
    verdicts = [str(entry["verdict"]) for entry in entries]
    return {
        "section": f"{section.from_code}-{section.to_code}",
        "on_date": day,
        "window": values.clock_window(start, end),
        "limit_kmh": limit_kmh,
        "closure": closure,
        "services": entries,
        "affected": len(entries),
        "conflicts": verdicts.count("conflict") + verdicts.count("must_cancel_or_divert"),
        "tight": verdicts.count("tight"),
        "extra_minutes_total": sum(
            records.as_int(entry["extra_minutes"])
            for entry in entries
            if entry["extra_minutes"] is not None
        ),
        "partial": any(verdict in ("conflict", "must_cancel_or_divert") for verdict in verdicts),
    }

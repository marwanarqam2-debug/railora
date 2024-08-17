"""Speed restrictions imposed by poor infrastructure condition.

A restriction slows one section below line speed from the day it is
imposed until its expiry, or until a second person lifts it early.
It must be justified on record -- the asset in poor or critical
condition, or a major or critical inspection finding against it --
so a restriction is never a free-floating number. The effective
speed on a section is line speed as slowed by every restriction in
force that day; expiry is derived from the dates, never stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import assets, network, records, values
from railora.errors import ConflictError, StateError, ValidationError, second_person
from railora.records import insert_register
from railora.store import Store

RESTRICTION_STATUSES = ("active", "lifted")
SERIOUS_FINDINGS = ("major", "critical")


@dataclass(frozen=True)
class SpeedRestriction(records.ReferencedRecord):
    id: int
    reference: str
    asset_code: str
    inspection_id: int | None
    section_id: int
    section: str
    limit_kmh: int
    reason: str
    imposed_on: str
    expires_on: str
    status: str
    imposed_by: str
    lifted_by: str | None
    lifted_on: str | None
    lift_note: str

    presentation_drop_extra = ("section_id",)

    def in_force_on(self, day: date) -> bool:
        return (
            self.status == "active" and self.imposed_on <= str(day) <= self.expires_on
        )


_restriction_from_row = records.row_factory(SpeedRestriction)

_RESTRICTION_SELECT = (
    "SELECT r.*, s.from_code || '-' || s.to_code AS section FROM speed_restrictions r "
    "JOIN sections s ON s.id = r.section_id "
)
get_restriction = records.reference_getter(
    _RESTRICTION_SELECT + "WHERE r.reference = ?",
    _restriction_from_row,
    "speed restriction",
)


def restriction_section(
    store: Store, asset: assets.Asset, section_from: str | None, section_to: str | None
) -> network.Section:
    """The section a restriction slows: the asset's, or a named neighbour."""
    if asset.section_id is not None:
        if section_from or section_to:
            raise ValidationError(
                f"asset {asset.code} already sits on section {asset.section}",
                code="restriction_section",
            )
        return network.get_section(store, asset.section_id)
    if not (section_from and section_to):
        raise ValidationError(
            f"asset {asset.code} is at station {asset.station_code}; name the section to restrict",
            code="restriction_section",
        )
    section = network.require_section(store, section_from, section_to)
    if asset.station_code not in (section.from_code, section.to_code):
        raise ConflictError(
            f"section {section.from_code}-{section.to_code} does not touch "
            f"station {asset.station_code}",
            code="restriction_section",
        )
    return section


def impose_on_section(
    store: Store,
    who: str,
    asset: assets.Asset,
    section: network.Section,
    *,
    inspection_id: int | None,
    limit_kmh: int,
    imposed: date,
    expires: date,
    reason: str,
) -> SpeedRestriction:
    limit = values.int_range(limit_kmh, "limit_kmh", 5, 350)
    if limit >= section.max_speed_kmh:
        raise ValidationError(
            f"a restriction of {limit} km/h does not slow section "
            f"{section.from_code}-{section.to_code} (line speed {section.max_speed_kmh})",
            code="restriction_not_slower",
        )
    if expires <= imposed:
        raise ValidationError(
            "a restriction must expire after it is imposed", code="expiry_order"
        )
    reference = records.new_reference(store, "speed_restrictions", "SR")
    insert_register(
        store,
        who,
        "speed_restrictions",
        (
            "asset.restriction_impose",
            "asset",
            asset.code,
            f"{reference} {limit} km/h until {expires}",
        ),
        reference,
        asset_code=asset.code,
        inspection_id=inspection_id,
        section_id=section.id,
        limit_kmh=limit,
        reason=reason,
        imposed_on=imposed.isoformat(),
        expires_on=expires.isoformat(),
        status="active",
        stamp=("imposed_by", "created_at"),
    )
    return get_restriction(store, reference)


def impose_restriction(
    store: Store,
    actor: str | None,
    asset_code: str,
    *,
    limit_kmh: int,
    imposed_on: str,
    expires_on: str,
    reason: str,
    section_from: str | None = None,
    section_to: str | None = None,
) -> SpeedRestriction:
    """Impose an expiring restriction justified by the asset's condition."""
    imposed = values.parse_date(imposed_on, field="imposed_on")
    expires = values.parse_date(expires_on, field="expires_on")
    why = values.require_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        asset = assets.live_asset(store, asset_code, "restricted")
        latest = store.fetchone(
            "SELECT severity FROM asset_inspections WHERE asset_code = ? "
            "ORDER BY inspected_on DESC, id DESC LIMIT 1",
            (asset.code,),
        )
        serious = latest is not None and str(latest["severity"]) in SERIOUS_FINDINGS
        if asset.condition_grade not in ("poor", "critical") and not serious:
            raise ValidationError(
                f"asset {asset.code} is in {asset.condition_grade} condition with no "
                "serious finding; a restriction needs a justification on record",
                code="restriction_unjustified",
            )
        return impose_on_section(
            store,
            who,
            asset,
            restriction_section(store, asset, section_from, section_to),
            inspection_id=None,
            limit_kmh=limit_kmh,
            imposed=imposed,
            expires=expires,
            reason=why,
        )


def lift_restriction(
    store: Store, actor: str | None, reference: str, *, on_date: str, note: str = ""
) -> SpeedRestriction:
    """Lift a restriction early; a second person, never its imposer."""
    lifted = values.on_day(on_date)
    remark = values.note_text(note, max_length=500)
    with store.mutation(actor) as who:
        restriction = get_restriction(store, reference)
        if restriction.status != "active":
            raise StateError(
                f"speed restriction {restriction.reference} is already lifted",
                code="restriction_state",
            )
        second_person(
            who,
            restriction.imposed_by,
            "a speed restriction must be lifted by someone other than its imposer",
        )
        if lifted.isoformat() < restriction.imposed_on:
            raise ValidationError(
                "a restriction cannot be lifted before it was imposed",
                code="lift_order",
            )
        store.execute(
            "UPDATE speed_restrictions SET status = 'lifted', lifted_by = ?, "
            "lifted_on = ?, lift_note = ? WHERE id = ?",
            (who, lifted.isoformat(), remark, restriction.id),
        )
        store.audit(
            who,
            "asset.restriction_lift",
            "asset",
            restriction.asset_code,
            restriction.reference,
        )
    return get_restriction(store, restriction.reference)


_list_restrictions = records.list_factory(
    _RESTRICTION_SELECT,
    _restriction_from_row,
    "r.expires_on, r.id",
    (
        records.choice_filter(
            "status", "r.status", RESTRICTION_STATUSES, field="status"
        ),
        records.section_filter(
            "r.section_id",
            lambda store, section_from, section_to: (
                network.require_section(store, section_from or "", section_to or "").id
                if section_from or section_to
                else None
            ),
        ),
    ),
)


def list_restrictions(
    store: Store,
    *,
    status: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    on_date: str | None = None,
) -> list[SpeedRestriction]:
    rows = _list_restrictions(
        store, status=status, section_from=section_from, section_to=section_to
    )
    if on_date:
        rows = [row for row in rows if row.in_force_on(values.on_day(on_date))]
    return rows


def effective_speed_limit(
    store: Store, from_code: str, to_code: str, *, on_date: str
) -> values.Report:
    """Line speed on a section as slowed by restrictions in force that day."""
    speed_day = values.on_day(on_date)
    section = network.require_section(store, from_code, to_code)
    live = [
        row
        for row in list_restrictions(
            store, section_from=section.from_code, section_to=section.to_code
        )
        if row.in_force_on(speed_day)
    ]
    return {
        "section": f"{section.from_code}-{section.to_code}",
        "on_date": speed_day.isoformat(),
        "line_speed_kmh": section.max_speed_kmh,
        "effective_kmh": min([section.max_speed_kmh, *(r.limit_kmh for r in live)]),
        "restrictions": [row.to_dict() for row in live],
    }

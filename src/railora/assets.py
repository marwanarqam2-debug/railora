"""Infrastructure asset register: what the railway is made of.

Every asset -- rail, sleepers, ballast, signalling, points, a level
crossing, a bridge or tunnel, overhead line equipment -- sits on
exactly one track section or at exactly one station, carries a
condition grade, and ages against an expected life counted from
installation or its last renewal, whichever is later. Remaining life
and the next inspection due date are always derived from those stored
facts (the inspection interval defaults by asset kind, as does the
expected life), never stored, so a renewal or a recorded inspection
cannot leave a stale due date behind. Inspections, the work orders
their findings raise and speed restrictions live in
:mod:`railora.asset_inspections`; renewal planning in
:mod:`railora.asset_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

ASSET_KINDS = (
    "rail",
    "sleeper",
    "ballast",
    "signalling",
    "points",
    "level_crossing",
    "bridge",
    "tunnel",
    "overhead_line",
)
CONDITION_GRADES = ("good", "fair", "poor", "critical")
ASSET_STATUSES = ("active", "retired")
# Examination cadence and design life by kind: signalling, points and
# crossings are looked at monthly, structures yearly, and a bridge is
# expected to outlive several generations of rail on top of it.
_KIND_DEFAULTS: dict[str, tuple[int, int]] = {
    "rail": (90, 30),
    "sleeper": (180, 25),
    "ballast": (180, 20),
    "signalling": (30, 25),
    "points": (30, 20),
    "level_crossing": (30, 20),
    "bridge": (365, 100),
    "tunnel": (365, 100),
    "overhead_line": (90, 40),
}
CONDITION_RISK = {"good": 0, "fair": 1, "poor": 3, "critical": 6}


def require_condition(value: str) -> str:
    """A validated condition grade, shared by register and inspections."""
    return values.require_choice(value, CONDITION_GRADES, field="condition")


def default_interval_days(kind: str) -> int:
    """The inspection interval a kind is examined on unless overridden."""
    return _KIND_DEFAULTS[kind][0]


def default_life_years(kind: str) -> int:
    """The expected life a kind is registered with unless overridden."""
    return _KIND_DEFAULTS[kind][1]


@dataclass(frozen=True)
class Asset(records.Record):
    code: str
    kind: str
    name: str
    section_id: int | None
    station_code: str | None
    section: str | None
    condition_grade: str
    installed_on: str
    expected_life_years: int
    last_renewed_on: str | None
    renewal_cost_cents: int
    inspection_interval_days: int
    status: str
    created_by: str
    last_inspected_on: str | None = None
    open_work_orders: int = 0

    presentation_drop = ("section_id", "renewal_cost_cents")

    @property
    def life_base_on(self) -> date:
        """The date expected life counts from: renewal, else installation."""
        return date.fromisoformat(self.last_renewed_on or self.installed_on)

    @property
    def life_expires_on(self) -> date:
        return add_years(self.life_base_on, self.expected_life_years)

    @property
    def next_inspection_due_on(self) -> date:
        anchor = date.fromisoformat(self.last_inspected_on or self.installed_on)
        return anchor + timedelta(days=self.inspection_interval_days)

    def presentation_extra(self) -> dict[str, object]:
        return {
            **records.money_presentation(renewal_cost=self.renewal_cost_cents),
            "life_expires_on": self.life_expires_on.isoformat(),
            "next_inspection_due_on": self.next_inspection_due_on.isoformat(),
        }

    def dated_dict(self, on_day: date) -> dict[str, object]:
        """Presentation as of a day: remaining life and overdue flags."""
        entry = self.to_dict()
        remaining = (self.life_expires_on - on_day).days
        entry["remaining_life_days"] = remaining
        entry["past_life"] = self.status == "active" and remaining < 0
        entry["inspection_overdue"] = (
            self.status == "active" and self.next_inspection_due_on < on_day
        )
        entry["inspection_overdue_days"] = max(0, (on_day - self.next_inspection_due_on).days)
        return entry


def add_years(day: date, years: int) -> date:
    """``day`` shifted by whole years; 29 February lands on 28 February."""
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=28)


_ASSET_SELECT = (
    "SELECT a.*, CASE WHEN s.id IS NULL THEN NULL "
    "ELSE s.from_code || '-' || s.to_code END AS section, "
    "(SELECT MAX(i.inspected_on) FROM asset_inspections i "
    "WHERE i.asset_code = a.code) AS last_inspected_on, "
    "(SELECT COUNT(*) FROM asset_work_orders w WHERE w.asset_code = a.code "
    "AND w.status IN ('open', 'planned')) AS open_work_orders "
    "FROM infrastructure_assets a LEFT JOIN sections s ON s.id = a.section_id "
)
_asset_from_row = records.row_factory(Asset)

get_asset = records.key_getter(
    _ASSET_SELECT + "WHERE a.code = ?",
    _asset_from_row,
    "asset",
    prepare=lambda code: values.require_code(str(code), field="asset code"),
)


def live_asset(store: Store, code: str, action: str) -> Asset:
    """An asset that can still be worked on; retired ones are history."""
    asset = get_asset(store, code)
    if asset.status == "retired":
        raise StateError(
            f"asset {asset.code} is retired and cannot be {action}", code="asset_retired"
        )
    return asset


def asset_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional asset filter, validated when given, None when absent."""
    return get_asset(store, code).code if code else None


def _asset_location(
    store: Store,
    station_code: str | None,
    section_from: str | None,
    section_to: str | None,
) -> tuple[int | None, str | None]:
    """Resolve the one location an asset names, refusing stray extras."""
    named = [part for part in (station_code, section_from, section_to) if part]
    if station_code and len(named) == 1:
        return None, network.require_station_code(store, station_code)
    if section_from and section_to and not station_code:
        return network.require_section(store, section_from, section_to).id, None
    raise ValidationError(
        "an asset must name exactly one station or one section (both ends)",
        code="asset_location",
    )


def register_asset(
    store: Store,
    actor: str | None,
    code: str,
    *,
    kind: str,
    name: str,
    station_code: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
    condition_grade: str = "fair",
    installed_on: str,
    expected_life_years: int | None = None,
    last_renewed_on: str | None = None,
    renewal_cost_cents: int = 0,
    inspection_interval_days: int | None = None,
) -> Asset:
    """Register one infrastructure asset on a section or at a station."""
    asset_code = values.require_code(code, field="asset code")
    asset_kind = values.require_choice(kind, ASSET_KINDS, field="asset kind")
    heading = values.require_text(name, field="asset name", max_length=200)
    grade = require_condition(condition_grade)
    installed = values.parse_date(installed_on, field="installed_on")
    renewed = (
        values.parse_date(last_renewed_on, field="last_renewed_on") if last_renewed_on else None
    )
    if renewed is not None and renewed < installed:
        raise ValidationError(
            "last renewal cannot predate installation", code="renewal_before_install"
        )
    life = values.int_range(
        default_life_years(asset_kind) if expected_life_years is None else expected_life_years,
        "expected_life_years",
        1,
        150,
    )
    interval = values.int_range(
        default_interval_days(asset_kind)
        if inspection_interval_days is None
        else inspection_interval_days,
        "inspection_interval_days",
        1,
        3650,
    )
    cost = values.int_range(renewal_cost_cents, "renewal_cost_cents", 0, 10**12)
    with store.mutation(actor) as who:
        section_id, station = _asset_location(store, station_code, section_from, section_to)
        if store.fetchone("SELECT code FROM infrastructure_assets WHERE code = ?", (asset_code,)):
            raise ConflictError(f"asset {asset_code} already exists", code="asset_exists")
        store.execute(
            "INSERT INTO infrastructure_assets(code, kind, name, section_id, station_code, "
            "condition_grade, installed_on, expected_life_years, last_renewed_on, "
            "renewal_cost_cents, inspection_interval_days, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                asset_code,
                asset_kind,
                heading,
                section_id,
                station,
                grade,
                installed.isoformat(),
                life,
                renewed.isoformat() if renewed else None,
                cost,
                interval,
                who,
                utc_now_iso(),
            ),
        )
        where = station or f"section {section_id}"
        store.audit(who, "asset.register", "asset", asset_code, f"{asset_kind} at {where} {grade}")
    return get_asset(store, asset_code)


def list_assets(
    store: Store,
    *,
    kind: str | None = None,
    status: str | None = None,
    condition_grade: str | None = None,
    station_code: str | None = None,
    section_from: str | None = None,
    section_to: str | None = None,
) -> list[Asset]:
    """The register, worst condition first, optionally filtered."""
    filters = (
        values.choice_or_none(kind, ASSET_KINDS, field="asset kind"),
        values.choice_or_none(status, ASSET_STATUSES, field="status"),
        values.choice_or_none(condition_grade, CONDITION_GRADES, field="condition"),
        network.station_code_or_none(store, station_code),
    )
    section_id: int | None = None
    if section_from or section_to:
        section_id, _station = _asset_location(store, None, section_from, section_to)
    return store.query(
        _ASSET_SELECT + "WHERE (? IS NULL OR a.kind = ?) AND (? IS NULL OR a.status = ?) "
        "AND (? IS NULL OR a.condition_grade = ?) AND (? IS NULL OR a.station_code = ?) "
        "AND (? IS NULL OR a.section_id = ?) "
        "ORDER BY CASE a.condition_grade WHEN 'critical' THEN 0 WHEN 'poor' THEN 1 "
        "WHEN 'fair' THEN 2 ELSE 3 END, a.code",
        (*records.nullable_params(*filters), section_id, section_id),
        _asset_from_row,
    )


def set_condition(store: Store, code: str, grade: str) -> None:
    """Restate an asset's condition grade inside the caller's transaction."""
    store.execute(
        "UPDATE infrastructure_assets SET condition_grade = ? WHERE code = ?", (grade, code)
    )


def renew_asset(
    store: Store,
    actor: str | None,
    code: str,
    *,
    on_date: str,
    condition_grade: str = "good",
    renewal_cost_cents: int | None = None,
) -> Asset:
    """Record a renewal: life restarts, condition resets, estimate updates."""
    renewed = values.parse_date(on_date, field="on_date")
    grade = require_condition(condition_grade)
    cost = (
        None
        if renewal_cost_cents is None
        else values.int_range(renewal_cost_cents, "renewal_cost_cents", 0, 10**12)
    )
    with store.mutation(actor) as who:
        asset = live_asset(store, code, "renewed")
        if renewed <= asset.life_base_on:
            raise ValidationError(
                f"renewal on {renewed} does not move asset {asset.code} past its "
                f"life base {asset.life_base_on}",
                code="renewal_not_later",
            )
        store.execute(
            "UPDATE infrastructure_assets SET last_renewed_on = ?, condition_grade = ?, "
            "renewal_cost_cents = COALESCE(?, renewal_cost_cents) WHERE code = ?",
            (renewed.isoformat(), grade, cost, asset.code),
        )
        store.audit(who, "asset.renew", "asset", asset.code, f"renewed {renewed} condition {grade}")
    return get_asset(store, code)


def retire_asset(store: Store, actor: str | None, code: str) -> Asset:
    """Retire an asset once no work order or restriction is live on it."""
    with store.mutation(actor) as who:
        asset = live_asset(store, code, "retired again")
        live_restrictions = store.scalar_int(
            "SELECT COUNT(*) AS total FROM speed_restrictions "
            "WHERE asset_code = ? AND status = 'active'",
            (asset.code,),
            "total",
        )
        if asset.open_work_orders or live_restrictions:
            raise ConflictError(
                f"asset {asset.code} has {asset.open_work_orders} open work order(s) and "
                f"{live_restrictions} active speed restriction(s); settle them first",
                code="asset_live_work",
            )
        store.execute(
            "UPDATE infrastructure_assets SET status = 'retired' WHERE code = ?", (asset.code,)
        )
        store.audit(who, "asset.retire", "asset", asset.code, asset.name)
    return get_asset(store, code)

"""Season passes: unlimited travel between two stations for a period.

A pass is priced as a stated multiple of the single fare for the same
leg and class -- a week costs eight singles, a month twenty-four, a
quarter sixty -- so the price is reproducible by hand from the fare
product, never a separate opaque tariff. Travel is allowed in either
direction between the two stations on any day inside the validity
window; validation reports every reason a pass does not cover a
journey instead of a bare yes/no.

Refunds are pro-rata by whole unused days. A pass refunded before it
starts returns in full; once started, a ten percent administration
fee applies, and large refunds need a second person, exactly as
ticket refunds do.

A pass may be frozen for a stated number of days inside its validity:
the frozen days do not cover travel and the end date shifts by exactly
the frozen length, so no paid travel day is lost. A pass may also be
extended by a further 7/30/90 days at the same published multiple of
the single fare as a new pass for that period.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, tickets
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso
from railora.values import (
    format_money,
    parse_date,
    parse_date_range,
    percent_of,
    require_choice,
    require_int_range,
    require_text,
)

# duration in days -> price as a multiple of the single fare.
SEASON_MULTIPLIERS: dict[int, int] = {7: 8, 30: 24, 90: 60}
PASS_STATUSES = ("active", "refunded")
REFUND_FEE_PERCENT = 10


@dataclass(frozen=True)
class SeasonPass(records.Record):
    id: int
    reference: str
    fare_code: str
    origin_code: str
    destination_code: str
    travel_class: str
    valid_from: str
    valid_to: str
    price_cents: int
    status: str
    sold_by: str
    refund_cents: int | None
    extension_cents: int = 0
    extended_days: int = 0
    frozen_days: int = 0

    @property
    def paid_cents(self) -> int:
        """Original price plus every extension bought since."""
        return self.price_cents + self.extension_cents

    @property
    def travel_days(self) -> int:
        """Paid travel days: calendar span minus frozen days."""
        return self.duration_days - self.frozen_days

    @property
    def duration_days(self) -> int:
        start = date.fromisoformat(self.valid_from)
        end = date.fromisoformat(self.valid_to)
        return (end - start).days + 1

    def covers(self, on_date: date, origin: str, destination: str) -> list[str]:
        """Reasons this pass does not cover the journey; empty means it does."""
        reasons: list[str] = []
        if self.status != "active":
            reasons.append(f"pass is {self.status}")
        if on_date < date.fromisoformat(self.valid_from):
            reasons.append(f"not valid until {self.valid_from}")
        if on_date > date.fromisoformat(self.valid_to):
            reasons.append(f"expired on {self.valid_to}")
        leg = {self.origin_code, self.destination_code}
        if {origin, destination} != leg or origin == destination:
            reasons.append(
                f"covers {self.origin_code}-{self.destination_code}, not {origin}-{destination}"
            )
        return reasons

    presentation_drop = ("id", "refund_cents", "extension_cents")

    def presentation_extra(self) -> dict[str, object]:
        return {
            **records.money_pair(self.price_cents, self.refund_cents),
            "duration_days": self.duration_days,
            "travel_days": self.travel_days,
            "extension": format_money(self.extension_cents),
            "extension_cents": self.extension_cents,
            "paid_cents": self.paid_cents,
        }


_SEASON_SELECT = (
    "SELECT p.*, f.code AS fare_code, "
    "(SELECT COALESCE(SUM(days), 0) FROM pass_freezes WHERE pass_id = p.id) "
    "AS frozen_days FROM season_passes p JOIN fare_products f ON f.id = p.fare_id "
)


@dataclass(frozen=True)
class PassFreeze(records.Record):
    id: int
    pass_reference: str
    from_date: str
    to_date: str
    days: int
    reason: str
    created_by: str
    created_at: str


def _pass_price(
    store: Store,
    fare_code: str,
    origin: str,
    destination: str,
    travel_class: str,
    duration_days: int,
) -> tuple[int, int, str, str]:
    """(price, fare_id, origin, destination) at the season multiple.

    Selling and extending share this one pricing path, so an extension
    can never drift from what a new pass for the same period costs.
    """
    fare = tickets.get_fare(store, fare_code)
    first = network.get_station(store, origin)
    second = network.get_station(store, destination)
    if first.code == second.code:
        raise ValidationError("origin and destination are the same station")
    single = fare.price_cents(tickets.zones_between(first, second), travel_class)
    return single * SEASON_MULTIPLIERS[duration_days], fare.id, first.code, second.code


def _require_duration(duration_days: int) -> int:
    if duration_days not in SEASON_MULTIPLIERS:
        choices = ", ".join(str(days) for days in sorted(SEASON_MULTIPLIERS))
        raise ValidationError(
            f"duration_days must be one of {choices}, got {duration_days}",
            code="bad_duration",
        )
    return duration_days


def _require_not_expired(season_pass: SeasonPass, moment: date) -> None:
    if moment > date.fromisoformat(season_pass.valid_to):
        raise ConflictError(
            f"season pass {season_pass.reference} expired on {season_pass.valid_to}",
            code="pass_expired",
        )


def _active_pass(store: Store, reference: str, action: str) -> SeasonPass:
    season_pass = get_pass(store, reference)
    _require_active(season_pass, action)
    return season_pass


def _require_active(season_pass: SeasonPass, action: str) -> None:
    if season_pass.status != "active":
        raise StateError(
            f"season pass {season_pass.reference} is {season_pass.status}; cannot {action}",
            code="pass_not_active",
        )


_LIST_QUERY = (
    "SELECT p.*, f.code AS fare_code, (SELECT COALESCE(SUM(days), 0) "
    "FROM pass_freezes WHERE pass_id = p.id) AS frozen_days "
    "FROM season_passes p JOIN fare_products f ON f.id = p.fare_id "
    "WHERE (? IS NULL OR p.status = ?) AND (? IS NULL OR "
    "(p.valid_from <= ? AND p.valid_to >= ? AND NOT EXISTS "
    "(SELECT 1 FROM pass_freezes z WHERE z.pass_id = p.id "
    "AND z.from_date <= ? AND z.to_date >= ?))) ORDER BY p.id"
)

_from_row = records.row_factory(SeasonPass)


def get_pass(store: Store, reference: str) -> SeasonPass:
    return get_one(
        store,
        _SEASON_SELECT + "WHERE p.reference = ?",
        reference.strip().upper(),
        _from_row,
        "season pass",
        "pass_not_found",
    )


def sell_pass(
    store: Store,
    actor: str | None,
    fare_code: str,
    origin: str,
    destination: str,
    *,
    valid_from: str,
    duration_days: int,
    travel_class: str = "standard",
) -> SeasonPass:
    _require_duration(duration_days)
    chosen = require_choice(travel_class, tickets.TRAVEL_CLASSES, field="class")
    start = parse_date(valid_from, field="valid_from")
    with store.mutation(actor) as who:
        price, fare_id, first_code, second_code = _pass_price(
            store, fare_code, origin, destination, chosen, duration_days
        )
        reference = records.new_reference(store, "season_passes", "P")
        store.execute(
            "INSERT INTO season_passes(reference, fare_id, origin_code, "
            "destination_code, travel_class, valid_from, valid_to, price_cents, "
            "status, sold_by, sold_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                reference,
                fare_id,
                first_code,
                second_code,
                chosen,
                start.isoformat(),
                (start + timedelta(days=duration_days - 1)).isoformat(),
                price,
                who,
                utc_now_iso(),
            ),
        )
        _audit_pass(store, who, "sell", reference, format_money(price))
    return get_pass(store, reference)


def list_passes(
    store: Store, *, status: str | None = None, valid_on: str | None = None
) -> list[SeasonPass]:
    wanted = require_choice(status, PASS_STATUSES, field="status") if status else None
    day = parse_date(valid_on, field="valid_on").isoformat() if valid_on else None
    return store.query(_LIST_QUERY, (wanted, wanted, day, day, day, day, day), _from_row)


def validate_pass(
    store: Store, reference: str, *, on_date: str, origin: str, destination: str
) -> dict[str, object]:
    """Whether a pass covers a journey, with every reason it does not."""
    season_pass = get_pass(store, reference)
    day = parse_date(on_date, field="date")
    first = network.get_station(store, origin)
    second = network.get_station(store, destination)
    reasons = season_pass.covers(day, first.code, second.code)
    frozen = store.fetchone(
        "SELECT from_date, to_date FROM pass_freezes WHERE pass_id = ? "
        "AND from_date <= ? AND to_date >= ? ORDER BY from_date LIMIT 1",
        (season_pass.id, day.isoformat(), day.isoformat()),
    )
    if frozen is not None:
        reasons.append(f"frozen {frozen['from_date']} to {frozen['to_date']}")
    return {
        "reference": season_pass.reference,
        "date": day.isoformat(),
        "origin": first.code,
        "destination": second.code,
        "valid": not reasons,
        "reasons": reasons,
        "partial": bool(reasons),
    }


def refund_pass(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    today: date | None = None,
) -> SeasonPass:
    """Pro-rata refund by whole unused days, fee once validity has started."""
    moment = today if today is not None else date.today()
    with store.mutation(actor) as who:
        season_pass = get_pass(store, reference)
        if season_pass.status != "active":
            raise StateError(
                f"season pass {season_pass.reference} is {season_pass.status}",
                code="pass_not_refundable",
            )
        start = date.fromisoformat(season_pass.valid_from)
        end = date.fromisoformat(season_pass.valid_to)
        _require_not_expired(season_pass, moment)
        if moment <= start:
            refund = season_pass.paid_cents
        else:
            future_frozen = store.scalar_int(
                "SELECT COALESCE(SUM(days), 0) AS n FROM pass_freezes "
                "WHERE pass_id = ? AND to_date >= ?",
                (season_pass.id, moment.isoformat()),
                "n",
            )
            unused_days = (end - moment).days + 1 - future_frozen
            pro_rata = season_pass.paid_cents * unused_days // season_pass.travel_days
            refund = pro_rata - percent_of(pro_rata, REFUND_FEE_PERCENT)
        tickets.require_second_person(refund, who, season_pass.sold_by)
        store.execute(
            "UPDATE season_passes SET status = 'refunded', refund_cents = ?, "
            "refunded_by = ?, refunded_at = ? WHERE id = ?",
            (refund, who, utc_now_iso(), season_pass.id),
        )
        _audit_pass(store, who, "refund", season_pass.reference, format_money(refund))
    return get_pass(store, reference)


def _audit_pass(store: Store, who: str, action: str, reference: str, detail: str) -> None:
    store.audit(who, f"pass.{action}", "season_pass", reference, detail)


def _shift_validity(store: Store, season_pass: SeasonPass, days: int) -> None:
    """Move the end date out by ``days``; freeze and extend share this."""
    shifted = date.fromisoformat(season_pass.valid_to) + timedelta(days=days)
    store.execute(
        "UPDATE season_passes SET valid_to = ? WHERE id = ?",
        (shifted.isoformat(), season_pass.id),
    )


def freeze_pass(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    from_date: str,
    days: int,
    reason: str,
) -> SeasonPass:
    """Freeze a pass for ``days`` from a date inside its validity.

    The end date shifts by exactly the frozen length. Freezes may not
    overlap each other, and total frozen days may not exceed the travel
    days originally bought plus extensions -- a pass cannot be frozen
    for longer than it was ever valid to travel.
    """
    start = parse_date(from_date, field="from_date")
    length = require_int_range(days, field="days", minimum=1, maximum=90)
    text = require_text(reason, field="reason", max_length=200)
    end = start + timedelta(days=length - 1)
    with store.mutation(actor) as who:
        season_pass = _active_pass(store, reference, "freeze")
        if start.isoformat() < season_pass.valid_from or end.isoformat() > season_pass.valid_to:
            raise ConflictError(
                f"freeze {start} to {end} is outside validity "
                f"{season_pass.valid_from} to {season_pass.valid_to}",
                code="freeze_outside_validity",
            )
        overlap = store.scalar_int(
            "SELECT COUNT(*) AS n FROM pass_freezes WHERE pass_id = ? "
            "AND from_date <= ? AND to_date >= ?",
            (season_pass.id, end.isoformat(), start.isoformat()),
            "n",
        )
        if overlap:
            raise ConflictError(
                f"season pass {season_pass.reference} is already frozen then",
                code="freeze_overlap",
            )
        if season_pass.frozen_days + length > season_pass.travel_days:
            raise ConflictError(
                f"freezing {length} more days exceeds the "
                f"{season_pass.travel_days} travel days bought",
                code="freeze_too_long",
            )
        store.execute(
            "INSERT INTO pass_freezes(pass_id, from_date, to_date, days, reason, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (season_pass.id, start.isoformat(), end.isoformat(), length, text, who, utc_now_iso()),
        )
        _shift_validity(store, season_pass, length)
        _audit_pass(store, who, "freeze", season_pass.reference, f"{start} +{length}d")
    return get_pass(store, reference)


def list_freezes(store: Store, reference: str) -> list[PassFreeze]:
    season_pass = get_pass(store, reference)
    return store.query(
        "SELECT z.*, p.reference AS pass_reference FROM pass_freezes z "
        "JOIN season_passes p ON p.id = z.pass_id WHERE z.pass_id = ? "
        "ORDER BY z.from_date, z.id",
        (season_pass.id,),
        records.row_factory(PassFreeze),
    )


def extend_pass(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    duration_days: int,
    today: date | None = None,
) -> SeasonPass:
    """Extend validity by 7/30/90 days at the published season multiple."""
    _require_duration(duration_days)
    moment = today if today is not None else date.today()
    with store.mutation(actor) as who:
        season_pass = _active_pass(store, reference, "extend")
        _require_not_expired(season_pass, moment)
        price, _fare_id, _origin, _destination = _pass_price(
            store,
            season_pass.fare_code,
            season_pass.origin_code,
            season_pass.destination_code,
            season_pass.travel_class,
            duration_days,
        )
        _shift_validity(store, season_pass, duration_days)
        store.execute(
            "UPDATE season_passes SET extension_cents = extension_cents + ?, "
            "extended_days = extended_days + ? WHERE id = ?",
            (price, duration_days, season_pass.id),
        )
        _audit_pass(
            store, who, "extend", season_pass.reference, f"+{duration_days}d {format_money(price)}"
        )
    return get_pass(store, reference)


_PASS_REPORT_FIELDS = (
    "passes",
    "price_cents",
    "extension_cents",
    "extended_days",
    "refund_cents",
    "refunded",
    "frozen_days",
)


def pass_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    """Season passes starting in a range, by class, with money and freezes.

    Attribution is the first valid day. Extension money is stated apart
    from the original price so a report reader can see how much revenue
    came from keeping passes alive versus selling new ones; frozen days
    are the total freeze length on those passes whenever it falls.
    """
    start, end = parse_date_range(from_date, to_date, max_days=366)
    groups = store.query(
        "SELECT p.travel_class AS class, COUNT(*) AS passes, "
        "SUM(p.price_cents) AS price_cents, "
        "SUM(p.extension_cents) AS extension_cents, "
        "SUM(p.extended_days) AS extended_days, "
        "COALESCE(SUM(p.refund_cents), 0) AS refund_cents, "
        "SUM(p.status = 'refunded') AS refunded, "
        "(SELECT COALESCE(SUM(z.days), 0) FROM pass_freezes z "
        " JOIN season_passes p2 ON p2.id = z.pass_id "
        " WHERE p2.travel_class = p.travel_class "
        " AND p2.valid_from BETWEEN ? AND ?) AS frozen_days "
        "FROM season_passes p WHERE p.valid_from BETWEEN ? AND ? "
        "GROUP BY p.travel_class ORDER BY p.travel_class",
        (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
        records.dict_factory("class", *_PASS_REPORT_FIELDS, int_fields=_PASS_REPORT_FIELDS),
    )
    report = records.grouped_range_report(start, end, groups, _PASS_REPORT_FIELDS)
    report["net_cents"] = (
        records.as_int(report["price_cents"])
        + records.as_int(report["extension_cents"])
        - records.as_int(report["refund_cents"])
    )
    return report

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
"""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, tickets
from railora.errors import ConflictError, NotFoundError, StateError, ValidationError
from railora.store import Store, utc_now_iso
from railora.values import format_money, parse_date, percent_of, require_choice

# duration in days -> price as a multiple of the single fare.
SEASON_MULTIPLIERS: dict[int, int] = {7: 8, 30: 24, 90: 60}
PASS_STATUSES = ("active", "refunded")
REFUND_FEE_PERCENT = 10


@dataclass(frozen=True)
class SeasonPass:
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

    def to_dict(self) -> dict[str, object]:
        return records.to_dict(
            self,
            rename={
                "fare_code": "fare",
                "origin_code": "origin",
                "destination_code": "destination",
                "travel_class": "class",
            },
            drop=("id", "refund_cents"),
            extra={
                "price": format_money(self.price_cents),
                "refund": (
                    format_money(self.refund_cents) if self.refund_cents is not None else None
                ),
                "duration_days": self.duration_days,
            },
        )


_SEASON_SELECT = (
    "SELECT p.*, f.code AS fare_code FROM season_passes p JOIN fare_products f ON f.id = p.fare_id "
)


def _from_row(row: sqlite3.Row) -> SeasonPass:
    return records.from_row(SeasonPass, row)


def get_pass(store: Store, reference: str) -> SeasonPass:
    row = store.fetchone(_SEASON_SELECT + "WHERE p.reference = ?", (reference.strip().upper(),))
    if row is None:
        raise NotFoundError(f"season pass {reference} does not exist", code="pass_not_found")
    return _from_row(row)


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
    if duration_days not in SEASON_MULTIPLIERS:
        choices = ", ".join(str(days) for days in sorted(SEASON_MULTIPLIERS))
        raise ValidationError(
            f"duration_days must be one of {choices}, got {duration_days}",
            code="bad_duration",
        )
    chosen = require_choice(travel_class, tickets.TRAVEL_CLASSES, field="class")
    start = parse_date(valid_from, field="valid_from")
    with store.mutation(actor) as who:
        fare = tickets.get_fare(store, fare_code)
        first = network.get_station(store, origin)
        second = network.get_station(store, destination)
        if first.code == second.code:
            raise ValidationError("origin and destination are the same station")
        single = fare.price_cents(tickets.zones_between(first, second), chosen)
        price = single * SEASON_MULTIPLIERS[duration_days]
        reference = "P" + secrets.token_hex(4).upper()
        while store.fetchone("SELECT id FROM season_passes WHERE reference = ?", (reference,)):
            reference = "P" + secrets.token_hex(4).upper()
        store.execute(
            "INSERT INTO season_passes(reference, fare_id, origin_code, "
            "destination_code, travel_class, valid_from, valid_to, price_cents, "
            "status, sold_by, sold_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                reference,
                fare.id,
                first.code,
                second.code,
                chosen,
                start.isoformat(),
                (start + timedelta(days=duration_days - 1)).isoformat(),
                price,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "pass.sell", "season_pass", reference, format_money(price))
    return get_pass(store, reference)


def list_passes(
    store: Store, *, status: str | None = None, valid_on: str | None = None
) -> list[SeasonPass]:
    wanted = require_choice(status, PASS_STATUSES, field="status") if status else None
    day = parse_date(valid_on, field="valid_on").isoformat() if valid_on else None
    rows = store.fetchall(
        _SEASON_SELECT + "WHERE (? IS NULL OR p.status = ?) "
        "AND (? IS NULL OR (p.valid_from <= ? AND p.valid_to >= ?)) ORDER BY p.id",
        (wanted, wanted, day, day, day),
    )
    return [_from_row(row) for row in rows]


def validate_pass(
    store: Store, reference: str, *, on_date: str, origin: str, destination: str
) -> dict[str, object]:
    """Whether a pass covers a journey, with every reason it does not."""
    season_pass = get_pass(store, reference)
    day = parse_date(on_date, field="date")
    first = network.get_station(store, origin)
    second = network.get_station(store, destination)
    reasons = season_pass.covers(day, first.code, second.code)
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
        if moment > end:
            raise ConflictError(
                f"season pass {season_pass.reference} expired on {season_pass.valid_to}",
                code="pass_expired",
            )
        if moment <= start:
            refund = season_pass.price_cents
        else:
            unused_days = (end - moment).days + 1
            pro_rata = season_pass.price_cents * unused_days // season_pass.duration_days
            refund = pro_rata - percent_of(pro_rata, REFUND_FEE_PERCENT)
        if refund > tickets.LARGE_REFUND_CENTS and who == season_pass.sold_by:
            raise ConflictError(
                "a refund over "
                f"{format_money(tickets.LARGE_REFUND_CENTS)} must be made by "
                "someone other than the seller",
                code="segregation_of_duties",
            )
        store.execute(
            "UPDATE season_passes SET status = 'refunded', refund_cents = ?, "
            "refunded_by = ?, refunded_at = ? WHERE id = ?",
            (refund, who, utc_now_iso(), season_pass.id),
        )
        store.audit(
            who,
            "pass.refund",
            "season_pass",
            season_pass.reference,
            format_money(refund),
        )
    return get_pass(store, reference)

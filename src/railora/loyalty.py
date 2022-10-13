"""Passenger loyalty: points earned from tickets, redeemed as vouchers.

A member presents a ticket reference and earns one point per whole
dollar of net fare, doubled in first class. Each earn is a lot that
expires after a year; redemption spends the oldest live lots first, so
expiry never quietly eats points a member could have used. Balances,
tiers and expiry are all derived from the lot ledger -- there is no
stored balance to drift. Redeeming mints a voucher worth one cent per
point, itself expiring, which can be applied once against a later
ticket and then is spent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import records, tickets, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

POINTS_EXPIRY_DAYS = 365
VOUCHER_EXPIRY_DAYS = 180
MIN_REDEEM_POINTS = 100
TIER_THRESHOLDS = (("gold", 5000), ("silver", 1000), ("bronze", 0))


@dataclass(frozen=True)
class LoyaltyMember(records.Record):
    id: int
    code: str
    name: str
    email: str
    joined_on: str
    status: str


@dataclass(frozen=True)
class PointsLot(records.Record):
    id: int
    member_code: str
    ticket_reference: str
    points: int
    remaining: int
    earned_on: str
    expires_on: str


@dataclass(frozen=True)
class Voucher(records.Record):
    id: int
    reference: str
    member_code: str
    value_cents: int
    issued_on: str
    expires_on: str
    status: str
    applied_ticket: str | None = None


_member_from_row = records.row_factory(LoyaltyMember)
_lot_from_row = records.row_factory(PointsLot)
_voucher_from_row = records.row_factory(Voucher)
_MEMBER_SELECT = "SELECT id, code, name, email, joined_on, status FROM loyalty_members "
_LOT_SELECT = (
    "SELECT l.id, m.code AS member_code, l.ticket_reference, l.points, "
    "l.remaining, l.earned_on, l.expires_on FROM loyalty_lots l "
    "JOIN loyalty_members m ON m.id = l.member_id "
)
_VOUCHER_SELECT = (
    "SELECT v.id, v.reference, m.code AS member_code, v.value_cents, "
    "v.issued_on, v.expires_on, v.status, v.applied_ticket "
    "FROM loyalty_vouchers v JOIN loyalty_members m ON m.id = v.member_id "
)


def _tier_for(lifetime_points: int) -> str:
    for tier_name, threshold in TIER_THRESHOLDS:
        if lifetime_points >= threshold:
            return tier_name
    return "bronze"


def enrol_member(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    email: str,
    joined_on: str,
) -> LoyaltyMember:
    member_code = values.require_code(code, field="member code")
    display_name = values.require_text(name, field="name", max_length=120)
    contact = values.require_text(email, field="email", max_length=200)
    if "@" not in contact or contact.startswith("@") or contact.endswith("@"):
        raise ValidationError("email must contain an @ with text on both sides")
    joined = values.parse_date(joined_on, field="joined date")
    with store.mutation(actor) as who:
        clash = store.fetchone(
            "SELECT id FROM loyalty_members WHERE code = ? OR lower(email) = lower(?)",
            (member_code, contact),
        )
        if clash is not None:
            raise ConflictError(
                f"loyalty member {member_code} or that email is already enrolled",
                code="loyalty_member_exists",
            )
        member_id = store.insert_id(
            "INSERT INTO loyalty_members(code, name, email, joined_on, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (member_code, display_name, contact, joined.isoformat(), utc_now_iso()),
        )
        store.audit(who, "loyalty.enrol", "loyalty_member", member_code, contact)
    _ = member_id
    return get_member(store, member_code)


def get_member(store: Store, code: str) -> LoyaltyMember:
    return get_one(
        store,
        _MEMBER_SELECT + "WHERE code = ?",
        values.require_code(code, field="member code"),
        _member_from_row,
        "loyalty member",
    )


def set_member_status(store: Store, actor: str | None, code: str, *, status: str) -> LoyaltyMember:
    wanted = values.require_choice(status, ("active", "suspended"), field="status")
    with store.mutation(actor) as who:
        enrollee = get_member(store, code)
        if enrollee.status == wanted:
            raise StateError(
                f"loyalty member {enrollee.code} is already {wanted}",
                code="loyalty_status_unchanged",
            )
        store.execute("UPDATE loyalty_members SET status = ? WHERE id = ?", (wanted, enrollee.id))
        store.audit(who, "loyalty.status", "loyalty_member", enrollee.code, wanted)
    return get_member(store, code)


def _require_active(member: LoyaltyMember, action: str) -> None:
    if member.status != "active":
        raise StateError(
            f"loyalty member {member.code} is suspended and cannot {action}",
            code="loyalty_member_suspended",
        )


def earn_points(
    store: Store,
    actor: str | None,
    code: str,
    ticket_reference: str,
    *,
    earned_on: str,
) -> dict[str, object]:
    """Credit points for one presented ticket, once only."""
    earned = values.parse_date(earned_on, field="earned date")
    with store.mutation(actor) as who:
        member = get_member(store, code)
        _require_active(member, "earn points")
        ticket = tickets.get_ticket(store, ticket_reference)
        if ticket.status == "refunded":
            raise StateError(
                f"ticket {ticket.reference} was refunded and earns no points",
                code="loyalty_ticket_refunded",
            )
        if earned.isoformat() < member.joined_on:
            raise ValidationError("points cannot be earned before enrolment")
        already = store.fetchone(
            "SELECT id FROM loyalty_lots WHERE ticket_reference = ?",
            (ticket.reference,),
        )
        if already is not None:
            raise ConflictError(
                f"ticket {ticket.reference} has already earned points",
                code="loyalty_ticket_credited",
            )
        base_points = ticket.net_paid_cents // 100
        credited = base_points * 2 if ticket.travel_class == "first" else base_points
        if credited <= 0:
            raise ValidationError("this ticket is too cheap to earn a whole point")
        expires = earned + timedelta(days=POINTS_EXPIRY_DAYS)
        lot_id = store.insert_id(
            "INSERT INTO loyalty_lots(member_id, ticket_reference, points, "
            "remaining, earned_on, expires_on) VALUES (?, ?, ?, ?, ?, ?)",
            (
                member.id,
                ticket.reference,
                credited,
                credited,
                earned.isoformat(),
                expires.isoformat(),
            ),
        )
        store.audit(
            who,
            "loyalty.earn",
            "loyalty_member",
            member.code,
            f"{credited} points from {ticket.reference}",
        )
    return {
        "member": member.code,
        "ticket": ticket.reference,
        "points_credited": credited,
        "lot_id": lot_id,
        "expires_on": expires.isoformat(),
        "balance": points_balance(store, code, on_date=earned_on),
    }


def _live_lots(store: Store, member: LoyaltyMember, day: date) -> list[PointsLot]:
    return store.query(
        _LOT_SELECT + "WHERE l.member_id = ? AND l.remaining > 0 AND l.expires_on >= ? "
        "ORDER BY l.expires_on, l.id",
        (member.id, day.isoformat()),
        _lot_from_row,
    )


def points_balance(store: Store, code: str, *, on_date: str | None = None) -> dict[str, object]:
    holder = get_member(store, code)
    balance_day = values.parse_date(on_date, field="on date") if on_date else date.today()
    live = _live_lots(store, holder, balance_day)
    lifetime = store.scalar_int(
        "SELECT COALESCE(SUM(points), 0) AS total FROM loyalty_lots WHERE member_id = ?",
        (holder.id,),
        "total",
    )
    expired_unspent = store.scalar_int(
        "SELECT COALESCE(SUM(remaining), 0) AS total FROM loyalty_lots "
        "WHERE member_id = ? AND expires_on < ?",
        (holder.id, balance_day.isoformat()),
        "total",
    )
    soon = balance_day + timedelta(days=30)
    return {
        "member": holder.code,
        "status": holder.status,
        "on_date": balance_day.isoformat(),
        "balance_points": sum(lot.remaining for lot in live),
        "lifetime_points": lifetime,
        "tier": _tier_for(lifetime),
        "expired_unspent_points": expired_unspent,
        "expiring_within_30_days": sum(
            lot.remaining for lot in live if lot.expires_on <= soon.isoformat()
        ),
        "lots": [lot.to_dict() for lot in live],
    }


def redeem_points(
    store: Store,
    actor: str | None,
    code: str,
    *,
    points: int,
    redeemed_on: str,
) -> Voucher:
    """Spend oldest live lots first and mint a voucher worth the points."""
    wanted = values.require_int_range(
        points, field="points", minimum=MIN_REDEEM_POINTS, maximum=10**9
    )
    redeemed = values.parse_date(redeemed_on, field="redeemed date")
    with store.mutation(actor) as who:
        member = get_member(store, code)
        _require_active(member, "redeem points")
        live = _live_lots(store, member, redeemed)
        available = sum(lot.remaining for lot in live)
        if available < wanted:
            raise ConflictError(
                f"{member.code} has {available} live points, not {wanted}",
                code="loyalty_insufficient_points",
            )
        still_needed = wanted
        for lot in live:
            if still_needed == 0:
                break
            taken = min(lot.remaining, still_needed)
            store.execute(
                "UPDATE loyalty_lots SET remaining = remaining - ? WHERE id = ?",
                (taken, lot.id),
            )
            still_needed -= taken
        reference = records.new_reference(store, "loyalty_vouchers", "L")
        voucher_expiry = redeemed + timedelta(days=VOUCHER_EXPIRY_DAYS)
        voucher_id = store.insert_id(
            "INSERT INTO loyalty_vouchers(reference, member_id, value_cents, "
            "issued_on, expires_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                reference,
                member.id,
                wanted,
                redeemed.isoformat(),
                voucher_expiry.isoformat(),
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "loyalty.redeem",
            "loyalty_member",
            member.code,
            f"{wanted} points for voucher {reference}",
        )
    _ = voucher_id
    return get_voucher(store, reference)


def get_voucher(store: Store, reference: str) -> Voucher:
    return get_one(
        store,
        _VOUCHER_SELECT + "WHERE v.reference = ?",
        values.normalise_reference(reference),
        _voucher_from_row,
        "loyalty voucher",
    )


def apply_voucher(
    store: Store,
    actor: str | None,
    reference: str,
    ticket_reference: str,
    *,
    applied_on: str,
) -> dict[str, object]:
    """Spend a voucher against a later ticket; value never exceeds its price."""
    applied = values.parse_date(applied_on, field="applied date")
    with store.mutation(actor) as who:
        voucher = get_voucher(store, reference)
        if voucher.status != "live":
            raise StateError(
                f"voucher {voucher.reference} is {voucher.status}",
                code="loyalty_voucher_spent",
            )
        if applied.isoformat() > voucher.expires_on:
            raise StateError(
                f"voucher {voucher.reference} expired on {voucher.expires_on}",
                code="loyalty_voucher_expired",
            )
        presented = tickets.get_ticket(store, ticket_reference)
        if presented.status == "refunded":
            raise StateError(
                f"ticket {presented.reference} was refunded",
                code="loyalty_ticket_refunded",
            )
        discount = min(voucher.value_cents, presented.net_paid_cents)
        store.execute(
            "UPDATE loyalty_vouchers SET status = 'applied', applied_ticket = ?, "
            "applied_on = ? WHERE id = ?",
            (presented.reference, applied.isoformat(), voucher.id),
        )
        store.audit(
            who,
            "loyalty.voucher_apply",
            "loyalty_member",
            voucher.member_code,
            f"{voucher.reference} against {presented.reference}",
        )
    return {
        "voucher": voucher.reference,
        "member": voucher.member_code,
        "ticket": presented.reference,
        "discount_cents": discount,
        "ticket_net_cents": presented.net_paid_cents,
        "payable_cents": presented.net_paid_cents - discount,
    }


def list_members(
    store: Store, *, status: str | None = None, on_date: str | None = None
) -> list[dict[str, object]]:
    clauses = ""
    params: tuple[object, ...] = ()
    if status is not None:
        clauses = "WHERE status = ? "
        params = (values.require_choice(status, ("active", "suspended"), field="status"),)
    members = store.query(_MEMBER_SELECT + clauses + "ORDER BY code", params, _member_from_row)
    standings: list[dict[str, object]] = []
    for person in members:
        balance = points_balance(store, person.code, on_date=on_date)
        standings.append(
            {
                **person.to_dict(),
                "balance_points": balance["balance_points"],
                "tier": balance["tier"],
            }
        )
    return standings


def loyalty_report(store: Store, *, on_date: str | None = None) -> dict[str, object]:
    report_day = values.parse_date(on_date, field="on date") if on_date else date.today()
    members = store.query(_MEMBER_SELECT + "ORDER BY code", (), _member_from_row)
    tiers = {"bronze": 0, "silver": 0, "gold": 0}
    outstanding = 0
    for person in members:
        balance = points_balance(store, person.code, on_date=report_day.isoformat())
        tiers[str(balance["tier"])] += 1
        outstanding += records.as_int(balance["balance_points"])
    voucher_rows = store.fetchall(
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(value_cents), 0) AS total "
        "FROM loyalty_vouchers GROUP BY status"
    )
    vouchers = {
        str(row["status"]): {"count": int(row["n"]), "value_cents": int(row["total"])}
        for row in voucher_rows
    }
    return {
        "on_date": report_day.isoformat(),
        "members": len(members),
        "tiers": tiers,
        "outstanding_points": outstanding,
        "outstanding_liability_cents": outstanding,
        "vouchers": vouchers,
        "partial": False,
    }

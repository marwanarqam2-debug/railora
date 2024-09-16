"""Fare catalogue and refund/exchange policies.

A fare product prices a leg; a catalogue entry is how that product
is actually offered -- through one channel, in one class scope,
inside a validity window, bought a stated number of days ahead, at
a stated discount. Entries are drafted, activated by a second
person and retired rather than deleted, so a quota, a pricing rule
or a sold ticket's story can always name the offer it came from.

Refunds stop being a fixed ladder in code: a refund policy is a
named set of hour tiers -- at least this many hours before
departure, refund this share, charge this exchange fee -- stated by
the operator, activated by a second person, and pointed at by the
catalogue entries it governs. Tiers may only be added while the
policy is draft; an active policy is a promise passengers bought
against, so changing it means stating a new one. The bare fare
product keeps the published code ladder in
:mod:`railora.ticket_changes`; a policy is how a managed product
refunds differently, on purpose and on the record.

Dynamic pricing lives in :mod:`railora.revenue_pricing`, quotas and
corporate accounts beside it, allocation and forecasts in
:mod:`railora.revenue_allocation`, boards in
:mod:`railora.revenue_reports`. Money is integer USD cents and
every share integer basis points, exact and reproducible by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import records, tickets, values
from railora.errors import ConflictError, StateError, Transitions, require_transition
from railora.store import Store

CHANNELS = ("station", "online", "mobile", "corporate", "agent", "all")
CLASS_SCOPES = ("any", "standard", "first")
LIFECYCLE_STATUSES = ("draft", "active", "retired")
MAX_DISCOUNT_BP = 9000
MAX_ADVANCE_DAYS = 365
MAX_TIER_HOURS = 8760

_LIFECYCLE: Transitions = {
    "draft": ("active", "retired"),
    "active": ("retired",),
    "retired": (),
}


def adjusted_cents(amount_cents: int, adjustment_bp: int) -> int:
    """``amount_cents`` moved by signed basis points, half-up exact.

    One arithmetic home for every revenue adjustment -- catalogue
    discount, pricing-rule surcharge, corporate discount -- so a
    price quoted by hand from the stated basis points matches the
    price the engine states, cent for cent.
    """
    numerator = amount_cents * (10000 + adjustment_bp)
    if numerator >= 0:
        return (numerator + 5000) // 10000
    return -((-numerator + 5000) // 10000)


def share_cents(amount_cents: int, share_bp: int) -> int:
    """The ``share_bp`` slice of an amount: a discount, a refund."""
    return adjusted_cents(amount_cents, share_bp - 10000)


@dataclass(frozen=True)
class RefundPolicy(records.Record):
    code: str
    name: str
    status: str
    approved_by: str | None
    created_by: str
    tier_count: int = 0
    catalogue_entries: int = 0

    @property
    def live(self) -> bool:
        return self.status == "active"

    def presentation_extra(self) -> values.Report:
        return {**super().presentation_extra(), "live": self.live}


_POLICY_SELECT = (
    "SELECT p.*, (SELECT COUNT(*) FROM refund_policy_tiers t "
    "WHERE t.policy_code = p.code) AS tier_count, "
    "(SELECT COUNT(*) FROM fare_catalogue c "
    "WHERE c.refund_policy_code = p.code) AS catalogue_entries "
    "FROM refund_policies p "
)
_policy_from_row = records.row_factory(RefundPolicy)

get_policy = records.key_getter(
    _POLICY_SELECT + "WHERE p.code = ?",
    _policy_from_row,
    "refund policy",
    prepare=lambda code: values.require_code(str(code), field="policy code"),
)

list_policies = records.list_factory(
    _POLICY_SELECT,
    _policy_from_row,
    "p.code",
    (records.choice_filter("status", "p.status", LIFECYCLE_STATUSES, field="status"),),
)


def policy_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional policy filter, validated when given."""
    return get_policy(store, code).code if code else None


def create_policy(store: Store, actor: str | None, code: str, *, name: str) -> RefundPolicy:
    """Open a draft refund policy; tiers follow, then activation."""
    policy_code = values.require_code(code, field="policy code")
    heading = values.require_text(name, field="policy name", max_length=200)
    with store.mutation(actor) as who:
        if store.fetchone("SELECT code FROM refund_policies WHERE code = ?", (policy_code,)):
            raise ConflictError(f"refund policy {policy_code} already exists", code="policy_exists")
        store.insert_audited(
            who,
            "INSERT INTO refund_policies(code, name, status, created_by, created_at) "
            "VALUES (?, ?, 'draft', ?, ?)",
            (policy_code, heading),
            ("revenue.policy_create", "refund_policy", policy_code, heading),
        )
    return get_policy(store, policy_code)


@dataclass(frozen=True)
class PolicyTier(records.Record):
    id: int
    policy_code: str
    min_hours: int
    refund_bp: int
    exchange_fee_cents: int
    created_by: str

    presentation_drop = ("id", "exchange_fee_cents")
    presentation_money = (("exchange_fee", "exchange_fee_cents"),)

    @property
    def refund_percent_tenths(self) -> int:
        """Refund share in tenths of a percent, for display boards."""
        return self.refund_bp // 10

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "refund_percent_tenths": self.refund_percent_tenths,
        }


_tier_from_row = records.row_factory(PolicyTier)

list_tiers = records.list_factory(
    "SELECT * FROM refund_policy_tiers ",
    _tier_from_row,
    "policy_code, min_hours DESC",
    (records.store_filter("policy_code", "policy_code", policy_code_or_none),),
)


def add_tier(
    store: Store,
    actor: str | None,
    policy_code: str,
    *,
    min_hours: int,
    refund_bp: int,
    exchange_fee_cents: int = 0,
) -> PolicyTier:
    """State one rung of a draft policy's ladder.

    A rung at an hour the policy already states is refused rather
    than restated: two refunds for the same notice period would
    make every quote a coin toss. Once the policy is active its
    ladder is frozen -- passengers bought against it.
    """
    hours = values.int_range(min_hours, "min_hours", 0, MAX_TIER_HOURS)
    share = values.int_range(refund_bp, "refund_bp", 0, 10000)
    fee = values.int_range(exchange_fee_cents, "exchange_fee_cents", 0, 1000000)
    with store.mutation(actor) as who:
        policy = get_policy(store, policy_code)
        if policy.status != "draft":
            raise StateError(
                f"refund policy {policy.code} is {policy.status}; "
                "its ladder is frozen, state a new policy instead",
                code="policy_frozen",
            )
        if store.fetchone(
            "SELECT id FROM refund_policy_tiers WHERE policy_code = ? AND min_hours = ?",
            (policy.code, hours),
        ):
            raise ConflictError(
                f"policy {policy.code} already states a rung at {hours}h",
                code="policy_tier_exists",
            )
        tier_id = records.insert_register(
            store,
            who,
            "refund_policy_tiers",
            {
                "policy_code": policy.code,
                "min_hours": hours,
                "refund_bp": share,
                "exchange_fee_cents": fee,
            },
            (
                "revenue.policy_tier",
                "refund_policy",
                policy.code,
                f"{hours}h refunds {share}bp, exchange fee {values.format_money(fee)}",
            ),
        )
    row = records.require_row(
        store.fetchone("SELECT * FROM refund_policy_tiers WHERE id = ?", (tier_id,)),
        "refund policy tier",
    )
    return _tier_from_row(row)


def tier_for_hours(tiers: list[PolicyTier], hours_before: int) -> PolicyTier | None:
    """The rung governing ``hours_before`` notice, or None below all.

    The applicable rung is the one with the largest stated minimum
    the notice still reaches -- the same reading the published
    code ladder uses, so a policy and the default never disagree
    about which rung a passenger stands on.
    """
    reached = [tier for tier in tiers if hours_before >= tier.min_hours]
    if not reached:
        return None
    return max(reached, key=lambda tier: tier.min_hours)


def refund_quote(
    store: Store, policy_code: str, *, amount_cents: int, hours_before: int
) -> values.Report:
    """What a policy refunds and charges to exchange, at this notice.

    Below the lowest rung nothing is refunded and the exchange fee
    is the lowest rung's -- the passenger is inside every stated
    window, so the harshest stated terms are the honest quote.
    """
    policy = get_policy(store, policy_code)
    amount = values.int_range(amount_cents, "amount_cents", 0, 10**9)
    hours = values.int_range(hours_before, "hours_before", -8760, MAX_TIER_HOURS)
    tiers = list_tiers(store, policy_code=policy.code)
    if not tiers:
        raise StateError(f"refund policy {policy.code} states no tiers", code="policy_no_tiers")
    tier = tier_for_hours(tiers, hours)
    refund = share_cents(amount, tier.refund_bp) if tier else 0
    fee = (
        tier.exchange_fee_cents
        if tier
        else min(tiers, key=lambda t: t.min_hours).exchange_fee_cents
    )
    return {
        "policy": policy.code,
        "policy_status": policy.status,
        "hours_before": hours,
        "tier_min_hours": tier.min_hours if tier else None,
        "refund_bp": tier.refund_bp if tier else 0,
        **records.money_presentation(
            amount=amount, refund=refund, retained=amount - refund, exchange_fee=fee
        ),
        "partial": policy.status != "active",
    }


def set_policy_status(store: Store, actor: str | None, code: str, target: str) -> RefundPolicy:
    """Activate a stated policy (second person) or retire one.

    Activation refuses an empty ladder and refuses its author: a
    refund promise nobody else read is not a promise. Retiring a
    policy catalogue entries still point at is allowed -- those
    entries stop quoting it and say so -- because blocking
    retirement would keep a bad promise live.
    """
    wanted = values.require_choice(target, LIFECYCLE_STATUSES, field="status")
    with store.mutation(actor) as who:
        policy = get_policy(store, code)
        require_transition(f"refund policy {policy.code}", policy.status, wanted, _LIFECYCLE)
        extra: dict[str, object] = {}
        if wanted == "active":
            if who == policy.created_by:
                raise ConflictError(
                    f"policy {policy.code} was stated by {who}; activation takes a second person",
                    code="segregation_of_duties",
                )
            if not policy.tier_count:
                raise StateError(
                    f"refund policy {policy.code} states no tiers; "
                    "state the ladder before activation",
                    code="policy_no_tiers",
                )
            extra = {"approved_by": who}
        assignments = ", ".join(f"{column} = ?" for column in {"status": wanted, **extra})
        store.execute(
            f"UPDATE refund_policies SET {assignments} WHERE code = ?",  # noqa: S608
            (*{"status": wanted, **extra}.values(), policy.code),
        )
        store.audit(who, f"revenue.policy_{wanted}", "refund_policy", policy.code, policy.name)
    return get_policy(store, code)


@dataclass(frozen=True)
class CatalogueEntry(records.Record):
    code: str
    fare_code: str
    title: str
    channel: str
    travel_class: str
    valid_from: str
    valid_to: str
    advance_min_days: int
    advance_max_days: int
    discount_bp: int
    refund_policy_code: str | None
    status: str
    approved_by: str | None
    created_by: str
    active_rules: int = 0
    open_quotas: int = 0

    def covers(self, travel_day: date) -> bool:
        return self.valid_from <= travel_day.isoformat() <= self.valid_to

    def class_matches(self, travel_class: str) -> bool:
        return self.travel_class in ("any", travel_class)

    def channel_matches(self, channel: str) -> bool:
        return self.channel in ("all", channel)

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "advance_window_days": [self.advance_min_days, self.advance_max_days],
        }


_CATALOGUE_SELECT = (
    "SELECT c.*, (SELECT COUNT(*) FROM pricing_rules r "
    "WHERE r.catalogue_code = c.code AND r.status = 'active') AS active_rules, "
    "(SELECT COUNT(*) FROM advance_quotas q "
    "WHERE q.catalogue_code = c.code AND q.status = 'open') AS open_quotas "
    "FROM fare_catalogue c "
)
_entry_from_row = records.row_factory(CatalogueEntry)

get_entry = records.key_getter(
    _CATALOGUE_SELECT + "WHERE c.code = ?",
    _entry_from_row,
    "catalogue entry",
    prepare=lambda code: values.require_code(str(code), field="catalogue code"),
)

list_entries = records.list_factory(
    _CATALOGUE_SELECT,
    _entry_from_row,
    "c.code",
    (
        *records.choice_filters(
            ("status", "c.status", LIFECYCLE_STATUSES),
            ("channel", "c.channel", CHANNELS),
            ("travel_class", "c.travel_class", CLASS_SCOPES, "class"),
        ),
        records.code_filter("fare_code", "c.fare_code", field="fare code"),
    ),
)


def catalogue_code_or_none(store: Store, code: str | None) -> str | None:
    """An optional catalogue filter, validated when given."""
    return get_entry(store, code).code if code else None


@dataclass(frozen=True)
class CatalogueDraft:
    """A catalogue entry as the revenue desk states it."""

    code: str
    fare_code: str
    title: str
    valid_from: str
    valid_to: str
    channel: str = "all"
    travel_class: str = "any"
    advance_min_days: int = 0
    advance_max_days: int = MAX_ADVANCE_DAYS
    discount_bp: int = 0
    refund_policy_code: str | None = None


def create_entry(store: Store, actor: str | None, draft: CatalogueDraft) -> CatalogueEntry:
    """Draft one catalogue entry over an existing fare product."""
    entry_code = values.require_code(draft.code, field="catalogue code")
    title = values.require_text(draft.title, field="catalogue title", max_length=200)
    channel = values.require_choice(draft.channel, CHANNELS, field="channel")
    scope = values.require_choice(draft.travel_class, CLASS_SCOPES, field="class")
    first = values.parse_date(draft.valid_from, field="valid_from")
    last = values.parse_date(draft.valid_to, field="valid_to")
    if last < first:
        raise ConflictError(
            f"catalogue entry ends {last} before it starts {first}",
            code="catalogue_validity",
        )
    advance_min = values.int_range(draft.advance_min_days, "advance_min_days", 0, MAX_ADVANCE_DAYS)
    advance_max = values.int_range(draft.advance_max_days, "advance_max_days", 0, MAX_ADVANCE_DAYS)
    if advance_max < advance_min:
        raise ConflictError(
            f"advance window {advance_min}-{advance_max} days is empty",
            code="catalogue_advance_window",
        )
    discount = values.int_range(draft.discount_bp, "discount_bp", 0, MAX_DISCOUNT_BP)
    with store.mutation(actor) as who:
        fare = tickets.get_fare(store, draft.fare_code)
        policy = get_policy(store, draft.refund_policy_code) if draft.refund_policy_code else None
        if store.fetchone("SELECT code FROM fare_catalogue WHERE code = ?", (entry_code,)):
            raise ConflictError(
                f"catalogue entry {entry_code} already exists", code="catalogue_exists"
            )
        store.insert_audited(
            who,
            "INSERT INTO fare_catalogue(code, fare_code, title, channel, travel_class, "
            "valid_from, valid_to, advance_min_days, advance_max_days, discount_bp, "
            "refund_policy_code, status, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
            (
                entry_code,
                fare.code,
                title,
                channel,
                scope,
                first.isoformat(),
                last.isoformat(),
                advance_min,
                advance_max,
                discount,
                policy.code if policy else None,
            ),
            (
                "revenue.catalogue_create",
                "fare_catalogue",
                entry_code,
                f"{fare.code} via {channel} {first}..{last} at -{discount}bp",
            ),
        )
    return get_entry(store, entry_code)


def set_entry_status(
    store: Store, actor: str | None, code: str, target: str, *, on_date: str | None = None
) -> CatalogueEntry:
    """Activate a catalogue entry (second person) or retire it.

    Activation refuses its author, an entry whose validity has
    already ended, and an entry pointing at a refund policy that
    is not itself active -- selling against a draft promise is how
    refund disputes start.
    """
    wanted = values.require_choice(target, LIFECYCLE_STATUSES, field="status")
    judged = values.date_or_today(on_date, field="on")
    with store.mutation(actor) as who:
        entry = get_entry(store, code)
        require_transition(f"catalogue entry {entry.code}", entry.status, wanted, _LIFECYCLE)
        extra: dict[str, object] = {}
        if wanted == "active":
            if who == entry.created_by:
                raise ConflictError(
                    f"catalogue entry {entry.code} was drafted by {who}; "
                    "activation takes a second person",
                    code="segregation_of_duties",
                )
            if entry.valid_to < judged.isoformat():
                raise StateError(
                    f"catalogue entry {entry.code} ended {entry.valid_to}; "
                    "an expired offer cannot go on sale",
                    code="catalogue_expired",
                )
            if entry.refund_policy_code:
                policy = get_policy(store, entry.refund_policy_code)
                if policy.status != "active":
                    raise StateError(
                        f"refund policy {policy.code} is {policy.status}; "
                        "activate the promise before selling against it",
                        code="policy_not_active",
                    )
            extra = {"approved_by": who}
        columns = {"status": wanted, **extra}
        assignments = ", ".join(f"{column} = ?" for column in columns)
        store.execute(
            f"UPDATE fare_catalogue SET {assignments} WHERE code = ?",  # noqa: S608
            (*columns.values(), entry.code),
        )
        store.audit(who, f"revenue.catalogue_{wanted}", "fare_catalogue", entry.code, entry.title)
    return get_entry(store, code)


def eligibility_reasons(
    entry: CatalogueEntry,
    *,
    travel_day: date,
    purchase_day: date,
    travel_class: str,
    channel: str,
) -> list[str]:
    """Why an entry does not cover this purchase; empty when it does.

    Every refusal is named, not just the first, so a booking desk
    answering "why not the advance fare" gets the whole answer --
    wrong channel, outside validity and bought too late are three
    different conversations.
    """
    reasons: list[str] = []
    if entry.status != "active":
        reasons.append(f"catalogue entry is {entry.status}, not on sale")
    if not entry.covers(travel_day):
        reasons.append(
            f"travel {travel_day} sits outside validity {entry.valid_from}..{entry.valid_to}"
        )
    if not entry.class_matches(travel_class):
        reasons.append(f"entry sells {entry.travel_class} class, not {travel_class}")
    if not entry.channel_matches(channel):
        reasons.append(f"entry sells via {entry.channel}, not {channel}")
    notice_days = (travel_day - purchase_day).days
    if notice_days < entry.advance_min_days:
        reasons.append(
            f"bought {notice_days} days ahead; entry needs {entry.advance_min_days}+ days of notice"
        )
    if notice_days > entry.advance_max_days:
        reasons.append(
            f"bought {notice_days} days ahead; entry opens "
            f"{entry.advance_max_days} days before travel"
        )
    return reasons


def entry_detail(store: Store, code: str) -> values.Report:
    """One catalogue entry whole: fare, policy ladder, rules, quotas."""
    entry = get_entry(store, code)
    fare = tickets.get_fare(store, entry.fare_code)
    tiers = (
        list_tiers(store, policy_code=entry.refund_policy_code) if entry.refund_policy_code else []
    )
    return {
        **entry.to_dict(),
        "fare_name": fare.name,
        "fare_refundable": fare.refundable,
        "refund_tiers": [tier.to_dict() for tier in tiers],
        "partial": entry.status != "active",
    }

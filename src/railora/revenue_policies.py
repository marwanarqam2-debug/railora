"""Refund/exchange policies and the shared revenue arithmetic.

Split from :mod:`railora.revenue`: a refund policy is a named
set of hour tiers -- at least this many hours before departure,
refund this share, charge this exchange fee -- stated by the
operator, activated by a second person, and pointed at by the
catalogue entries it governs. Tiers may only be added while the
policy is draft; an active policy is a promise passengers bought
against, so changing it means stating a new one. The bare fare
product keeps the published code ladder in
:mod:`railora.ticket_changes`; a policy is how a managed product
refunds differently, on purpose and on the record.

The basis-point arithmetic and the channel/class/lifecycle
vocabulary live here because policies state them first and the
catalogue, pricing and boards all read them from one home.
Money is integer USD cents and every share integer basis points.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import observability, records, values
from railora.errors import ConflictError, StateError, Transitions
from railora.records import insert_register, money_fields, store_filter
from railora.store import Store

CHANNELS = ("station", "online", "mobile", "corporate", "agent", "all")
CLASS_SCOPES = ("any", "standard", "first")
LIFECYCLE_STATUSES = ("draft", "active", "retired")
MAX_DISCOUNT_BP = 9000
MAX_ADVANCE_DAYS = 365
MAX_TIER_HOURS = 8760

LIFECYCLE: Transitions = {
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


def create_policy(
    store: Store, actor: str | None, code: str, *, name: str
) -> RefundPolicy:
    """Open a draft refund policy; tiers follow, then activation."""
    policy_code = values.require_code(code, field="policy code")
    heading = values.require_text(name, field="policy name", max_length=200)
    with store.mutation(actor) as who:
        if store.fetchone(
            "SELECT code FROM refund_policies WHERE code = ?", (policy_code,)
        ):
            raise ConflictError(
                f"refund policy {policy_code} already exists", code="policy_exists"
            )
        insert_register(
            store,
            who,
            "refund_policies",
            ("revenue.policy_create", "refund_policy", policy_code, heading),
            code=policy_code,
            name=heading,
            status="draft",
        )
    observability.log_mutation(
        "revenue.policy_created", "refund_policy", policy_code, actor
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
    (store_filter("policy_code", "policy_code", policy_code_or_none),),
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
        tier_id = insert_register(
            store,
            who,
            "refund_policy_tiers",
            (
                "revenue.policy_tier",
                "refund_policy",
                policy.code,
                f"{hours}h refunds {share}bp, exchange fee {values.format_money(fee)}",
            ),
            policy_code=policy.code,
            min_hours=hours,
            refund_bp=share,
            exchange_fee_cents=fee,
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
        raise StateError(
            f"refund policy {policy.code} states no tiers", code="policy_no_tiers"
        )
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
        **money_fields(
            amount=amount, refund=refund, retained=amount - refund, exchange_fee=fee
        ),
        "partial": policy.status != "active",
    }


def set_policy_status(
    store: Store, actor: str | None, code: str, target: str
) -> RefundPolicy:
    """Activate a stated policy (second person) or retire one.

    Activation refuses an empty ladder and refuses its author: a
    refund promise nobody else read is not a promise. Retiring a
    policy catalogue entries still point at is allowed -- those
    entries stop quoting it and say so -- because blocking
    retirement would keep a bad promise live.
    """

    def guard(who: str, policy: RefundPolicy, wanted: str) -> None:
        if wanted != "active":
            return
        if who == policy.created_by:
            raise ConflictError(
                f"policy {policy.code} was stated by {who}; activation takes a second person",
                code="segregation_of_duties",
            )
        if not policy.tier_count:
            raise StateError(
                f"refund policy {policy.code} states no tiers; state the ladder before activation",
                code="policy_no_tiers",
            )

    refund_policy_spec = records.TransitionSpec.code(
        LIFECYCLE_STATUSES,
        LIFECYCLE,
        "refund_policies",
        "refund policy",
        "revenue.policy",
    )
    return refund_policy_spec.move_code(
        store,
        actor,
        target,
        lambda: get_policy(store, code),
        lambda policy, _w: policy.name,
        guard,
        lambda who, _p, w: {"approved_by": who} if w == "active" else {},
    )

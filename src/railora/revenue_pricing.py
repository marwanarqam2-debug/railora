"""Dynamic pricing rules and the managed quote engine.

A pricing rule adjusts one catalogue entry's price when its
condition holds. The threshold column means what the kind measures,
stated once here and in the handbook so a rule can be read back
exactly as it fires:

* ``demand`` and ``peak`` -- load factor floor, in basis points of
  capacity sold; ``peak`` also needs a peak departure hour.
* ``offpeak`` -- load factor ceiling: the discount holds only while
  the train is emptier than the threshold.
* ``advance`` -- minimum days of notice, stated in hundredths
  (2100 is twenty-one days), the same integer column doing honest
  work rather than a second column most kinds would leave empty.
* ``group`` -- minimum party size, likewise in hundredths.
* ``weekend``, ``corporate`` and ``loyalty`` -- the calendar, the
  channel and the member flag decide; the threshold is zero.

Rules apply in priority order, compounding, after the catalogue
discount, and the final price is held between a floor and a ceiling
share of the undiscounted leg price: dynamic pricing may answer
demand, it may not give the seat away or triple it by accident.
Load factor is judged live -- live tickets over stated inventory
capacity, else over formation seats -- so a quote and the inventory
board never disagree about how full the train is. A quote that
cannot judge load says so (``partial``) and demand rules simply do
not fire, rather than inventing a fullness figure.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, revenue, stock, tickets, timetable, values
from railora.errors import ConflictError, Transitions
from railora.records import choice_filters, insert_register, money_fields, store_filter
from railora.store import Store

RULE_KINDS = (
    "demand",
    "advance",
    "peak",
    "offpeak",
    "weekend",
    "group",
    "corporate",
    "loyalty",
)
RULE_STATUSES = revenue.LIFECYCLE_STATUSES
PEAK_HOURS = (7, 8, 16, 17, 18)
PRICE_FLOOR_BP = 500
PRICE_CEILING_BP = 30000
MAX_ADJUSTMENT_BP = 20000
MIN_ADJUSTMENT_BP = -9000

_RULE_TRANSITIONS: Transitions = {
    "draft": ("active", "retired"),
    "active": ("retired",),
    "retired": (),
}


@dataclass(frozen=True)
class PricingRule(records.ReferencedRecord):
    id: int
    reference: str
    catalogue_code: str
    name: str
    kind: str
    threshold_bp: int
    adjustment_bp: int
    priority: int
    status: str
    created_by: str

    @property
    def threshold_reading(self) -> str:
        """The threshold in the units its kind actually measures."""
        if self.kind == "advance":
            return f"{self.threshold_bp // 100}+ days of notice"
        if self.kind == "group":
            return f"party of {self.threshold_bp // 100}+"
        if self.kind in ("demand", "peak"):
            return f"load at least {self.threshold_bp}bp"
        if self.kind == "offpeak":
            return f"load below {self.threshold_bp}bp"
        return "no threshold"

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "threshold_reading": self.threshold_reading,
        }


_rule_from_row = records.row_factory(PricingRule)

get_rule = records.reference_getter(
    "SELECT * FROM pricing_rules WHERE reference = ?", _rule_from_row, "pricing rule"
)

list_rules = records.list_factory(
    "SELECT * FROM pricing_rules ",
    _rule_from_row,
    "catalogue_code, priority, reference",
    (
        store_filter(
            "catalogue_code", "catalogue_code", revenue.catalogue_code_or_none
        ),
        *choice_filters(
            ("status", "status", RULE_STATUSES),
            ("kind", "kind", RULE_KINDS),
        ),
    ),
)


@dataclass(frozen=True)
class RuleDraft:
    """A pricing rule as the revenue desk states it."""

    catalogue_code: str
    name: str
    kind: str
    adjustment_bp: int
    priority: int
    threshold_bp: int = 0


def _validate_threshold(kind: str, threshold_bp: int) -> int:
    threshold = values.int_range(threshold_bp, "threshold_bp", 0, 10000)
    if kind in ("demand", "peak", "offpeak") and threshold == 0:
        raise ConflictError(
            f"a {kind} rule needs a load threshold above zero",
            code="rule_threshold",
        )
    if kind == "advance" and not 100 <= threshold <= 36500 // 4:
        raise ConflictError(
            "an advance rule states notice in hundredths of a day, "
            "100 (one day) to 9125 (ninety-one days)",
            code="rule_threshold",
        )
    if kind == "group" and not 200 <= threshold <= 10000:
        raise ConflictError(
            "a group rule states party size in hundredths, 200 (two) to 10000",
            code="rule_threshold",
        )
    if kind in ("weekend", "corporate", "loyalty") and threshold:
        raise ConflictError(
            f"a {kind} rule carries no threshold; state zero",
            code="rule_threshold",
        )
    return threshold


def create_rule(store: Store, actor: str | None, draft: RuleDraft) -> PricingRule:
    """Draft one pricing rule on a catalogue entry."""
    name = values.require_text(draft.name, field="rule name", max_length=200)
    kind = values.require_choice(draft.kind, RULE_KINDS, field="kind")
    adjustment = values.int_range(
        draft.adjustment_bp, "adjustment_bp", MIN_ADJUSTMENT_BP, MAX_ADJUSTMENT_BP
    )
    if adjustment == 0:
        raise ConflictError(
            "a pricing rule that adjusts by zero is not a rule",
            code="rule_adjustment_zero",
        )
    priority = values.int_range(draft.priority, "priority", 1, 999)
    threshold = _validate_threshold(kind, draft.threshold_bp)
    with store.mutation(actor) as who:
        entry = revenue.get_entry(store, draft.catalogue_code)
        if entry.status == "retired":
            raise ConflictError(
                f"catalogue entry {entry.code} is retired; rules cannot join it",
                code="catalogue_retired",
            )
        reference = records.new_reference(store, "pricing_rules", "PRC")
        insert_register(
            store,
            who,
            "pricing_rules",
            (
                "revenue.rule_create",
                "pricing_rule",
                reference,
                f"{kind} {adjustment:+}bp at priority {priority} on {entry.code}",
            ),
            reference,
            catalogue_code=entry.code,
            name=name,
            kind=kind,
            threshold_bp=threshold,
            adjustment_bp=adjustment,
            priority=priority,
            status="draft",
        )
    return get_rule(store, reference)


def set_rule_status(
    store: Store, actor: str | None, reference: str, target: str
) -> PricingRule:
    """Activate a rule (second person, unique live priority) or retire it.

    Two live rules at one priority would make the compounding order
    a coin toss, so activation refuses a priority another active
    rule on the same entry already holds.
    """
    wanted = values.require_choice(target, RULE_STATUSES, field="status")
    spec = records.TransitionSpec(
        statuses=RULE_STATUSES,
        transitions=_RULE_TRANSITIONS,
        table="pricing_rules",
        label="pricing rule",
        action_prefix="revenue.rule",
        entity="pricing_rule",
    )

    def guard(who: str, rule: PricingRule, wanted_status: str) -> None:
        if wanted_status != "active":
            return
        if who == rule.created_by:
            raise ConflictError(
                f"pricing rule {rule.reference} was drafted by {who}; "
                "activation takes a second person",
                code="segregation_of_duties",
            )
        clash = store.fetchone(
            "SELECT reference FROM pricing_rules WHERE catalogue_code = ? "
            "AND status = 'active' AND priority = ? AND reference <> ?",
            (rule.catalogue_code, rule.priority, rule.reference),
        )
        if clash:
            raise ConflictError(
                f"priority {rule.priority} on {rule.catalogue_code} is already "
                f"held by active rule {clash['reference']}",
                code="rule_priority_taken",
            )

    return spec.move(
        store,
        actor,
        wanted,
        lambda: get_rule(store, reference),
        lambda rule, _wanted: (
            f"{rule.kind} {rule.adjustment_bp:+}bp on {rule.catalogue_code}"
        ),
        guard=guard,
    )


@dataclass(frozen=True)
class QuoteRequest:
    """One managed quote as the booking desk asks it."""

    catalogue_code: str
    origin: str
    destination: str
    travel_date: str
    purchase_date: str
    travel_class: str = "standard"
    channel: str = "online"
    party_size: int = 1
    loyalty_member: bool = False
    service_code: str | None = None
    load_bp: int | None = None
    departure_hour: int | None = None


def load_factor_bp(
    store: Store, service_code: str, service_date: str, travel_class: str
) -> int | None:
    """Live load in basis points of capacity, or None when unjudged.

    Stated seat inventory is the capacity when it exists -- it may
    deliberately differ from the formation -- else formation seats.
    Sold and used tickets are the load; a refunded ticket frees its
    seat in the figure exactly as it does in inventory.
    """
    service = timetable.get_service(store, service_code, service_date)
    sold = store.scalar_int(
        "SELECT COUNT(*) AS n FROM tickets WHERE service_id = ? "
        "AND travel_class = ? AND status IN ('sold', 'used')",
        (service.id, travel_class),
        "n",
    )
    row = store.fetchone(
        "SELECT capacity FROM seat_inventory WHERE service_code = ? "
        "AND service_date = ? AND travel_class = ?",
        (service.code, service.service_date, travel_class),
    )
    capacity = int(row["capacity"]) if row else stock.formation_seats(store, service)
    if capacity <= 0:
        return None
    return sold * 10000 // capacity


def rule_fires(
    rule: PricingRule,
    *,
    load_bp: int | None,
    notice_days: int,
    travel_day: date,
    channel: str,
    party_size: int,
    loyalty_member: bool,
    departure_hour: int | None,
) -> bool:
    """Whether one rule's condition holds for this quote."""
    if rule.kind == "demand":
        return load_bp is not None and load_bp >= rule.threshold_bp
    if rule.kind == "peak":
        return (
            load_bp is not None
            and load_bp >= rule.threshold_bp
            and departure_hour in PEAK_HOURS
        )
    if rule.kind == "offpeak":
        return load_bp is not None and load_bp < rule.threshold_bp
    if rule.kind == "advance":
        return notice_days * 100 >= rule.threshold_bp
    if rule.kind == "weekend":
        return travel_day.weekday() >= 5
    if rule.kind == "group":
        return party_size * 100 >= rule.threshold_bp
    if rule.kind == "corporate":
        return channel == "corporate"
    return loyalty_member


def managed_quote(store: Store, request: QuoteRequest) -> values.Report:
    """Price one leg through catalogue discount and live pricing rules.

    The answer states every step -- leg price, catalogue discount,
    each rule that fired with the running price after it, and any
    floor or ceiling that bound the result -- because a dynamic
    price nobody can reproduce is a complaint waiting to happen.
    An entry that does not cover the purchase refuses with every
    eligibility reason named.
    """
    entry = revenue.get_entry(store, request.catalogue_code)
    travel_day = values.parse_date(request.travel_date, field="travel_date")
    purchase_day = values.parse_date(request.purchase_date, field="purchase_date")
    travel_class = values.require_choice(
        request.travel_class, tickets.TRAVEL_CLASSES, field="class"
    )
    channel = values.require_choice(request.channel, revenue.CHANNELS, field="channel")
    party = values.int_range(request.party_size, "party_size", 1, 500)
    reasons = revenue.eligibility_reasons(
        entry,
        travel_day=travel_day,
        purchase_day=purchase_day,
        travel_class=travel_class,
        channel=channel,
    )
    if reasons:
        raise ConflictError(
            f"catalogue entry {entry.code} does not cover this purchase: "
            + "; ".join(reasons),
            code="catalogue_ineligible",
        )
    fare = tickets.get_fare(store, entry.fare_code)
    start = network.get_station(store, request.origin)
    end = network.get_station(store, request.destination)
    values.require_distinct_stations(start.code, end.code)
    zones, leg_price = tickets.leg_price_cents(fare, start, end, travel_class)
    load_bp = request.load_bp
    if load_bp is None and request.service_code:
        load_bp = load_factor_bp(
            store, request.service_code, travel_day.isoformat(), travel_class
        )
    if load_bp is not None:
        load_bp = values.int_range(load_bp, "load_bp", 0, 20000)
    notice_days = (travel_day - purchase_day).days
    price = revenue.adjusted_cents(leg_price, -entry.discount_bp)
    steps: list[values.Report] = [
        {
            "step": "catalogue_discount",
            "adjustment_bp": -entry.discount_bp,
            **money_fields(price_after=price),
        }
    ]
    fired: list[str] = []
    for rule in list_rules(store, catalogue_code=entry.code, status="active"):
        if not rule_fires(
            rule,
            load_bp=load_bp,
            notice_days=notice_days,
            travel_day=travel_day,
            channel=channel,
            party_size=party,
            loyalty_member=request.loyalty_member,
            departure_hour=request.departure_hour,
        ):
            continue
        price = revenue.adjusted_cents(price, rule.adjustment_bp)
        fired.append(rule.reference)
        steps.append(
            {
                "step": rule.reference,
                "kind": rule.kind,
                "name": rule.name,
                "adjustment_bp": rule.adjustment_bp,
                **money_fields(price_after=price),
            }
        )
    floor = revenue.share_cents(leg_price, PRICE_FLOOR_BP)
    ceiling = revenue.share_cents(leg_price, PRICE_CEILING_BP)
    bound = None
    if price < floor:
        price, bound = floor, "floor"
    if price > ceiling:
        price, bound = ceiling, "ceiling"
    return {
        "catalogue": entry.code,
        "fare": fare.code,
        "origin": start.code,
        "destination": end.code,
        "zones": zones,
        "class": travel_class,
        "channel": channel,
        "travel_date": travel_day.isoformat(),
        "purchase_date": purchase_day.isoformat(),
        "notice_days": notice_days,
        "party_size": party,
        "load_bp": load_bp,
        "rules_fired": fired,
        "steps": steps,
        "bound_applied": bound,
        **money_fields(leg_price=leg_price, price=price, party_total=price * party),
        "partial": load_bp is None,
    }


def recommended_adjustment_bp(load_bp: int, notice_days: int) -> int:
    """The yield desk's standing advice for one load and notice.

    Full trains bought late earn a surcharge, empty trains bought
    early earn a discount, and the middle is left alone. The bands
    are advice for stating rules, never applied silently: a price
    moves only when an approved rule says so.
    """
    load = values.int_range(load_bp, "load_bp", 0, 20000)
    notice = values.int_range(notice_days, "notice_days", 0, 365)
    if load >= 9000:
        return 2500 if notice < 7 else 1500
    if load >= 7500:
        return 1200 if notice < 14 else 600
    if load >= 5000:
        return 0
    if load >= 3000:
        return -800 if notice >= 14 else -400
    return -1800 if notice >= 21 else -1000


def price_ladder(
    store: Store,
    catalogue_code: str,
    *,
    origin: str,
    destination: str,
    travel_date: str,
) -> values.Report:
    """What the entry would charge as the train fills, step by step.

    The same managed quote at stated load factors, bought today for
    the travel date, so the revenue desk can see the whole curve a
    rule set draws before passengers meet it.
    """
    travel_day = values.parse_date(travel_date, field="travel_date")
    entry = revenue.get_entry(store, catalogue_code)
    purchase_day = travel_day - timedelta(days=entry.advance_min_days)
    rungs: list[values.Report] = []
    for load_bp in (0, 2500, 5000, 7000, 8500, 9500, 10000):
        quote = managed_quote(
            store,
            QuoteRequest(
                catalogue_code=catalogue_code,
                origin=origin,
                destination=destination,
                travel_date=travel_day.isoformat(),
                purchase_date=purchase_day.isoformat(),
                load_bp=load_bp,
                departure_hour=8,
            ),
        )
        rungs.append(
            {
                "load_bp": load_bp,
                "price_cents": quote["price_cents"],
                "price": quote["price"],
                "rules_fired": quote["rules_fired"],
                "recommended_adjustment_bp": recommended_adjustment_bp(load_bp, 0),
            }
        )
    prices = [int(str(rung["price_cents"])) for rung in rungs]
    return {
        "catalogue": entry.code,
        "purchase_date": purchase_day.isoformat(),
        "origin": origin.strip().upper(),
        "destination": destination.strip().upper(),
        "travel_date": travel_day.isoformat(),
        "rungs": rungs,
        "monotonic": prices == sorted(prices),
        "partial": prices != sorted(prices),
    }

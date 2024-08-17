"""Fare catalogue: how a fare product is actually offered.

Split from :mod:`railora.revenue`: a catalogue entry offers one
fare product through one channel, in one class scope, inside a
validity window, bought a stated number of days ahead, at a
stated discount. Entries are drafted, activated by a second
person and retired rather than deleted, so a quota, a pricing
rule or a sold ticket's story can always name the offer it came
from. Eligibility answers every refusal by name, not just the
first, so a booking desk answering "why not the advance fare"
gets the whole answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import observability, records, tickets, values
from railora.errors import ConflictError, StateError
from railora.records import choice_filters, insert_register
from railora.revenue_policies import (
    CHANNELS,
    CLASS_SCOPES,
    LIFECYCLE,
    LIFECYCLE_STATUSES,
    MAX_ADVANCE_DAYS,
    MAX_DISCOUNT_BP,
    get_policy,
)
from railora.store import Store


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
        *choice_filters(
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


def create_entry(
    store: Store, actor: str | None, draft: CatalogueDraft
) -> CatalogueEntry:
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
    advance_min = values.int_range(
        draft.advance_min_days, "advance_min_days", 0, MAX_ADVANCE_DAYS
    )
    advance_max = values.int_range(
        draft.advance_max_days, "advance_max_days", 0, MAX_ADVANCE_DAYS
    )
    if advance_max < advance_min:
        raise ConflictError(
            f"advance window {advance_min}-{advance_max} days is empty",
            code="catalogue_advance_window",
        )
    discount = values.int_range(draft.discount_bp, "discount_bp", 0, MAX_DISCOUNT_BP)
    with store.mutation(actor) as who:
        fare = tickets.get_fare(store, draft.fare_code)
        policy = (
            get_policy(store, draft.refund_policy_code)
            if draft.refund_policy_code
            else None
        )
        if store.fetchone(
            "SELECT code FROM fare_catalogue WHERE code = ?", (entry_code,)
        ):
            raise ConflictError(
                f"catalogue entry {entry_code} already exists", code="catalogue_exists"
            )
        insert_register(
            store,
            who,
            "fare_catalogue",
            (
                "revenue.catalogue_create",
                "fare_catalogue",
                entry_code,
                f"{fare.code} via {channel} {first}..{last} at -{discount}bp",
            ),
            code=entry_code,
            fare_code=fare.code,
            title=title,
            channel=channel,
            travel_class=scope,
            valid_from=first.isoformat(),
            valid_to=last.isoformat(),
            advance_min_days=advance_min,
            advance_max_days=advance_max,
            discount_bp=discount,
            refund_policy_code=policy.code if policy else None,
            status="draft",
        )
    observability.log_mutation(
        "revenue.catalogue_created", "fare_catalogue", entry_code, actor
    )
    return get_entry(store, entry_code)


def set_entry_status(
    store: Store,
    actor: str | None,
    code: str,
    target: str,
    *,
    on_date: str | None = None,
) -> CatalogueEntry:
    """Activate a catalogue entry (second person) or retire it.

    Activation refuses its author, an entry whose validity has
    already ended, and an entry pointing at a refund policy that
    is not itself active -- selling against a draft promise is how
    refund disputes start.
    """
    judged = values.date_or_today(on_date, field="on")

    def guard(who: str, entry: CatalogueEntry, wanted: str) -> None:
        if wanted != "active":
            return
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

    fare_catalogue_spec = records.TransitionSpec.code(
        LIFECYCLE_STATUSES,
        LIFECYCLE,
        "fare_catalogue",
        "catalogue entry",
        "revenue.catalogue",
    )
    return fare_catalogue_spec.move_code(
        store,
        actor,
        target,
        lambda: get_entry(store, code),
        lambda entry, _w: entry.title,
        guard,
        lambda who, _e, w: {"approved_by": who} if w == "active" else {},
    )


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

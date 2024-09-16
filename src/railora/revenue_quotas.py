"""Advance-purchase quotas: cheap seats, capped on purpose.

Seat inventory nests fare buckets so cheap seats cannot eat the
seats protected for late full-fare demand. A quota is the same idea
stated from the catalogue side: at most this many seats on one
service and class may be sold under one catalogue entry, however
much inventory remains. It is how an advance fare stays an advance
fare instead of quietly becoming the fare everyone paid.

Sold is derived, never counted into a column: live tickets on the
entry's fare product, service, date and class. Tickets do not name
the catalogue entry they were bought under -- the fare product is
the join the registers honestly support -- so a quota caps sales of
that fare on that service, and the board says so rather than
pretending to a precision the ticket register does not hold. A
refund hands its quota seat back in the same instant it frees the
inventory seat, because both figures read the same live tickets.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import records, revenue, tickets, timetable, values
from railora.errors import ConflictError, StateError, Transitions
from railora.store import Store

QUOTA_STATUSES = ("open", "closed")
MAX_QUOTA_SEATS = 10000

_QUOTA_TRANSITIONS: Transitions = {
    "open": ("closed",),
    "closed": ("open",),
}

_SOLD_SQL = (
    "(SELECT COUNT(*) FROM tickets t JOIN services s ON s.id = t.service_id "
    "JOIN fare_products f ON f.id = t.fare_id "
    "JOIN fare_catalogue c ON c.fare_code = f.code "
    "WHERE c.code = q.catalogue_code AND s.code = q.service_code "
    "AND s.service_date = q.service_date AND t.travel_class = q.travel_class "
    "AND t.status IN ('sold', 'used'))"
)


@dataclass(frozen=True)
class AdvanceQuota(records.ReferencedRecord):
    id: int
    reference: str
    catalogue_code: str
    service_code: str
    service_date: str
    travel_class: str
    quota_seats: int
    status: str
    created_by: str
    sold: int = 0

    @property
    def remaining(self) -> int:
        return max(self.quota_seats - self.sold, 0)

    @property
    def exhausted(self) -> bool:
        return self.sold >= self.quota_seats

    @property
    def utilisation_bp(self) -> int | None:
        if not self.quota_seats:
            return None
        return self.sold * 10000 // self.quota_seats

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            "remaining": self.remaining,
            "exhausted": self.exhausted,
            "utilisation_bp": self.utilisation_bp,
        }


# The sold subquery is a literal above; no caller input reaches the SQL.
_QUOTA_SELECT = f"SELECT q.*, {_SOLD_SQL} AS sold FROM advance_quotas q "  # noqa: S608
_quota_from_row = records.row_factory(AdvanceQuota)

get_quota = records.reference_getter(
    _QUOTA_SELECT + "WHERE q.reference = ?", _quota_from_row, "advance quota"
)

list_quotas = records.list_factory(
    _QUOTA_SELECT,
    _quota_from_row,
    "q.service_date, q.service_code, q.catalogue_code",
    (
        records.store_filter("catalogue_code", "q.catalogue_code", revenue.catalogue_code_or_none),
        records.code_filter("service_code", "q.service_code", field="service code"),
        records.date_filter("service_date", "q.service_date", field="service_date"),
        *records.choice_filters(
            ("status", "q.status", QUOTA_STATUSES),
            ("travel_class", "q.travel_class", tickets.TRAVEL_CLASSES, "class"),
        ),
    ),
)


@dataclass(frozen=True)
class QuotaDraft:
    """An advance quota as the revenue desk states it."""

    catalogue_code: str
    service_code: str
    service_date: str
    quota_seats: int
    travel_class: str = "standard"


def create_quota(store: Store, actor: str | None, draft: QuotaDraft) -> AdvanceQuota:
    """Cap one entry's seats on one service and class.

    The service must exist and carry passengers, the entry must not
    be retired, and one entry holds one quota per service and class:
    restating the cap is closing and reopening, not a second row
    arguing with the first.
    """
    seats = values.int_range(draft.quota_seats, "quota_seats", 0, MAX_QUOTA_SEATS)
    travel_class = values.require_choice(draft.travel_class, tickets.TRAVEL_CLASSES, field="class")
    with store.mutation(actor) as who:
        entry = revenue.get_entry(store, draft.catalogue_code)
        if entry.status == "retired":
            raise ConflictError(
                f"catalogue entry {entry.code} is retired; quotas cannot join it",
                code="catalogue_retired",
            )
        if not entry.class_matches(travel_class):
            raise ConflictError(
                f"catalogue entry {entry.code} sells {entry.travel_class} class; "
                f"a {travel_class} quota would cap nothing",
                code="quota_class_mismatch",
            )
        service = timetable.get_service(store, draft.service_code, draft.service_date)
        if service.kind != "passenger":
            raise StateError(
                f"service {service.code} is a {service.kind} service; no quota",
                code="quota_not_passenger",
            )
        if not entry.covers(values.parse_date(service.service_date, field="service_date")):
            raise ConflictError(
                f"service {service.ref} travels outside entry {entry.code} "
                f"validity {entry.valid_from}..{entry.valid_to}",
                code="quota_outside_validity",
            )
        existing = store.fetchone(
            "SELECT reference FROM advance_quotas WHERE catalogue_code = ? "
            "AND service_code = ? AND service_date = ? AND travel_class = ?",
            (entry.code, service.code, service.service_date, travel_class),
        )
        if existing:
            raise ConflictError(
                f"entry {entry.code} already holds quota {existing['reference']} "
                f"on {service.ref} {travel_class}",
                code="quota_exists",
            )
        reference = records.new_reference(store, "advance_quotas", "QUO")
        records.insert_register(
            store,
            who,
            "advance_quotas",
            {
                "reference": reference,
                "catalogue_code": entry.code,
                "service_code": service.code,
                "service_date": service.service_date,
                "travel_class": travel_class,
                "quota_seats": seats,
                "status": "open",
            },
            (
                "revenue.quota_create",
                "advance_quota",
                reference,
                f"{entry.code} capped at {seats} {travel_class} seats on {service.ref}",
            ),
        )
    return get_quota(store, reference)


def set_quota_status(store: Store, actor: str | None, reference: str, target: str) -> AdvanceQuota:
    """Close a quota to further managed sales, or reopen it."""
    spec = records.TransitionSpec(
        statuses=QUOTA_STATUSES,
        transitions=_QUOTA_TRANSITIONS,
        table="advance_quotas",
        label="advance quota",
        action_prefix="revenue.quota",
        entity="advance_quota",
    )
    return spec.move(
        store,
        actor,
        target,
        lambda: get_quota(store, reference),
        lambda quota, _wanted: (
            f"{quota.catalogue_code} {quota.sold}/{quota.quota_seats} on "
            f"{quota.service_code} {quota.service_date}"
        ),
    )


def check_quota(
    store: Store,
    catalogue_code: str,
    service_code: str,
    service_date: str,
    *,
    travel_class: str = "standard",
    seats: int = 1,
) -> values.Report:
    """Judge whether a managed sale fits inside its quota.

    No quota stated is an answer, not an error: the entry sells
    uncapped and the report says ``capped: false``. A closed or
    exhausted quota refuses with the figures, so the booking desk
    can offer the next fare instead of guessing.
    """
    wanted_seats = values.int_range(seats, "seats", 1, 500)
    chosen = values.require_choice(travel_class, tickets.TRAVEL_CLASSES, field="class")
    entry = revenue.get_entry(store, catalogue_code)
    service = timetable.get_service(store, service_code, service_date)
    matches = [
        quota
        for quota in list_quotas(store, catalogue_code=entry.code)
        if quota.service_code == service.code
        and quota.service_date == service.service_date
        and quota.travel_class == chosen
    ]
    if not matches:
        return {
            "catalogue": entry.code,
            **service.identity_fields(),
            "class": chosen,
            "capped": False,
            "allowed": True,
            "partial": False,
        }
    quota = matches[0]
    allowed = quota.status == "open" and quota.remaining >= wanted_seats
    return {
        "catalogue": entry.code,
        **service.identity_fields(),
        "class": chosen,
        "capped": True,
        "quota": quota.reference,
        "quota_status": quota.status,
        "quota_seats": quota.quota_seats,
        "sold": quota.sold,
        "remaining": quota.remaining,
        "requested": wanted_seats,
        "allowed": allowed,
        "partial": not allowed,
    }


def require_quota(
    store: Store,
    catalogue_code: str,
    service_code: str,
    service_date: str,
    *,
    travel_class: str = "standard",
    seats: int = 1,
) -> values.Report:
    """``check_quota`` as a gate: refuse the sale the quota forbids."""
    verdict = check_quota(
        store,
        catalogue_code,
        service_code,
        service_date,
        travel_class=travel_class,
        seats=seats,
    )
    if not verdict["allowed"]:
        raise ConflictError(
            f"advance quota {verdict['quota']} on {service_code} {service_date} "
            f"is {verdict['quota_status']} with {verdict['remaining']} of "
            f"{verdict['quota_seats']} seats remaining",
            code="quota_exhausted",
        )
    return verdict

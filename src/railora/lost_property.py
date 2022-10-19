"""Lost property: found items, claims, return and disposal.

Every found item is registered where and when it was found, with a
description detailed enough for a claimant to prove ownership but
never published verbatim. A claim records what the claimant says the
item is; staff compare and either approve the return (recording who
collected it and what identification they showed) or reject the claim
with a reason, leaving the item available for its real owner. Items
unclaimed after the retention period may be disposed of or donated,
never before, and valuables need a second person for disposal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import network, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

ITEM_CATEGORIES = (
    "bag",
    "clothing",
    "electronics",
    "documents",
    "keys",
    "umbrella",
    "jewellery",
    "other",
)
RETENTION_DAYS = 90
VALUABLE_CENTS = 10000


@dataclass(frozen=True)
class FoundItem(records.Record):
    id: int
    reference: str
    category: str
    description: str
    found_at_station: str
    found_on: str
    service_code: str | None
    estimated_value_cents: int
    status: str
    registered_by: str
    claimed_by: str | None = None
    claim_proof: str | None = None
    returned_on: str | None = None
    identification: str | None = None
    disposed_on: str | None = None
    disposal_method: str | None = None

    @property
    def retention_until(self) -> str:
        found = date.fromisoformat(self.found_on)
        return (found + timedelta(days=RETENTION_DAYS)).isoformat()

    def presentation_extra(self) -> dict[str, object]:
        return {
            "retention_until": self.retention_until,
            "estimated_value": values.format_money(self.estimated_value_cents),
        }


_item_from_row = records.row_factory(FoundItem)
_ITEM_SELECT = (
    "SELECT id, reference, category, description, found_at_station, found_on, "
    "service_code, estimated_value_cents, status, registered_by, claimed_by, "
    "claim_proof, returned_on, identification, disposed_on, disposal_method "
    "FROM lost_property "
)


def register_item(
    store: Store,
    actor: str | None,
    category: str,
    description: str,
    *,
    found_at_station: str,
    found_on: str,
    service_code: str | None = None,
    estimated_value_cents: int = 0,
) -> FoundItem:
    chosen_category = values.require_choice(category, ITEM_CATEGORIES, field="category")
    detail = values.require_text(description, field="description", max_length=500)
    found_day = values.parse_date(found_on, field="found date")
    value = values.require_int_range(
        estimated_value_cents,
        field="estimated_value_cents",
        minimum=0,
        maximum=10**9,
    )
    service = values.require_code(service_code, field="service code") if service_code else None
    with store.mutation(actor) as who:
        station = network.require_station_code(store, found_at_station)
        reference = records.new_reference(store, "lost_property", "LP")
        store.insert_id(
            "INSERT INTO lost_property(reference, category, description, "
            "found_at_station, found_on, service_code, estimated_value_cents, "
            "registered_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                chosen_category,
                detail,
                station,
                found_day.isoformat(),
                service,
                value,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "lost_property.register", "lost_property", reference, chosen_category)
    return get_item(store, reference)


def get_item(store: Store, reference: str) -> FoundItem:
    return get_one(
        store,
        _ITEM_SELECT + "WHERE reference = ?",
        values.normalise_reference(reference),
        _item_from_row,
        "lost property item",
    )


def list_items(
    store: Store,
    *,
    status: str | None = None,
    category: str | None = None,
    station: str | None = None,
) -> list[FoundItem]:
    filters: list[str] = []
    bound: list[object] = []
    if status is not None:
        filters.append("status = ?")
        bound.append(
            values.require_choice(
                status,
                ("stored", "claim_pending", "returned", "disposed"),
                field="status",
            )
        )
    if category is not None:
        filters.append("category = ?")
        bound.append(values.require_choice(category, ITEM_CATEGORIES, field="category"))
    if station is not None:
        filters.append("found_at_station = ?")
        bound.append(network.require_station_code(store, station))
    where = ("WHERE " + " AND ".join(filters) + " ") if filters else ""
    return store.query(
        _ITEM_SELECT + where + "ORDER BY found_on, reference",
        tuple(bound),
        _item_from_row,
    )


def _require_stored(item: FoundItem, action: str) -> None:
    if item.status != "stored":
        raise StateError(
            f"item {item.reference} is {item.status} and cannot {action}",
            code="lost_property_not_stored",
        )


def lodge_claim(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    claimant: str,
    proof: str,
    claimed_on: str,
) -> FoundItem:
    claimant_name = values.require_text(claimant, field="claimant", max_length=120)
    proof_text = values.require_text(proof, field="proof", max_length=500)
    claim_day = values.parse_date(claimed_on, field="claimed date")
    with store.mutation(actor) as who:
        claimed_item = get_item(store, reference)
        _require_stored(claimed_item, "take a claim")
        if claim_day.isoformat() < claimed_item.found_on:
            raise ValidationError("a claim cannot predate the item being found")
        store.execute(
            "UPDATE lost_property SET status = 'claim_pending', claimed_by = ?, "
            "claim_proof = ? WHERE id = ?",
            (claimant_name, proof_text, claimed_item.id),
        )
        store.audit(
            who, "lost_property.claim", "lost_property", claimed_item.reference, claimant_name
        )
    return get_item(store, reference)


def decide_claim(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    approve: bool,
    decided_on: str,
    identification: str | None = None,
    reason: str | None = None,
) -> FoundItem:
    decided = values.parse_date(decided_on, field="decided date")
    with store.mutation(actor) as who:
        decided_item = get_item(store, reference)
        if decided_item.status != "claim_pending":
            raise StateError(
                f"item {decided_item.reference} has no claim awaiting a decision",
                code="lost_property_no_claim",
            )
        if who == decided_item.registered_by:
            raise ConflictError(
                "the person who registered an item cannot decide its claim",
                code="segregation_of_duties",
            )
        if approve:
            id_text = values.require_text(
                identification or "", field="identification", max_length=200
            )
            store.execute(
                "UPDATE lost_property SET status = 'returned', returned_on = ?, "
                "identification = ? WHERE id = ?",
                (decided.isoformat(), id_text, decided_item.id),
            )
            outcome = f"returned to {decided_item.claimed_by}"
        else:
            rejection = values.require_text(reason or "", field="rejection reason", max_length=300)
            store.execute(
                "UPDATE lost_property SET status = 'stored', claimed_by = NULL, "
                "claim_proof = NULL WHERE id = ?",
                (decided_item.id,),
            )
            outcome = f"claim rejected: {rejection}"
        store.audit(who, "lost_property.decide", "lost_property", decided_item.reference, outcome)
    return get_item(store, reference)


def dispose_item(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    disposed_on: str,
    method: str,
    witness: str | None = None,
) -> FoundItem:
    disposal_day = values.parse_date(disposed_on, field="disposed date")
    chosen_method = values.require_choice(method, ("destroyed", "donated", "sold"), field="method")
    with store.mutation(actor) as who:
        disposed_item = get_item(store, reference)
        _require_stored(disposed_item, "be disposed of")
        if disposal_day.isoformat() <= disposed_item.retention_until:
            raise StateError(
                f"item {disposed_item.reference} must be kept until "
                f"{disposed_item.retention_until}",
                code="lost_property_retention",
            )
        if disposed_item.estimated_value_cents >= VALUABLE_CENTS and (
            not witness or witness == who
        ):
            raise ConflictError(
                "disposing of a valuable item needs a second person as witness",
                code="segregation_of_duties",
            )
        store.execute(
            "UPDATE lost_property SET status = 'disposed', disposed_on = ?, "
            "disposal_method = ? WHERE id = ?",
            (disposal_day.isoformat(), chosen_method, disposed_item.id),
        )
        store.audit(
            who,
            "lost_property.dispose",
            "lost_property",
            disposed_item.reference,
            f"{chosen_method} witness={witness or '-'}",
        )
    return get_item(store, reference)


def retention_due(store: Store, *, on_date: str) -> dict[str, object]:
    """Stored items whose retention has expired and may be disposed of."""
    as_of = values.parse_date(on_date, field="on date")
    stored = list_items(store, status="stored")
    due = [item for item in stored if item.retention_until < as_of.isoformat()]
    return {
        "on_date": as_of.isoformat(),
        "due": [item.to_dict() for item in due],
        "count": len(due),
        "valuable_count": sum(1 for item in due if item.estimated_value_cents >= VALUABLE_CENTS),
        "partial": bool(due),
    }


def search_items(store: Store, *, category: str, station: str | None = None) -> dict[str, object]:
    """Public search: category and station only, never the description."""
    found = list_items(store, status="stored", category=category, station=station)
    return {
        "category": category,
        "matches": [
            {
                "reference": item.reference,
                "found_at_station": item.found_at_station,
                "found_on": item.found_on,
            }
            for item in found
        ],
        "count": len(found),
        "partial": False,
    }


def lost_property_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    report_start, report_end = values.parse_date_range(from_date, to_date)
    grouped = store.fetchall(
        "SELECT category, status, COUNT(*) AS n, "
        "COALESCE(SUM(estimated_value_cents), 0) AS total FROM lost_property "
        "WHERE found_on >= ? AND found_on <= ? "
        "GROUP BY category, status ORDER BY category, status",
        (report_start.isoformat(), report_end.isoformat()),
    )
    category_groups: list[dict[str, object]] = [
        {
            "category": str(row["category"]),
            "status": str(row["status"]),
            "count": int(row["n"]),
            "estimated_value_cents": int(row["total"]),
        }
        for row in grouped
    ]
    returned = sum(
        records.as_int(group["count"]) for group in category_groups if group["status"] == "returned"
    )
    total_found = sum(records.as_int(group["count"]) for group in category_groups)
    return {
        **values.range_entry(report_start, report_end),
        "groups": category_groups,
        "found": total_found,
        "returned": returned,
        "return_rate_percent": (round(100 * returned / total_found, 1) if total_found else 0.0),
        "partial": any(str(group["status"]) == "claim_pending" for group in category_groups),
    }

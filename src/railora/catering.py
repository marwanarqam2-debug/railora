"""Onboard catering: menu items and orders against a ticket.

An order belongs to one sold ticket, so catering follows the passenger
onto the service they actually travel on. Line prices are frozen from
the menu at ordering time; later menu changes never rewrite an order
already placed. Totals are derived from lines, never stored. An order
moves placed -> prepared -> delivered, or is cancelled before delivery;
lines may only change while it is still placed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from railora import records, tickets, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.records import get_one
from railora.store import Store, utc_now_iso

ITEM_CATEGORIES = ("drink", "food", "snack", "meal")
ORDER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "placed": ("prepared", "cancelled"),
    "prepared": ("delivered", "cancelled"),
    "delivered": (),
    "cancelled": (),
}
MAX_LINE_QTY = 10


@dataclass(frozen=True)
class CateringItem(records.Record):
    id: int
    code: str
    name: str
    category: str
    price_cents: int
    active: bool = True

    def presentation_extra(self) -> dict[str, object]:
        return {"price": values.format_money(self.price_cents)}


@dataclass(frozen=True)
class CateringOrder(records.Record):
    id: int
    reference: str
    ticket_reference: str
    service_code: str
    service_date: str
    status: str
    placed_on: str
    placed_by: str


_item_from_row = records.row_factory(CateringItem)
_order_from_row = records.row_factory(CateringOrder)
_ITEM_SELECT = "SELECT id, code, name, category, price_cents, active FROM catering_items "
_ORDER_SELECT = (
    "SELECT id, reference, ticket_reference, service_code, service_date, "
    "status, placed_on, placed_by FROM catering_orders "
)


def add_item(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    category: str,
    price_cents: int,
) -> CateringItem:
    item_code = values.require_code(code, field="item code")
    display = values.require_text(name, field="name", max_length=120)
    chosen = values.require_choice(category, ITEM_CATEGORIES, field="category")
    price = values.require_int_range(price_cents, field="price_cents", minimum=1, maximum=10**7)
    with store.mutation(actor) as who:
        clash = store.fetchone("SELECT id FROM catering_items WHERE code = ?", (item_code,))
        if clash is not None:
            raise ConflictError(
                f"catering item {item_code} already exists", code="catering_item_exists"
            )
        store.insert_id(
            "INSERT INTO catering_items(code, name, category, price_cents, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (item_code, display, chosen, price, utc_now_iso()),
        )
        store.audit(who, "catering.item_add", "catering_item", item_code, display)
    return get_item(store, item_code)


def get_item(store: Store, code: str) -> CateringItem:
    return get_one(
        store,
        _ITEM_SELECT + "WHERE code = ?",
        values.require_code(code, field="item code"),
        _item_from_row,
        "catering item",
    )


def set_item_active(store: Store, actor: str | None, code: str, *, active: bool) -> CateringItem:
    with store.mutation(actor) as who:
        item = get_item(store, code)
        if item.active == active:
            raise StateError(
                f"catering item {item.code} is already {'active' if active else 'inactive'}",
                code="catering_item_unchanged",
            )
        store.execute(
            "UPDATE catering_items SET active = ? WHERE id = ?",
            (1 if active else 0, item.id),
        )
        store.audit(
            who,
            "catering.item_active",
            "catering_item",
            item.code,
            "active" if active else "inactive",
        )
    return get_item(store, code)


def reprice_item(store: Store, actor: str | None, code: str, *, price_cents: int) -> CateringItem:
    new_price = values.require_int_range(price_cents, field="price_cents", minimum=1, maximum=10**7)
    with store.mutation(actor) as who:
        priced_item = get_item(store, code)
        store.execute(
            "UPDATE catering_items SET price_cents = ? WHERE id = ?", (new_price, priced_item.id)
        )
        store.audit(
            who,
            "catering.item_reprice",
            "catering_item",
            priced_item.code,
            f"{priced_item.price_cents} -> {new_price}",
        )
    return get_item(store, code)


def list_items(
    store: Store, *, category: str | None = None, active_only: bool = False
) -> list[CateringItem]:
    item_filters: list[str] = []
    item_params: list[object] = []
    if category is not None:
        item_filters.append("category = ?")
        item_params.append(values.require_choice(category, ITEM_CATEGORIES, field="category"))
    if active_only:
        item_filters.append("active = 1")
    where = ("WHERE " + " AND ".join(item_filters) + " ") if item_filters else ""
    return store.query(
        _ITEM_SELECT + where + "ORDER BY category, code", tuple(item_params), _item_from_row
    )


def get_order(store: Store, reference: str) -> CateringOrder:
    return get_one(
        store,
        _ORDER_SELECT + "WHERE reference = ?",
        values.normalise_reference(reference),
        _order_from_row,
        "catering order",
    )


def _order_lines(store: Store, order: CateringOrder) -> list[dict[str, object]]:
    rows = store.fetchall(
        "SELECT item_code, qty, unit_price_cents FROM catering_lines "
        "WHERE order_id = ? ORDER BY item_code",
        (order.id,),
    )
    detail_lines: list[dict[str, object]] = []
    for row in rows:
        qty = int(row["qty"])
        unit = int(row["unit_price_cents"])
        detail_lines.append(
            {
                "item": str(row["item_code"]),
                "qty": qty,
                "unit_price_cents": unit,
                "line_total_cents": qty * unit,
            }
        )
    return detail_lines


def order_detail(store: Store, reference: str) -> dict[str, object]:
    order = get_order(store, reference)
    lines = _order_lines(store, order)
    total = sum(records.as_int(line["line_total_cents"]) for line in lines)
    return {
        **order.to_dict(),
        "lines": lines,
        "total_cents": total,
        "total": values.format_money(total),
        "item_count": sum(records.as_int(line["qty"]) for line in lines),
    }


def place_order(
    store: Store,
    actor: str | None,
    ticket_reference: str,
    *,
    placed_on: str,
) -> CateringOrder:
    placed = values.parse_date(placed_on, field="placed date")
    with store.mutation(actor) as who:
        ticket = tickets.get_ticket(store, ticket_reference)
        if ticket.status == "refunded":
            raise StateError(
                f"ticket {ticket.reference} was refunded; no catering order",
                code="catering_ticket_refunded",
            )
        if placed.isoformat() > ticket.service_date:
            raise ValidationError("an order cannot be placed after the service date")
        reference = records.new_reference(store, "catering_orders", "C")
        store.insert_id(
            "INSERT INTO catering_orders(reference, ticket_reference, service_code, "
            "service_date, placed_on, placed_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                ticket.reference,
                ticket.service_code,
                ticket.service_date,
                placed.isoformat(),
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "catering.order_place", "catering_order", reference, ticket.reference)
    return get_order(store, reference)


def _require_placed(order: CateringOrder, action: str) -> None:
    if order.status != "placed":
        raise StateError(
            f"order {order.reference} is {order.status} and cannot {action}",
            code="catering_order_locked",
        )


def add_line(
    store: Store,
    actor: str | None,
    reference: str,
    item_code: str,
    *,
    qty: int = 1,
) -> dict[str, object]:
    wanted_qty = values.require_int_range(qty, field="qty", minimum=1, maximum=MAX_LINE_QTY)
    with store.mutation(actor) as who:
        open_order = get_order(store, reference)
        _require_placed(open_order, "take new lines")
        menu_item = get_item(store, item_code)
        if not menu_item.active:
            raise StateError(
                f"catering item {menu_item.code} is inactive", code="catering_item_inactive"
            )
        prior_line = store.fetchone(
            "SELECT qty FROM catering_lines WHERE order_id = ? AND item_code = ?",
            (open_order.id, menu_item.code),
        )
        if prior_line is not None:
            merged = int(prior_line["qty"]) + wanted_qty
            if merged > MAX_LINE_QTY:
                raise ValidationError(f"a line may hold at most {MAX_LINE_QTY} of one item")
            store.execute(
                "UPDATE catering_lines SET qty = ? WHERE order_id = ? AND item_code = ?",
                (merged, open_order.id, menu_item.code),
            )
        else:
            store.insert_id(
                "INSERT INTO catering_lines(order_id, item_code, qty, unit_price_cents) "
                "VALUES (?, ?, ?, ?)",
                (open_order.id, menu_item.code, wanted_qty, menu_item.price_cents),
            )
        store.audit(
            who,
            "catering.line_add",
            "catering_order",
            open_order.reference,
            f"{wanted_qty} x {menu_item.code}",
        )
    return order_detail(store, reference)


def remove_line(
    store: Store, actor: str | None, reference: str, item_code: str
) -> dict[str, object]:
    with store.mutation(actor) as who:
        trimmed_order = get_order(store, reference)
        _require_placed(trimmed_order, "lose lines")
        trimmed_item = get_item(store, item_code)
        removed = store.delete_count(
            "DELETE FROM catering_lines WHERE order_id = ? AND item_code = ?",
            (trimmed_order.id, trimmed_item.code),
        )
        if removed == 0:
            raise StateError(
                f"order {trimmed_order.reference} has no {trimmed_item.code} line",
                code="catering_line_missing",
            )
        store.audit(
            who,
            "catering.line_remove",
            "catering_order",
            trimmed_order.reference,
            trimmed_item.code,
        )
    return order_detail(store, reference)


def transition_order(
    store: Store, actor: str | None, reference: str, *, status: str
) -> CateringOrder:
    wanted = values.require_choice(status, ("prepared", "delivered", "cancelled"), field="status")
    with store.mutation(actor) as who:
        moving_order = get_order(store, reference)
        if wanted not in ORDER_TRANSITIONS[moving_order.status]:
            raise StateError(
                f"order {moving_order.reference} cannot move {moving_order.status} -> {wanted}",
                code="catering_order_transition",
            )
        if wanted == "prepared" and not _order_lines(store, moving_order):
            raise StateError(
                f"order {moving_order.reference} has no lines to prepare",
                code="catering_order_empty",
            )
        store.execute(
            "UPDATE catering_orders SET status = ? WHERE id = ?", (wanted, moving_order.id)
        )
        store.audit(
            who,
            "catering.order_status",
            "catering_order",
            moving_order.reference,
            f"{moving_order.status} -> {wanted}",
        )
    return get_order(store, reference)


def list_orders(
    store: Store,
    *,
    service_code: str | None = None,
    service_date: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    order_filters: list[str] = []
    order_params: list[object] = []
    if service_code is not None:
        order_filters.append("service_code = ?")
        order_params.append(values.require_code(service_code, field="service code"))
    if service_date is not None:
        order_filters.append("service_date = ?")
        order_params.append(values.parse_date(service_date, field="service date").isoformat())
    if status is not None:
        order_filters.append("status = ?")
        order_params.append(values.require_choice(status, tuple(ORDER_TRANSITIONS), field="status"))
    where = ("WHERE " + " AND ".join(order_filters) + " ") if order_filters else ""
    orders = store.query(
        _ORDER_SELECT + where + "ORDER BY service_date, reference",
        tuple(order_params),
        _order_from_row,
    )
    return [order_detail(store, order.reference) for order in orders]


def service_manifest(store: Store, service_code: str, service_date: str) -> dict[str, object]:
    """What the trolley must load for one service, by item."""
    orders = list_orders(store, service_code=service_code, service_date=service_date)
    live = [order for order in orders if order["status"] != "cancelled"]
    load: dict[str, int] = {}
    for order in live:
        for line in order["lines"]:  # type: ignore[attr-defined]
            load[str(line["item"])] = load.get(str(line["item"]), 0) + int(line["qty"])
    return {
        "service": values.require_code(service_code, field="service code"),
        "service_date": service_date,
        "orders": len(live),
        "load": dict(sorted(load.items())),
        "total_cents": sum(records.as_int(order["total_cents"]) for order in live),
        "partial": any(str(order["status"]) == "placed" for order in live),
    }


def catering_report(store: Store, from_date: str, to_date: str) -> dict[str, object]:
    start, end = values.parse_date_range(from_date, to_date)
    grouped_rows = store.fetchall(
        "SELECT o.status AS status, i.category AS category, "
        "SUM(l.qty) AS qty, SUM(l.qty * l.unit_price_cents) AS total "
        "FROM catering_orders o "
        "JOIN catering_lines l ON l.order_id = o.id "
        "JOIN catering_items i ON i.code = l.item_code "
        "WHERE o.placed_on >= ? AND o.placed_on <= ? "
        "GROUP BY o.status, i.category ORDER BY o.status, i.category",
        (start.isoformat(), end.isoformat()),
    )
    groups: list[dict[str, object]] = [
        {
            "status": str(row["status"]),
            "category": str(row["category"]),
            "qty": int(row["qty"]),
            "total_cents": int(row["total"]),
        }
        for row in grouped_rows
    ]
    delivered_total = sum(
        records.as_int(group["total_cents"]) for group in groups if group["status"] == "delivered"
    )
    return {
        **values.range_entry(start, end),
        "groups": groups,
        "delivered_cents": delivered_total,
        "partial": any(str(group["status"]) == "placed" for group in groups),
    }


def popular_items(
    store: Store, *, limit: int = 10, on_date: str | None = None
) -> dict[str, object]:
    capped = values.require_int_range(limit, field="limit", minimum=1, maximum=100)
    as_of = values.parse_date(on_date, field="on date") if on_date else date.today()
    ranked = store.fetchall(
        "SELECT l.item_code AS item, SUM(l.qty) AS qty, "
        "SUM(l.qty * l.unit_price_cents) AS total "
        "FROM catering_lines l JOIN catering_orders o ON o.id = l.order_id "
        "WHERE o.status = 'delivered' AND o.placed_on <= ? "
        "GROUP BY l.item_code ORDER BY qty DESC, l.item_code LIMIT ?",
        (as_of.isoformat(), capped),
    )
    return {
        "on_date": as_of.isoformat(),
        "items": [
            {
                "item": str(row["item"]),
                "qty": int(row["qty"]),
                "total_cents": int(row["total"]),
            }
            for row in ranked
        ],
        "partial": False,
    }

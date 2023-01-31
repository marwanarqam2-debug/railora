"""The onboard catering menu: items, categories and prices.

Split from :mod:`railora.catering` at the menu seam: what can be
ordered, at what price, and whether it is currently offered live
here, while orders against a ticket live there. Line prices freeze
from the menu at ordering time, so repricing or deactivating an item
never rewrites an order already placed.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import records, values
from railora.errors import ConflictError, StateError
from railora.store import Store, utc_now_iso

ITEM_CATEGORIES = ("drink", "food", "snack", "meal")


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


_item_from_row = records.row_factory(CateringItem)
_ITEM_SELECT = "SELECT id, code, name, category, price_cents, active FROM catering_items "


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
    return records.get_one(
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
    menu_category = values.choice_or_none(category, ITEM_CATEGORIES, field="category")
    return store.query(
        _ITEM_SELECT + "WHERE (? IS NULL OR category = ?) AND (? = 0 OR active = 1) "
        "ORDER BY category, code",
        (menu_category, menu_category, int(active_only)),
        _item_from_row,
    )

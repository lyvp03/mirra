"""Cart, orders and admin operations of the fake core (B5 3-2, 3-3; B6 3-3 order state table)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from ai_service.core.errors import AppError, FieldError
from ai_service.eval.fake_store import FakeStore, effective_price

MAX_CART_QUANTITY = 10  # BR05
TOP_PRODUCTS = 5


def _invalid(field: str, message: str) -> AppError:
    return AppError("VALIDATION_ERROR", errors=[FieldError(field, message)])


# ---------------------------------------------------------------------- cart
# Shapes and rules of docs/plans/c4-profile-addresses-cart.md sections 2 and 3, ADR 0021.

MAX_MERGE_LINES = 50


def cart_line(product: dict[str, Any], variant: dict[str, Any], quantity: int) -> dict[str, Any]:
    """One `CartLine`. `available` is the stock only when it is below the quantity (S06 "Chỉ còn
    n", as ADR 0016); a hidden product stays in the cart, but is not `purchasable` and has no
    `unit_price`."""
    purchasable = product["status"] == "PUBLISHED"
    stock = variant["stock"]
    return {
        "variant_id": variant["id"],
        "product_id": product["id"],
        "product_slug": product["slug"],
        "product_name": product["name"],
        "color": variant["color"],
        "size": variant["size"],
        "quantity": quantity,
        "unit_price": effective_price(product) if purchasable else None,
        "original_price": product["price"],
        "thumbnail_url": _thumbnail(product, variant["color"]),
        "in_stock": stock >= quantity,
        "available": stock if stock < quantity else None,
        "purchasable": purchasable,
    }


def _thumbnail(product: dict[str, Any], color: str) -> str | None:
    """The first photo of the colour, else the product's first (images are in core's order)."""
    images = product["images"]
    own = [i for i in images if i["color"] == color]
    first = (own or images)[:1]
    return first[0]["url"] if first else None


def cart_view(store: FakeStore, user_id: str) -> dict[str, Any]:
    items = []
    for line in store.carts.get(user_id, []):
        product, variant = store.variants[line["variant_id"]]
        items.append(cart_line(product, variant, line["quantity"]))
    subtotal = sum(i["unit_price"] * i["quantity"] for i in items if i["purchasable"])
    return {"items": items, "subtotal": subtotal}


def set_cart_item(
    store: FakeStore, user_id: str, variant_id: str, body: dict[str, Any]
) -> dict[str, Any]:
    """PUT sets the quantity, it does not add to it (B7 4-6). Above the stock is refused only
    when it raises the line: a line left above the stock can still be brought down (rule 4)."""
    quantity = body.get("quantity")
    if type(quantity) is not int or not 1 <= quantity <= MAX_CART_QUANTITY:
        raise _invalid("quantity", f"must be between 1 and {MAX_CART_QUANTITY}")
    found = store.variants.get(variant_id)
    if found is None:
        raise AppError("NOT_FOUND", "Variant not found")
    product, variant = found
    if product["status"] != "PUBLISHED":
        raise AppError("PRODUCT_UNAVAILABLE", f"{product['name']} is not sold any more")
    lines = store.carts.setdefault(user_id, [])
    line = next((x for x in lines if x["variant_id"] == variant_id), None)
    current = line["quantity"] if line else 0
    if quantity > current and quantity > variant["stock"]:
        raise AppError("OUT_OF_STOCK", f"{product['name']} has {variant['stock']} left")
    if line is None:
        lines.append({"variant_id": variant_id, "quantity": quantity})
    else:
        line["quantity"] = quantity
    return cart_view(store, user_id)


def remove_cart_item(store: FakeStore, user_id: str, variant_id: str) -> dict[str, Any]:
    """Answers the cart also when the line is absent (B6)."""
    lines = store.carts.get(user_id, [])
    store.carts[user_id] = [line for line in lines if line["variant_id"] != variant_id]
    return cart_view(store, user_id)


def merge_cart(store: FakeStore, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """POST /cart/merge (UC06.3, rule 5): the browser cart joins the account's. Quantities of
    the same variant are summed and capped at 10; unknown and hidden variants are `skipped`
    with the error code PUT would give; out-of-stock lines are kept, with their warning.
    The fake has no headers, so the optional `Idempotency-Key` is not modelled."""
    wanted = _merge_lines(body)
    skipped: list[dict[str, str]] = []
    lines = store.carts.setdefault(user_id, [])
    for variant_id, quantity in wanted:
        found = store.variants.get(variant_id)
        if found is None or found[0]["status"] != "PUBLISHED":
            reason = "NOT_FOUND" if found is None else "PRODUCT_UNAVAILABLE"
            skipped.append({"variant_id": variant_id, "reason": reason})
            continue
        line = next((x for x in lines if x["variant_id"] == variant_id), None)
        if line is None:
            lines.append({"variant_id": variant_id, "quantity": min(quantity, MAX_CART_QUANTITY)})
        else:
            line["quantity"] = min(line["quantity"] + quantity, MAX_CART_QUANTITY)
    return {**cart_view(store, user_id), "skipped": skipped}


def _merge_lines(body: dict[str, Any]) -> list[tuple[str, int]]:
    """The request lines, checked whole before anything changes."""
    lines = body.get("lines")
    if not isinstance(lines, list) or len(lines) > MAX_MERGE_LINES:
        raise _invalid("lines", f"a list of at most {MAX_MERGE_LINES} lines")
    wanted: list[tuple[str, int]] = []
    for index, line in enumerate(lines):
        quantity = line.get("quantity") if isinstance(line, dict) else None
        if type(quantity) is not int or not 1 <= quantity <= MAX_CART_QUANTITY:
            raise _invalid(f"lines.{index}.quantity", f"between 1 and {MAX_CART_QUANTITY}")
        try:
            variant_id = str(UUID(str(line.get("variant_id"))))
        except ValueError:
            raise _invalid(f"lines.{index}.variant_id", "not a UUID") from None
        wanted.append((variant_id, quantity))
    return wanted


# ---------------------------------------------------------------------- order views


# Shapes of docs/plans/c5-checkout-orders.md section 2, ADR 0025 D5. Subtotal and total are not
# stored (B4 4.11): they are summed from the lines. The items carry what `order_items` snapshots;
# slug and thumbnail come from the catalogue, as the cart line's do.

CANCELLABLE = frozenset({"AWAITING_PAYMENT", "AWAITING_CONFIRMATION"})  # B6 3-3-1, BUYER rows
ORDER_STATUSES = frozenset(
    {
        "AWAITING_PAYMENT",
        "AWAITING_CONFIRMATION",
        "CONFIRMED",
        "SHIPPING",
        "DELIVERED",
        "DELIVERY_FAILED",
        "RETURNED",
        "CANCELLED",
    }
)


def order_subtotal(order: dict[str, Any]) -> int:
    return sum(i["unit_price"] * i["quantity"] for i in order["items"])


def order_total(order: dict[str, Any]) -> int:
    return order_subtotal(order) + order["shipping_fee"]


def order_item(store: FakeStore, item: dict[str, Any]) -> dict[str, Any]:
    """One line of `OrderDetail.items`: the snapshot plus the product's slug and the photo of the
    colour bought (the cart line's rule), looked up on the catalogue of today."""
    product, _variant = store.variants[item["variant_id"]]
    return {
        "variant_id": item["variant_id"],
        "product_slug": product["slug"],
        "product_name": item["product_name"],
        "color": item["color"],
        "size": item["size"],
        "unit_price": item["unit_price"],
        "quantity": item["quantity"],
        "thumbnail_url": _thumbnail(product, item["color"]),
    }


def order_summary(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    """`OrderSummary` (S17): `item_count` counts pieces, as the cart page does (S06);
    `thumbnail_url` is the first line's photo."""
    payment = order["payment"]
    items = order["items"]
    return {
        "id": order["id"],
        "code": order["code"],
        "status": order["status"],
        "created_at": order["created_at"],
        "subtotal": order_subtotal(order),
        "total": order_total(order),
        "item_count": sum(i["quantity"] for i in items),
        "thumbnail_url": order_item(store, items[0])["thumbnail_url"] if items else None,
        "payment": {"method": payment["method"], "status": payment["status"]},
        "tracking_no": order["tracking_no"],
    }


def order_detail(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    """`OrderDetail` (S18, S10): history oldest first (B4 4.13: the previous row is the previous
    status); `can_cancel` is the buyer's row of the transition table."""
    return {
        **order_summary(store, order),
        "items": [order_item(store, i) for i in order["items"]],
        "shipping_fee": order["shipping_fee"],
        "receiver_name": order["receiver_name"],
        "receiver_phone": order["receiver_phone"],
        "street": order["street"],
        "ward_code": order["ward_code"],
        "ward_name": order["ward_name"],
        "province_name": order["province_name"],
        "payment": dict(order["payment"]),
        "history": [dict(h) for h in sorted(order["history"], key=lambda h: h["created_at"])],
        "can_cancel": order["status"] in CANCELLABLE,
    }


def admin_summary(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    """Provisional until roadmap C7 fixes the staff shapes."""
    return {
        **order_summary(store, order),
        "receiver_name": order["receiver_name"],
        "receiver_phone": order["receiver_phone"],
        "email": order["email"],
        "is_guest": order["user_id"] is None,
        "phone_call_checked": order["phone_call_checked"],
    }


def admin_detail(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    return {**admin_summary(store, order), **order_detail(store, order)}


def newest_first(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(orders, key=lambda o: (o["created_at"], o["code"]), reverse=True)


def own_orders(store: FakeStore, user_id: str, status: str | None) -> list[dict[str, Any]]:
    """GET /orders: the customer's orders, newest first, `?status=` as B5 1-3 filters (a value
    outside the 8 statuses is refused, as a typed query parameter is)."""
    if status is not None and status not in ORDER_STATUSES:
        raise _invalid("status", "not an order status")
    return newest_first(
        [o for o in store.orders if o["user_id"] == user_id and status in (None, o["status"])]
    )


def own_order(store: FakeStore, user_id: str, code: str) -> dict[str, Any]:
    for order in store.orders:
        if order["code"] == code and order["user_id"] == user_id:
            return order
    raise AppError("NOT_FOUND", "Order not found")  # never reveal another buyer's order


def admin_orders(store: FakeStore, params: dict[str, str]) -> list[dict[str, Any]]:
    def keep(order: dict[str, Any]) -> bool:
        day = order["created_at"][:10]
        q = params.get("q", "").casefold()
        return (
            params.get("status") in (None, order["status"])
            and params.get("from", day) <= day <= params.get("to", day)
            and any(q in order[k].casefold() for k in ("code", "receiver_phone", "email"))
        )

    return newest_first([o for o in store.orders if keep(o)])


def admin_order(store: FakeStore, order_id: str) -> dict[str, Any]:
    for order in store.orders:
        if order["id"] == order_id:
            return order
    raise AppError("NOT_FOUND", "Order not found")


# ---------------------------------------------------------------------- transitions


@dataclass(frozen=True)
class Transition:
    sources: dict[str, frozenset[str]]  # from status -> roles allowed
    target: str
    needs_reason: bool = False


_STAFF = frozenset({"STAFF", "ADMIN"})
_ADMIN = frozenset({"ADMIN"})

TRANSITIONS: dict[str, Transition] = {
    "confirm": Transition({"AWAITING_CONFIRMATION": _STAFF}, "CONFIRMED"),
    "ship": Transition({"CONFIRMED": _STAFF}, "SHIPPING"),
    "deliver": Transition({"SHIPPING": _STAFF}, "DELIVERED"),
    "cancel": Transition(
        {"AWAITING_CONFIRMATION": _STAFF, "CONFIRMED": _ADMIN, "SHIPPING": _ADMIN},
        "CANCELLED",
        needs_reason=True,
    ),
    "delivery-failed": Transition({"SHIPPING": _STAFF}, "DELIVERY_FAILED", needs_reason=True),
    "return": Transition({"DELIVERY_FAILED": _STAFF}, "RETURNED"),
}


def transition(
    store: FakeStore, order: dict[str, Any], action: str, role: str, body: dict[str, Any]
) -> dict[str, Any]:
    rule = TRANSITIONS[action]
    if role not in rule.sources.get(order["status"], frozenset()):
        raise AppError("INVALID_TRANSITION", f"{action} is not allowed from {order['status']}")
    reason = body.get("reason")
    if rule.needs_reason and not reason:
        raise _invalid("reason", "is required")
    if action == "confirm":
        _check_phone(order, body)
    elif action == "ship":
        order["tracking_no"] = body.get("tracking_no") or order["tracking_no"]
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    _side_effects(store, order, action, now)
    order["status"] = rule.target
    # B4 `order_status_history` row: the reason goes into `note` (ADR 0025 D5, D7).
    order["history"].append({"status": rule.target, "created_at": now, "note": reason})
    return admin_detail(store, order)


def _check_phone(order: dict[str, Any], body: dict[str, Any]) -> None:
    checked = body.get("phone_call_checked") is True
    guest_cod = order["user_id"] is None and order["payment"]["method"] == "COD"
    if guest_cod and not checked:  # BR13
        raise AppError("PHONE_CHECK_REQUIRED", "Call the guest before confirming a COD order")
    order["phone_call_checked"] = checked or order["phone_call_checked"]


def _side_effects(store: FakeStore, order: dict[str, Any], action: str, now: str) -> None:
    payment = order["payment"]
    restock = action == "return" or (action == "cancel" and order["status"] != "SHIPPING")
    if restock:
        for item in order["items"]:
            store.variants[item["variant_id"]][1]["stock"] += item["quantity"]
    if action in ("cancel", "return") and payment["status"] == "PAID":
        payment["status"] = "REFUND_REQUIRED"
    if action == "deliver" and payment["method"] == "COD":
        payment["status"], payment["paid_at"] = "PAID", now  # COD_PAID (B6 3-3-1)


# ---------------------------------------------------------------------- inventory, reports


def inventory(store: FakeStore, low_only: bool, threshold: int) -> list[dict[str, Any]]:
    rows = [
        {
            "variant_id": variant["id"],
            "sku": variant["sku"],
            "product_name": product["name"],
            "color": variant["color"],
            "size": variant["size"],
            "stock": variant["stock"],
        }
        for product, variant in store.variants.values()
        if not low_only or variant["stock"] <= threshold
    ]
    return sorted(rows, key=lambda r: (r["stock"], r["sku"]))


def report_summary(store: FakeStore, params: dict[str, str]) -> dict[str, Any]:
    try:
        start, end = date.fromisoformat(params["from"]), date.fromisoformat(params["to"])
    except (KeyError, ValueError) as exc:
        raise _invalid("from", "from and to must be dates, YYYY-MM-DD") from exc
    if start > end:
        raise _invalid("from", "must not be after to")
    orders = [o for o in store.orders if start <= date.fromisoformat(o["created_at"][:10]) <= end]
    delivered = [o for o in orders if o["status"] == "DELIVERED"]
    quantity: Counter[str] = Counter()
    revenue: Counter[str] = Counter()
    for item in (i for o in delivered for i in o["items"]):
        quantity[item["product_name"]] += item["quantity"]
        revenue[item["product_name"]] += item["quantity"] * item["unit_price"]
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "revenue": sum(order_total(o) for o in delivered),
        "orders_by_status": dict(Counter(o["status"] for o in orders)),
        "top_products": [
            {"product_name": name, "quantity": count, "revenue": revenue[name]}
            for name, count in quantity.most_common(TOP_PRODUCTS)
        ],
    }

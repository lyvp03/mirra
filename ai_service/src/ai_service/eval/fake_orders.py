"""Cart, orders and admin operations of the fake core (B5 3-2, 3-3; B6 3-3 order state table)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from ai_service.core.errors import AppError, FieldError
from ai_service.eval.fake_store import FakeStore, effective_price

MAX_CART_QUANTITY = 10  # BR05
TOP_PRODUCTS = 5


def _invalid(field: str, message: str) -> AppError:
    return AppError("VALIDATION_ERROR", errors=[FieldError(field, message)])


# ---------------------------------------------------------------------- cart


def cart_view(store: FakeStore, user_id: str) -> dict[str, Any]:
    items = []
    for line in store.carts.get(user_id, []):
        product, variant = store.variants[line["variant_id"]]
        items.append(
            {
                "variant_id": line["variant_id"],
                "product_slug": product["slug"],
                "product_name": product["name"],
                "color": variant["color"],
                "size": variant["size"],
                "quantity": line["quantity"],
                "unit_price": effective_price(product),
                "in_stock": variant["stock"] >= line["quantity"],
            }
        )
    return {"items": items, "subtotal": sum(i["unit_price"] * i["quantity"] for i in items)}


def set_cart_item(
    store: FakeStore, user_id: str, variant_id: str, body: dict[str, Any]
) -> dict[str, Any]:
    """PUT sets the quantity, it does not add to it (B7 4-6)."""
    quantity = body.get("quantity")
    if type(quantity) is not int or not 1 <= quantity <= MAX_CART_QUANTITY:
        raise _invalid("quantity", f"must be between 1 and {MAX_CART_QUANTITY}")
    found = store.variants.get(variant_id)
    if found is None:
        raise AppError("NOT_FOUND", "Variant not found")
    product, variant = found
    if product["status"] != "PUBLISHED":
        raise AppError("PRODUCT_UNAVAILABLE", f"{product['name']} is not sold any more")
    if variant["stock"] < quantity:
        raise AppError("OUT_OF_STOCK", f"{product['name']} has {variant['stock']} left")
    lines = store.carts.setdefault(user_id, [])
    for line in lines:
        if line["variant_id"] == variant_id:
            line["quantity"] = quantity
            break
    else:
        lines.append({"variant_id": variant_id, "quantity": quantity})
    return cart_view(store, user_id)


def remove_cart_item(store: FakeStore, user_id: str, variant_id: str) -> dict[str, Any]:
    lines = store.carts.get(user_id, [])
    store.carts[user_id] = [line for line in lines if line["variant_id"] != variant_id]
    return cart_view(store, user_id)


# ---------------------------------------------------------------------- order views


def order_total(order: dict[str, Any]) -> int:
    return sum(i["unit_price"] * i["quantity"] for i in order["items"]) + order["shipping_fee"]


def order_summary(order: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": order["code"],
        "status": order["status"],
        "created_at": order["created_at"],
        "total": order_total(order),
        "payment": dict(order["payment"]),
        "tracking_no": order["tracking_no"],
    }


def order_detail(order: dict[str, Any]) -> dict[str, Any]:
    return {
        **order_summary(order),
        "items": [dict(i) for i in order["items"]],
        "shipping_fee": order["shipping_fee"],
        "receiver_name": order["receiver_name"],
        "history": [dict(h) for h in order["history"]],
    }


def admin_summary(order: dict[str, Any]) -> dict[str, Any]:
    return {
        **order_summary(order),
        "id": order["id"],
        "receiver_name": order["receiver_name"],
        "receiver_phone": order["receiver_phone"],
        "email": order["email"],
        "is_guest": order["user_id"] is None,
        "phone_call_checked": order["phone_call_checked"],
    }


def admin_detail(order: dict[str, Any]) -> dict[str, Any]:
    return {**order_detail(order), **admin_summary(order)}


def newest_first(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(orders, key=lambda o: (o["created_at"], o["code"]), reverse=True)


def own_orders(store: FakeStore, user_id: str) -> list[dict[str, Any]]:
    return newest_first([o for o in store.orders if o["user_id"] == user_id])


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
    _side_effects(store, order, action)
    order["status"] = rule.target
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    order["history"].append({"status": rule.target, "at": now, "reason": reason})
    return admin_detail(order)


def _check_phone(order: dict[str, Any], body: dict[str, Any]) -> None:
    checked = body.get("phone_call_checked") is True
    guest_cod = order["user_id"] is None and order["payment"]["method"] == "COD"
    if guest_cod and not checked:  # BR13
        raise AppError("PHONE_CHECK_REQUIRED", "Call the guest before confirming a COD order")
    order["phone_call_checked"] = checked or order["phone_call_checked"]


def _side_effects(store: FakeStore, order: dict[str, Any], action: str) -> None:
    payment = order["payment"]
    restock = action == "return" or (action == "cancel" and order["status"] != "SHIPPING")
    if restock:
        for item in order["items"]:
            store.variants[item["variant_id"]][1]["stock"] += item["quantity"]
    if action in ("cancel", "return") and payment["status"] == "PAID":
        payment["status"] = "REFUND_REQUIRED"
    if action == "deliver" and payment["method"] == "COD":
        payment["status"] = "PAID"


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

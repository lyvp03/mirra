"""Cart, orders and admin operations of the fake core (B5 3-2, 3-3; B6 3-3 order state table)."""

from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from ai_service.core.errors import AppError, FieldError
from ai_service.domain.chat import VN_TZ
from ai_service.eval.fake_store import FakeStore, effective_price

MAX_CART_QUANTITY = 10  # BR05
TOP_PRODUCTS = 10  # plan c9 D16: core answers 10, the tool shows 5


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
        "review": None,  # the buyer's review of the line (roadmap C9); the fixtures have none
    }


def ordered_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines as core lists them: B4 `order_items` has no position, so core orders them by
    product name, then variant id; the first one gives the summary its photo."""
    return sorted(items, key=lambda i: (i["product_name"], i["variant_id"]))


def order_summary(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    """`OrderSummary` (S17): `item_count` counts pieces, as the cart page does (S06);
    `thumbnail_url` is the first line's photo (`ordered_items`)."""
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
        "thumbnail_url": (
            order_item(store, ordered_items(items)[0])["thumbnail_url"] if items else None
        ),
        "payment": {"method": payment["method"], "status": payment["status"]},
        "tracking_no": order["tracking_no"],
    }


def order_detail(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    """`OrderDetail` (S18, S10): history oldest first (B4 4.13: the previous row is the previous
    status); `can_cancel` is the buyer's row of the transition table."""
    return {
        **order_summary(store, order),
        "items": [order_item(store, i) for i in ordered_items(order["items"])],
        "shipping_fee": order["shipping_fee"],
        "receiver_name": order["receiver_name"],
        "receiver_phone": order["receiver_phone"],
        "street": order["street"],
        "ward_code": order["ward_code"],
        "ward_name": order["ward_name"],
        "province_name": order["province_name"],
        "payment": {k: order["payment"][k] for k in ("method", "status", "amount", "paid_at")},
        "history": [
            {"status": h["status"], "created_at": h["created_at"], "note": h["note"]}
            for h in sorted(order["history"], key=lambda h: h["created_at"])
        ],
        "can_cancel": order["status"] in CANCELLABLE,
    }


# Staff shapes of docs/plans/c7-staff-operations.md, ADR 0027.

PHONE_CHECK_NOTE = "Đã gọi xác nhận khách"  # BR13: the confirm tick is this history note


def phone_checked(order: dict[str, Any]) -> bool:
    """Derived, no stored flag (ADR 0027): the CONFIRMED row carries the tick as its note."""
    return any(
        h["status"] == "CONFIRMED" and h["note"] == PHONE_CHECK_NOTE for h in order["history"]
    )


def admin_summary(store: FakeStore, order: dict[str, Any]) -> dict[str, Any]:
    return {
        **order_summary(store, order),
        "receiver_name": order["receiver_name"],
        "receiver_phone": order["receiver_phone"],
        "email": order["email"],
        "is_guest": order["user_id"] is None,
        "phone_call_checked": phone_checked(order),
    }


def admin_detail(store: FakeStore, order: dict[str, Any], role: str) -> dict[str, Any]:
    """The staff detail: the customer's plus every payment column, the actor of each history row
    and the actions the caller's role may take from here (B6 3-3-1)."""
    return {
        **admin_summary(store, order),
        **order_detail(store, order),
        "payment": dict(order["payment"]),
        "history": [
            {**h, "actor": copy.deepcopy(h.get("actor"))}
            for h in sorted(order["history"], key=lambda h: h["created_at"])
        ],
        "actions": actions_for(order, role),
    }


def actions_for(order: dict[str, Any], role: str) -> list[str]:
    """The POST /admin/orders/{id}/{action} routes open to `role` from the order's status."""
    return [
        action
        for action, rule in TRANSITIONS.items()
        if role in rule.sources.get(order["status"], frozenset())
    ]


def actor_of(user: dict[str, Any]) -> dict[str, Any]:
    return {"id": user["id"], "full_name": user["full_name"], "role": user["role"]}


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
    """GET /admin/orders: `status`, `payment_status`, `payment_method`, `from`, `to` (days of
    `created_at`, inclusive) and `q` over the code, the receiver's phone and the e-mail."""

    def keep(order: dict[str, Any]) -> bool:
        day = order["created_at"][:10]
        q = params.get("q", "").casefold()
        return (
            params.get("status") in (None, order["status"])
            and params.get("payment_status") in (None, order["payment"]["status"])
            and params.get("payment_method") in (None, order["payment"]["method"])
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


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def transition(
    store: FakeStore, order: dict[str, Any], action: str, user: dict[str, Any], body: dict[str, Any]
) -> dict[str, Any]:
    """POST /admin/orders/{id}/{action}: a row of B6 3-3-1 for the caller's role, else
    INVALID_TRANSITION (a Staff member on an Admin-only row too). `tracking_no` is optional."""
    rule = TRANSITIONS[action]
    role = user["role"]
    if role not in rule.sources.get(order["status"], frozenset()):
        raise AppError("INVALID_TRANSITION", f"{action} is not allowed from {order['status']}")
    note = body.get("reason")
    if rule.needs_reason and not note:
        raise _invalid("reason", "is required")
    if action == "confirm":
        note = _check_phone(order, body)
    elif action == "ship" and body.get("tracking_no"):
        order["tracking_no"] = body["tracking_no"]
    now = _now()
    _side_effects(store, order, action, user, now)
    order["status"] = rule.target
    # B4 `order_status_history` row: the reason (or the confirm tick) is its `note`, the staff
    # member its actor (ADR 0025 D5, D7; ADR 0027).
    order["history"].append(
        {"status": rule.target, "created_at": now, "note": note, "actor": actor_of(user)}
    )
    return admin_detail(store, order, role)


def _check_phone(order: dict[str, Any], body: dict[str, Any]) -> str | None:
    """BR13: a guest's COD order is confirmed only after the call; the tick becomes the note."""
    checked = body.get("phone_call_checked") is True
    guest_cod = order["user_id"] is None and order["payment"]["method"] == "COD"
    if guest_cod and not checked:
        raise AppError("PHONE_CHECK_REQUIRED", "Call the guest before confirming a COD order")
    return PHONE_CHECK_NOTE if checked else None


def _side_effects(
    store: FakeStore, order: dict[str, Any], action: str, user: dict[str, Any], now: str
) -> None:
    """B6 3-3-1 side effects: stock back (with a ledger row) on cancel before shipping and on
    return, never for goods in transit (B6 8); a paid order to refund; COD paid on delivery."""
    payment = order["payment"]
    if action == "return" or (action == "cancel" and order["status"] != "SHIPPING"):
        reason = "RETURNED" if action == "return" else "ORDER_CANCELLED"
        for item in order["items"]:
            _move_stock(store, item["variant_id"], item["quantity"], reason, user, now, order)
    if action in ("cancel", "return") and payment["status"] == "PAID":
        payment["status"] = "REFUND_REQUIRED"
    if action == "deliver" and payment["method"] == "COD":
        payment["status"], payment["paid_at"] = "PAID", now  # COD_PAID (B6 3-3-1)


def _move_stock(
    store: FakeStore,
    variant_id: str,
    delta: int,
    reason: str,
    user: dict[str, Any],
    now: str,
    order: dict[str, Any] | None = None,
    note: str | None = None,
) -> None:
    """Changes a variant's stock and writes the B4 `inventory_ledger` row for it."""
    _product, variant = store.variants[variant_id]
    variant["stock"] += delta
    store.ledger.append(
        {
            "id": str(uuid4()),
            "created_at": now,
            "variant_id": variant_id,
            "sku": variant["sku"],
            "delta": delta,
            "reason": reason,
            "order_id": order["id"] if order else None,
            "order_code": order["code"] if order else None,
            "actor": {"id": user["id"], "full_name": user["full_name"]},  # LedgerRow (plan C7)
            "note": note,
        }
    )


# ---------------------------------------------------------------------- inventory, reports


ADJUSTMENT_REASONS = frozenset({"RECEIVE", "ADJUST"})  # B4 4.15 reasons a staff member writes
REFUND_STATUSES = frozenset({"REFUND_REQUIRED", "REFUNDED"})


def stock_row(store: FakeStore, variant_id: str, threshold: int) -> dict[str, Any]:
    """One `StockRow` of GET /admin/inventory and POST /admin/inventory/adjustments."""
    product, variant = store.variants[variant_id]
    return {
        "variant_id": variant["id"],
        "sku": variant["sku"],
        "product_id": product["id"],
        "product_slug": product["slug"],
        "product_name": product["name"],
        "product_status": product["status"],
        "color": variant["color"],
        "size": variant["size"],
        "stock": variant["stock"],
        "low_stock": variant["stock"] <= threshold,
    }


def inventory(
    store: FakeStore, low_only: bool, threshold: int, q: str = "", category: str | None = None
) -> list[dict[str, Any]]:
    """GET /admin/inventory (UC19.1): `low_stock`, `q` over the SKU and the product's names,
    `category` as a slug; lowest stock first, then SKU."""
    needle = q.strip().casefold()

    def keep(product: dict[str, Any], variant: dict[str, Any]) -> bool:
        if low_only and variant["stock"] > threshold:
            return False
        if category and product["category"] != category:
            return False
        names = (variant["sku"], product["name"], product.get("name_vi") or "")
        return not needle or any(needle in name.casefold() for name in names)

    rows = [
        stock_row(store, variant_id, threshold)
        for variant_id, (product, variant) in store.variants.items()
        if keep(product, variant)
    ]
    return sorted(rows, key=lambda r: (r["stock"], r["sku"]))


def adjust_stock(
    store: FakeStore, user: dict[str, Any], body: dict[str, Any], threshold: int
) -> dict[str, Any]:
    """POST /admin/inventory/adjustments (UC19.2): `{variant_id, delta, reason, note}`; the stock
    never goes below zero (INVALID_QUANTITY, B4 6-2 CHECK); answers the variant's StockRow."""
    delta = body.get("delta")
    if type(delta) is not int or delta == 0:
        raise _invalid("delta", "must be a non-zero integer")
    reason = body.get("reason")
    if reason not in ADJUSTMENT_REASONS:
        raise _invalid("reason", "must be RECEIVE or ADJUST")
    note = body.get("note")
    if note is not None and (type(note) is not str or not note.strip() or len(note) > 255):
        raise _invalid("note", "1 to 255 characters")
    if reason == "RECEIVE" and delta < 0:
        raise _invalid("delta", "a receipt adds stock; use ADJUST to take some away")
    if reason == "ADJUST" and note is None:
        raise _invalid("note", "an adjustment says why")  # plan C7 D11
    try:
        variant_id = str(UUID(str(body.get("variant_id"))))
    except ValueError:
        raise _invalid("variant_id", "not a UUID") from None
    if variant_id not in store.variants:
        raise AppError("NOT_FOUND", "Variant not found")
    if store.variants[variant_id][1]["stock"] + delta < 0:
        raise AppError("INVALID_QUANTITY", "Stock cannot go below zero")
    _move_stock(store, variant_id, delta, reason, user, _now(), note=note)
    return stock_row(store, variant_id, threshold)


def ledger_rows(store: FakeStore, params: dict[str, str]) -> list[dict[str, Any]]:
    """GET /admin/inventory/ledger (UC19.3): `variant_id`, `from`, `to`; newest first."""
    variant_id = params.get("variant_id")
    if variant_id is not None:
        try:
            variant_id = str(UUID(variant_id))
        except ValueError:
            raise _invalid("variant_id", "not a UUID") from None

    def keep(row: dict[str, Any]) -> bool:
        day = row["created_at"][:10]
        return variant_id in (None, row["variant_id"]) and (
            params.get("from", day) <= day <= params.get("to", day)
        )

    # Newest first; rows written in the same second keep their writing order (the ledger is
    # append-only, so a later row is a later index).
    kept = [(i, r) for i, r in enumerate(store.ledger) if keep(r)]
    kept.sort(key=lambda pair: (pair[1]["created_at"], pair[0]), reverse=True)
    return [copy.deepcopy(r) for _, r in kept]


def refund_row(order: dict[str, Any]) -> dict[str, Any]:
    """One `RefundRow` of GET /admin/refunds (UC23.2): the payment with its order's identity."""
    payment = order["payment"]
    return {
        "payment_id": payment["id"],
        "order_id": order["id"],
        "order_code": order["code"],
        "method": payment["method"],
        "status": payment["status"],
        "amount": payment["amount"],
        "paid_at": payment["paid_at"],
        "email": order["email"],
        "receiver_name": order["receiver_name"],
        "order_status": order["status"],
        "refund_txn_ref": payment["refund_txn_ref"],
        "refunded_at": payment["refunded_at"],
    }


def refunds(store: FakeStore, params: dict[str, str]) -> list[dict[str, Any]]:
    """Payments to refund (REFUND_REQUIRED, the default) or refunded (`?status=REFUNDED`),
    newest order first."""
    status = params.get("status", "REFUND_REQUIRED")
    if status not in REFUND_STATUSES:
        raise _invalid("status", "must be REFUND_REQUIRED or REFUNDED")
    due = [o for o in store.orders if o["payment"]["status"] == status]
    return [refund_row(o) for o in newest_first(due)]


def refund(store: FakeStore, payment_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """POST /admin/payments/{id}/refund (UC23.2): records the transfer the admin made by hand;
    only a REFUND_REQUIRED payment (else INVALID_TRANSITION)."""
    order = next((o for o in store.orders if o["payment"]["id"] == payment_id), None)
    if order is None:
        raise AppError("NOT_FOUND", "Payment not found")
    ref = body.get("refund_txn_ref")
    if type(ref) is not str or not ref.strip() or len(ref) > 100:
        raise _invalid("refund_txn_ref", "is required, at most 100 characters")
    note = body.get("note")
    if note is not None and (type(note) is not str or len(note) > 255):
        raise _invalid("note", "at most 255 characters")
    payment = order["payment"]
    if payment["status"] != "REFUND_REQUIRED":
        raise AppError("INVALID_TRANSITION", f"payment is {payment['status']}")
    payment["status"], payment["refund_txn_ref"], payment["refunded_at"] = "REFUNDED", ref, _now()
    return refund_row(order)


MAX_REPORT_DAYS = 366  # plan c9 D16: 1 to 366 Vietnam days


def _vietnam_day(iso: str) -> date:
    return datetime.fromisoformat(iso).astimezone(VN_TZ).date()


def report_summary(store: FakeStore, params: dict[str, str]) -> dict[str, Any]:
    """GET /admin/reports/summary (UC26): `ReportSummary` of plan c9 section 2, ADR 0030 D16.
    Orders count by the Vietnam day of `created_at`; revenue is the DELIVERED orders' lines plus
    their shipping; `aov` averages the delivered orders. The fake has no AI usage to join and no
    try-on data: `ai` and `tryon_conversion` are null, as core answers when ai_service is away."""
    try:
        start, end = date.fromisoformat(params["from"]), date.fromisoformat(params["to"])
    except (KeyError, ValueError) as exc:
        raise _invalid("from", "from and to must be dates, YYYY-MM-DD") from exc
    days = (end - start).days + 1
    if not 1 <= days <= MAX_REPORT_DAYS:
        raise _invalid("from", f"from..to must cover 1 to {MAX_REPORT_DAYS} days")
    by_day = {start + timedelta(days=n): {"revenue": 0, "orders": 0} for n in range(days)}
    orders = [o for o in store.orders if _vietnam_day(o["created_at"]) in by_day]
    delivered = [o for o in orders if o["status"] == "DELIVERED"]
    for order in orders:
        day = by_day[_vietnam_day(order["created_at"])]
        day["orders"] += 1
        if order["status"] == "DELIVERED":
            day["revenue"] += order_total(order)
    quantity: Counter[str] = Counter()
    revenue: Counter[str] = Counter()
    for item in (i for o in delivered for i in o["items"]):
        product_id = store.variants[item["variant_id"]][0]["id"]
        quantity[product_id] += item["quantity"]
        revenue[product_id] += item["quantity"] * item["unit_price"]
    ranked = sorted(quantity, key=lambda p: (-quantity[p], -revenue[p], store.products[p]["name"]))
    total = sum(order_total(o) for o in delivered)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "revenue": total,
        "order_count": len(orders),
        "delivered_count": len(delivered),
        "aov": round(total / len(delivered)) if delivered else None,
        "orders_by_status": dict(Counter(o["status"] for o in orders)),
        "revenue_by_day": [
            {"date": day.isoformat(), "revenue": v["revenue"], "orders": v["orders"]}
            for day, v in by_day.items()
        ],
        "top_products": [
            {
                "product_id": product_id,
                "slug": store.products[product_id]["slug"],
                "product_name": store.products[product_id]["name"],
                "quantity": quantity[product_id],
                "revenue": revenue[product_id],
            }
            for product_id in ranked[:TOP_PRODUCTS]
        ],
        "ai": None,
        "tryon_conversion": None,
    }

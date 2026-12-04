"""In-memory CoreApiClient over the fixtures in `eval/fixtures` (docs/plans/fixtures.md).

This module only routes: state and views are in `fake_store`, the product list's filters in
`fake_catalog`, cart and orders in `fake_orders`.
It enforces who may call what, like core does (layer 0, B7 6-2). Anything it does not know raises
NotImplementedError naming the call, so a missing fake is obvious in tests.

Tokens: `token_for("cus_lan")` for a fixture user; a dev JWT also works and is read WITHOUT
verification, which is acceptable only because this package is test-only.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import jwt

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError, FieldError
from ai_service.eval import fake_catalog as catalog
from ai_service.eval import fake_orders as orders
from ai_service.eval.fake_store import FIXTURES_DIR, SETTINGS, FakeStore

MAX_IDS = 30
DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE = 20, 100  # B5 1-3
_TOKEN_PREFIX = "fake:"
_ID = r"(?P<id>[0-9a-f-]{36})"
_INDEX_DOCUMENTS = re.compile(
    rf"/internal/v1/index-documents/(?P<source_type>PRODUCT|FAQ)(?:/{_ID})?"
)
_ROLES = {"customer": {"CUSTOMER"}, "staff": {"STAFF", "ADMIN"}, "admin": {"ADMIN"}}


@dataclass(frozen=True)
class Call:
    args: dict[str, str]  # path groups
    params: dict[str, str]  # query string
    user: dict[str, Any] | None
    body: dict[str, Any]

    @property
    def user_id(self) -> str:
        assert self.user is not None  # routes with an access level always have a user
        return self.user["id"]


Handler = Callable[["FakeCoreApiClient", Call], dict[str, Any]]


class FakeCoreApiClient(CoreApiClient):
    def __init__(self, fixtures_dir: Path = FIXTURES_DIR) -> None:
        self.store = FakeStore(fixtures_dir)
        self.calls: list[tuple[str, str, str | None]] = []  # for assertions in tests

    def token_for(self, key: str) -> str:
        return _TOKEN_PREFIX + self.store.user_by_key(key)["key"]

    async def request(
        self, method: str, path: str, token: str | None, json: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        method = method.upper()
        self.calls.append((method, path, token))
        url = urlsplit(path)
        for route_method, pattern, access, handler in _ROUTES:
            match = pattern.fullmatch(url.path)
            if route_method == method and match:
                user = self._authorize(access, token)
                params = {key: values[0] for key, values in parse_qs(url.query).items()}
                if "ids" in parse_qs(url.query, keep_blank_values=True):
                    params.setdefault("ids", "")  # an empty list matches nothing, as in core
                return handler(self, Call(match.groupdict(), params, user, json or {}))
        raise NotImplementedError(f"FakeCoreApiClient does not implement {method} {path} yet")

    async def internal(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("INTERNAL", path, None))
        if path == "/internal/v1/settings":
            return {"settings": copy.deepcopy(SETTINGS)}
        if path == "/internal/v1/variants":
            ids = _ids(str(params.get("ids", "")))
            wanted = dict.fromkeys(_uuid(i) for i in ids)  # each variant once, in this order
            found = (self.store.variant_info(i) for i in wanted)
            return {"items": [info for info in found if info is not None]}
        match = _INDEX_DOCUMENTS.fullmatch(path)
        if match is None:
            raise NotImplementedError(f"FakeCoreApiClient does not implement internal {path} yet")
        source_type, doc_id = match["source_type"], match["id"]
        if doc_id is None:
            source = self.store.products if source_type == "PRODUCT" else self.store.faqs
            return {"ids": list(source)}
        document = self.store.index_document(source_type, doc_id)
        if document is None:
            raise AppError("NOT_FOUND", f"{source_type} {doc_id} not found")
        return document

    # ------------------------------------------------------------------ auth

    def _authorize(self, access: str, token: str | None) -> dict[str, Any] | None:
        user = self._user(token)
        if access == "public":
            return user
        if user is None:
            raise AppError("UNAUTHENTICATED", "Sign in first")
        if user["role"] not in _ROLES[access]:
            raise AppError("FORBIDDEN", f"{user['role']} may not call this")
        return user

    def _user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        if token.startswith(_TOKEN_PREFIX):
            return self.store.user_by_key(token.removeprefix(_TOKEN_PREFIX))
        try:
            claims = jwt.decode(token, options={"verify_signature": False})
        except jwt.InvalidTokenError:
            return None
        sub, role = str(claims.get("sub")), str(claims.get("role"))
        return self.store.users.get(sub) or {"id": sub, "role": role}

    # ------------------------------------------------------------------ catalog

    def _categories(self, call: Call) -> dict[str, Any]:
        return {"items": list(self.store.categories.values())}

    def _products(self, call: Call) -> dict[str, Any]:
        if "ids" in call.params:
            wanted = dict.fromkeys(_ids(call.params["ids"]))  # each product once, in this order
            found = (self.store.products.get(i) for i in wanted)
            products = [p for p in found if p is not None]  # unknown ids skipped
        else:
            products = list(self.store.products.values())
        items = [self.store.product_card(p) for p in catalog.search(products, call.params)]
        return _page(items, call.params)

    def _product(self, call: Call) -> dict[str, Any]:
        product = self.store.slugs.get(call.args["slug"])
        if product is None or product["status"] != "PUBLISHED":
            raise AppError("NOT_FOUND", f"Product {call.args['slug']!r} not found")
        return self.store.product_detail(product)

    # ------------------------------------------------------------------ customer

    def _cart(self, call: Call) -> dict[str, Any]:
        return orders.cart_view(self.store, call.user_id)

    def _put_cart_item(self, call: Call) -> dict[str, Any]:
        return orders.set_cart_item(self.store, call.user_id, call.args["id"], call.body)

    def _delete_cart_item(self, call: Call) -> dict[str, Any]:
        return orders.remove_cart_item(self.store, call.user_id, call.args["id"])

    def _merge_cart(self, call: Call) -> dict[str, Any]:
        return orders.merge_cart(self.store, call.user_id, call.body)

    def _orders(self, call: Call) -> dict[str, Any]:
        found = orders.own_orders(self.store, call.user_id, call.params.get("status"))
        return _page([orders.order_summary(self.store, o) for o in found], call.params)

    def _order(self, call: Call) -> dict[str, Any]:
        order = orders.own_order(self.store, call.user_id, call.args["code"])
        return orders.order_detail(self.store, order)

    # ------------------------------------------------------------------ staff, admin

    def _admin_orders(self, call: Call) -> dict[str, Any]:
        found = orders.admin_orders(self.store, call.params)
        return _page([orders.admin_summary(self.store, o) for o in found], call.params)

    def _admin_order(self, call: Call) -> dict[str, Any]:
        order = orders.admin_order(self.store, call.args["id"])
        assert call.user is not None
        return orders.admin_detail(self.store, order, call.user["role"])

    def _admin_action(self, call: Call) -> dict[str, Any]:
        order = orders.admin_order(self.store, call.args["id"])
        assert call.user is not None
        return orders.transition(self.store, order, call.args["action"], call.user, call.body)

    def _inventory(self, call: Call) -> dict[str, Any]:
        low_only = call.params.get("low_stock") == "true"
        threshold = SETTINGS["inventory.low_stock_threshold"]
        rows = orders.inventory(
            self.store, low_only, threshold, call.params.get("q", ""), call.params.get("category")
        )
        return _page(rows, call.params)

    def _adjust_stock(self, call: Call) -> dict[str, Any]:
        assert call.user is not None
        threshold = SETTINGS["inventory.low_stock_threshold"]
        return orders.adjust_stock(self.store, call.user, call.body, threshold)

    def _ledger(self, call: Call) -> dict[str, Any]:
        return _page(orders.ledger_rows(self.store, call.params), call.params)

    def _refunds(self, call: Call) -> dict[str, Any]:
        return _page(orders.refunds(self.store, call.params), call.params)

    def _refund(self, call: Call) -> dict[str, Any]:
        return orders.refund(self.store, call.args["id"], call.body)

    def _report(self, call: Call) -> dict[str, Any]:
        return orders.report_summary(self.store, call.params)


def _route(method: str, pattern: str, access: str, handler: Handler):
    return method, re.compile(pattern), access, handler


_SLUG = r"(?P<slug>[^/]+)"  # core answers NOT_FOUND to a malformed slug too
_CART_ITEM = rf"/cart/items/{_ID}"
_ACTIONS = "|".join(orders.TRANSITIONS)
_F = FakeCoreApiClient
_ROUTES = (
    _route("GET", "/categories", "public", _F._categories),
    _route("GET", "/products", "public", _F._products),
    _route("GET", f"/products/{_SLUG}", "public", _F._product),
    _route("GET", "/cart", "customer", _F._cart),
    _route("PUT", _CART_ITEM, "customer", _F._put_cart_item),
    _route("DELETE", _CART_ITEM, "customer", _F._delete_cart_item),
    _route("POST", "/cart/merge", "customer", _F._merge_cart),
    _route("GET", "/orders", "customer", _F._orders),
    _route("GET", r"/orders/(?P<code>\d{10})", "customer", _F._order),
    _route("GET", "/admin/orders", "staff", _F._admin_orders),
    _route("GET", f"/admin/orders/{_ID}", "staff", _F._admin_order),
    _route("POST", f"/admin/orders/{_ID}/(?P<action>{_ACTIONS})", "staff", _F._admin_action),
    _route("GET", "/admin/inventory", "staff", _F._inventory),
    _route("POST", "/admin/inventory/adjustments", "staff", _F._adjust_stock),
    _route("GET", "/admin/inventory/ledger", "staff", _F._ledger),
    _route("GET", "/admin/refunds", "admin", _F._refunds),
    _route("POST", f"/admin/payments/{_ID}/refund", "admin", _F._refund),
    _route("GET", "/admin/reports/summary", "admin", _F._report),
)


def _ids(raw: str) -> list[str]:
    ids = [i for i in raw.split(",") if i]
    if len(ids) > MAX_IDS:
        raise AppError("VALIDATION_ERROR", errors=[FieldError("ids", f"at most {MAX_IDS} ids")])
    return ids


def _uuid(raw: str) -> str:
    """The id as the fixtures write it; core refuses what is not one."""
    try:
        return str(UUID(raw.strip()))
    except ValueError:
        raise catalog.invalid("ids", "not a UUID") from None


def _page(items: list[dict[str, Any]], params: dict[str, str]) -> dict[str, Any]:
    page = catalog.number(params, "page", 1) or 1  # 0 is refused, so `or` means "not given"
    size = catalog.number(params, "page_size", 1, MAX_PAGE_SIZE) or DEFAULT_PAGE_SIZE
    start = (page - 1) * size
    return {
        "items": items[start : start + size],
        "page": page,
        "page_size": size,
        "total": len(items),
    }

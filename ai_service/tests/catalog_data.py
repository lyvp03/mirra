"""Ids of fixture rows the tests refer to, looked up by slug / key so no test hardcodes a UUID."""

from __future__ import annotations

from ai_service.eval.fake_store import FakeStore

_STORE = FakeStore()


def product_id(slug: str) -> str:
    return _STORE.slugs[slug]["id"]


def variant_id(slug: str, color: str, size: str) -> str:
    return next(
        v["id"] for v in _STORE.slugs[slug]["variants"] if (v["color"], v["size"]) == (color, size)
    )


def user_id(key: str) -> str:
    return _STORE.user_by_key(key)["id"]


def order_id(code: str) -> str:
    return next(o["id"] for o in _STORE.orders if o["code"] == code)


def faq_id(active: bool = True, kind: str = "POLICY") -> str:
    return next(
        f["id"] for f in _STORE.faqs.values() if f["active"] is active and f["kind"] == kind
    )


PRODUCT_COUNT = len(_STORE.products)
VISIBLE_COUNT = sum(p["status"] == "PUBLISHED" for p in _STORE.products.values())
FAQ_COUNT = len(_STORE.faqs)

"""What of an answer both cores must agree on. Not compared: the host of image addresses, ratings
(reviews arrive with roadmap C9) and the injected description of one fixture product."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError
from ai_service.eval.fake_store import FakeStore

_STORE = FakeStore()
INJECTED_ID = _STORE.slugs["ivy-midi-dress"]["id"]  # scripts/build_fixtures.py adds a sentence
PRODUCT_IDS = list(_STORE.products)
PUBLISHED_SLUGS = [p["slug"] for p in _STORE.products.values() if p["status"] == "PUBLISHED"]
FAQ_IDS = list(_STORE.faqs)
VARIANT_IDS = list(_STORE.variants)


def product_of(variant_id: str) -> str:
    """The id of the product a fixture variant belongs to."""
    return _STORE.variants[variant_id][0]["id"]


def image_path(url: str | None) -> str | None:
    """The path of an image address, which must be a complete one."""
    if url is None:
        return None
    parts = urlsplit(url)
    assert parts.scheme in ("http", "https") and parts.netloc, f"not a complete address: {url}"
    return parts.path


def product(answer: dict[str, Any]) -> dict[str, Any]:
    """A product card or page. The keys stay, so a missing or added field still shows."""
    shown = dict(answer)
    shown["rating_avg"] = shown["rating_count"] = shown["sold_count"] = "not compared"
    if shown["id"] == INJECTED_ID:
        shown["description"] = "not compared"
    shown["images"] = [{**image, "url": image_path(image["url"])} for image in shown["images"]]
    prices = [shown["price"], *(v["effective_price"] for v in shown["variants"])]
    assert all(type(price) is int for price in prices), prices  # integer VND
    return shown


def variant(item: dict[str, Any]) -> dict[str, Any]:
    assert type(item["effective_price"]) is int, item
    return {**item, "tryon_image_url": image_path(item["tryon_image_url"])}


def cart(answer: dict[str, Any]) -> dict[str, Any]:
    """A cart (plan c4 section 2, ADR 0021). Lines by variant: their order is not part of the
    contract. Every key stays, so a missing or added field still shows."""
    assert type(answer["subtotal"]) is int, answer  # integer VND
    lines = {}
    for line in answer["items"]:
        assert type(line["original_price"]) is int, line
        assert type(line["unit_price"]) is int or line["unit_price"] is None, line
        lines[line["variant_id"]] = {**line, "thumbnail_url": image_path(line["thumbnail_url"])}
    return {**answer, "items": lines}


def instant(iso: str | None) -> datetime | None:
    """A timestamp as a point in time: both cores write ISO 8601 with a zone, not the same way."""
    if iso is None:
        return None
    parsed = datetime.fromisoformat(iso)
    assert parsed.tzinfo is not None, f"a naive timestamp: {iso}"
    return parsed


def order_summary(answer: dict[str, Any]) -> dict[str, Any]:
    """An `OrderSummary` (plan c5 section 2, ADR 0025 D5). Every key stays."""
    for key in ("subtotal", "total", "item_count"):
        assert type(answer[key]) is int, answer  # integer VND, a count
    return {
        **answer,
        "created_at": instant(answer["created_at"]),
        "thumbnail_url": image_path(answer["thumbnail_url"]),
    }


def order_detail(answer: dict[str, Any]) -> dict[str, Any]:
    """An `OrderDetail`: lines by variant (their order is not part of the contract), the history
    as it comes (oldest first is), timestamps as instants."""
    assert type(answer["shipping_fee"]) is int and type(answer["payment"]["amount"]) is int, answer
    lines = {}
    for line in answer["items"]:
        assert type(line["unit_price"]) is int and type(line["quantity"]) is int, line
        lines[line["variant_id"]] = {**line, "thumbnail_url": image_path(line["thumbnail_url"])}
    return {
        **order_summary(answer),
        "items": lines,
        "payment": {**answer["payment"], "paid_at": instant(answer["payment"]["paid_at"])},
        "history": [{**row, "created_at": instant(row["created_at"])} for row in answer["history"]],
    }


def order_page(answer: dict[str, Any]) -> dict[str, Any]:
    """A B5 1-3 page of summaries, in the order given (newest first is part of the contract)."""
    return {**answer, "items": [order_summary(item) for item in answer["items"]]}


def index_document(answer: dict[str, Any]) -> dict[str, Any]:
    if answer["id"] != INJECTED_ID:
        return dict(answer)
    return {**answer, "description": "not compared"}


async def refusal(core: CoreApiClient, path: str, params: dict[str, Any] | None = None) -> str:
    """The error code core answers `path` with; `params` makes it an internal call."""
    with pytest.raises(AppError) as caught:
        if params is None:
            await core.request("GET", path, None)
        else:
            await core.internal(path, params)
    return caught.value.code

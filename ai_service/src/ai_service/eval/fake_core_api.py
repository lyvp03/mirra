"""In-memory CoreApiClient backed by data/seed/catalog.json and data/seed/faqs.json.

Implements only what is needed so far:
- GET /products/{slug}
- GET /products?ids=a,b (at most 30 ids, B5 3-2), returned in the B5 page shape, in id order.
- GET /products?category=&color=&size=&price_min=&price_max=&in_stock=true&page_size= (visible
  products only), combinable with ids (assistant plan section 6, B7 4-5).
- internal GET /internal/v1/index-documents/{PRODUCT|FAQ}       -> {"ids": [...]}   (ADR 0004)
- internal GET /internal/v1/index-documents/{PRODUCT|FAQ}/{id}  -> plain fields, 404 = deleted
Anything else raises NotImplementedError naming the call, so a missing fake is obvious in tests.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError, FieldError

# src/ai_service/eval/fake_core_api.py -> ai_service/data/seed/catalog.json
SEED_DIR = Path(__file__).resolve().parents[3] / "data" / "seed"
DEFAULT_CATALOG = SEED_DIR / "catalog.json"
DEFAULT_FAQS = SEED_DIR / "faqs.json"
MAX_IDS = 30
_SLUG_PATH = re.compile(r"/products/(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)")
_INDEX_DOCUMENTS = re.compile(
    r"/internal/v1/index-documents/(?P<source_type>PRODUCT|FAQ)(?:/(?P<id>[0-9a-f-]{36}))?"
)


class FakeCoreApiClient(CoreApiClient):
    def __init__(
        self, catalog_path: Path = DEFAULT_CATALOG, faqs_path: Path = DEFAULT_FAQS
    ) -> None:
        products = json.loads(catalog_path.read_text(encoding="utf-8"))["products"]
        faqs = json.loads(faqs_path.read_text(encoding="utf-8"))["faqs"]
        self._by_slug: dict[str, dict[str, Any]] = {p["slug"]: p for p in products}
        self._by_id: dict[str, dict[str, Any]] = {p["id"]: p for p in products}
        self._faqs_by_id: dict[str, dict[str, Any]] = {f["id"]: f for f in faqs}
        self.calls: list[tuple[str, str, str | None]] = []  # for assertions in tests

    async def request(
        self, method: str, path: str, token: str | None, json: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.calls.append((method.upper(), path, token))
        url = urlsplit(path)
        if method.upper() == "GET" and url.path == "/products":
            return self._list_products(parse_qs(url.query))
        match = _SLUG_PATH.fullmatch(url.path)
        if method.upper() == "GET" and match:
            return self._product_by_slug(match["slug"])
        raise NotImplementedError(
            f"FakeCoreApiClient does not implement {method.upper()} {path} yet"
        )

    async def internal(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("INTERNAL", path, None))
        match = _INDEX_DOCUMENTS.fullmatch(path)
        if match is None:
            raise NotImplementedError(f"FakeCoreApiClient does not implement internal {path} yet")
        source_type, doc_id = match["source_type"], match["id"]
        if doc_id is None:
            source = self._by_id if source_type == "PRODUCT" else self._faqs_by_id
            return {"ids": list(source)}
        if source_type == "PRODUCT" and doc_id in self._by_id:
            return _product_index_document(self._by_id[doc_id])
        if source_type == "FAQ" and doc_id in self._faqs_by_id:
            return _faq_index_document(self._faqs_by_id[doc_id])
        raise AppError("NOT_FOUND", f"{source_type} {doc_id} not found")

    def _product_by_slug(self, slug: str) -> dict[str, Any]:
        product = self._by_slug.get(slug)
        if product is None:
            raise AppError("NOT_FOUND", f"Product {slug!r} not found")
        return product

    def _list_products(self, query: dict[str, list[str]]) -> dict[str, Any]:
        if "ids" in query:
            ids = [i for i in query["ids"][0].split(",") if i]
            if len(ids) > MAX_IDS:
                raise AppError(
                    "VALIDATION_ERROR", errors=[FieldError("ids", f"at most {MAX_IDS} ids")]
                )
            products = [self._by_id[i] for i in ids if i in self._by_id]  # unknown ids skipped
        else:
            products = [p for p in self._by_id.values() if p["visible"]]
        params = {key: values[0] for key, values in query.items()}
        items = [p for p in products if _matches(p, params)]
        if "page_size" in params:
            items = items[: int(params["page_size"])]
        return {"items": items, "page": 1, "page_size": len(items), "total": len(items)}


def _matches(product: dict[str, Any], params: dict[str, str]) -> bool:
    if "category" in params and product["category"] != params["category"]:
        return False
    price = product["price"] if product["sale_price"] is None else product["sale_price"]
    if "price_min" in params and price < int(params["price_min"]):
        return False
    if "price_max" in params and price > int(params["price_max"]):
        return False
    variants = [
        v
        for v in product["variants"]
        if ("color" not in params or v["color"].casefold() == params["color"].casefold())
        and ("size" not in params or v["size"].casefold() == params["size"].casefold())
        and (params.get("in_stock") != "true" or v["in_stock"])
    ]
    return bool(variants)


def _product_index_document(product: dict[str, Any]) -> dict[str, Any]:
    colors = list(dict.fromkeys(v["color"] for v in product["variants"]))  # distinct, in order
    return {
        "source_type": "PRODUCT",
        "id": product["id"],
        "visible": product["visible"],
        "name": product["name"],
        "name_vi": product["name_vi"],
        "category": product["category"],
        "material": product["material"],
        "description": product["description"],
        "colors": colors,
    }


def _faq_index_document(faq: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_type": "FAQ",
        "id": faq["id"],
        "visible": faq["active"],
        "kind": faq["kind"],
        "question": faq["question"],
        "answer": faq["answer"],
    }

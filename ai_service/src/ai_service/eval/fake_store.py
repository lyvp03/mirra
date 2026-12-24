"""State and read views of the fake core (docs/plans/fixtures.md).

Loads the fixtures once per instance, so every fake starts from the same data and can change it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
LOW_STOCK_THRESHOLD = 3

SETTINGS: dict[str, Any] = {  # keys and defaults of B5 7-2
    "tryon.enabled": True,
    "tryon.daily_image_quota": 5,
    "tryon.daily_video_quota": 2,
    "tryon.terms_version": "2026-12",
    "photo.retention_days": 30,
    "webcam.enabled": True,
    "webcam.session_seconds": 20,
    "webcam.daily_sessions": 1,
    "webcam.budget_seconds": 250,
    "ai.budget_usd_month": 100,
    "chat.guest_session_limit": 20,
    "chat.customer_daily_limit": 50,
    "chat.staff_daily_limit": 200,
    "chat.action_ttl_minutes": 10,
    "chat.conversation_idle_days": 7,
    "inventory.low_stock_threshold": LOW_STOCK_THRESHOLD,
    "order.payment_timeout_minutes": 15,
    "order.guest_link_days": 7,
    "shipping.warehouse_location": {"lat": 20.975, "lng": 105.864},
    "shipping.road_factor": 1.3,
    "shipping.tiers": [
        {"max_km": 10, "fee": 18_000},
        {"max_km": 30, "fee": 25_000},
        {"max_km": 150, "fee": 30_000},
        {"max_km": 500, "fee": 35_000},
        {"max_km": None, "fee": 40_000},
    ],
    "shipping.weight_surcharge": {"free_grams": 1000, "step_grams": 500, "fee_per_step": 5000},
    "shipping.free_rules": [
        {"min_subtotal": 499_000, "max_km": 30},
        {"min_subtotal": 799_000, "max_km": None},
    ],
    # ADR 0046: the shop's contact channels, empty until the Admin sets them.
    "support.phone": "",
    "support.zalo": "",
    "support.email": "",
    "support.hours": "",
}


def effective_price(product: dict[str, Any]) -> int:
    return product["price"] if product["sale_price"] is None else product["sale_price"]


class FakeStore:
    def __init__(self, directory: Path = FIXTURES_DIR) -> None:
        def load(name: str) -> dict[str, Any]:
            return json.loads((directory / name).read_text(encoding="utf-8"))

        catalog, orders = load("catalog.json"), load("orders.json")
        self.categories: dict[str, dict[str, Any]] = {c["slug"]: c for c in catalog["categories"]}
        self.size_charts: dict[str, dict[str, Any]] = catalog["size_charts"]
        self.products: dict[str, dict[str, Any]] = {p["id"]: p for p in catalog["products"]}
        self.slugs: dict[str, dict[str, Any]] = {p["slug"]: p for p in catalog["products"]}
        self.variants: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
            v["id"]: (p, v) for p in catalog["products"] for v in p["variants"]
        }
        self.faqs: dict[str, dict[str, Any]] = {f["id"]: f for f in load("faqs.json")["faqs"]}
        self.users: dict[str, dict[str, Any]] = {u["id"]: u for u in load("users.json")["users"]}
        self.orders: list[dict[str, Any]] = orders["orders"]
        self.carts: dict[str, list[dict[str, Any]]] = orders["carts"]
        # B4 `inventory_ledger` rows written while the fake runs (roadmap C7): the fixture orders
        # were placed "in the past" without ledger rows, as scripts/contract_core.py inserts them.
        self.ledger: list[dict[str, Any]] = []

    def user_by_key(self, key: str) -> dict[str, Any]:
        return next(u for u in self.users.values() if u["key"] == key)

    # ------------------------------------------------------------------ catalog views

    def product_card(self, product: dict[str, Any]) -> dict[str, Any]:
        """A list item: stock is only `in_stock` (B5 3-2), and there is no size chart."""
        price = effective_price(product)
        hidden_fields = {"variants", "size_chart", "status"}
        return {
            **{k: v for k, v in product.items() if k not in hidden_fields},
            "variants": [
                {
                    "id": v["id"],
                    "color": v["color"],
                    "color_hex": v["color_hex"],
                    "size": v["size"],
                    "in_stock": v["stock"] > 0,
                    "effective_price": price,
                }
                for v in product["variants"]
            ],
        }

    def product_detail(self, product: dict[str, Any]) -> dict[str, Any]:
        """A product page: the card plus its size chart and, per variant, `low_stock`: the
        stock when it is 1 to the threshold, else None (ADR 0016)."""
        card = self.product_card(product)
        threshold = SETTINGS["inventory.low_stock_threshold"]
        stocks = (v["stock"] for v in product["variants"])
        chart = product["size_chart"]
        return {
            **card,
            "variants": [
                {**shown, "low_stock": stock if 0 < stock <= threshold else None}
                for shown, stock in zip(card["variants"], stocks, strict=True)
            ],
            "size_chart": self.size_charts[chart] if chart else None,
        }

    def variant_info(self, variant_id: str) -> dict[str, Any] | None:
        """One item of GET /internal/v1/variants (B5 4-2)."""
        found = self.variants.get(variant_id)
        if found is None:
            return None
        product, variant = found
        slot = self.categories[product["category"]]["slot"]
        return {
            "variant_id": variant_id,
            "product_id": product["id"],
            "product_name": product["name"],
            "slot": slot,
            "color": variant["color"],
            "size": variant["size"],
            "effective_price": effective_price(product),
            "in_stock": variant["stock"] > 0,
            "published": product["status"] == "PUBLISHED",
            "try_on_enabled": product["try_on_enabled"],
            "tryon_image_url": _tryon_image(product, variant["color"], slot),
        }

    def index_document(self, source_type: str, doc_id: str) -> dict[str, Any] | None:
        """Body of GET /internal/v1/index-documents/{source_type}/{id} (ADR 0004)."""
        if source_type == "PRODUCT" and doc_id in self.products:
            product = self.products[doc_id]
            return {
                "source_type": "PRODUCT",
                "id": doc_id,
                "visible": product["status"] == "PUBLISHED",
                "name": product["name"],
                "name_vi": product["name_vi"],
                "category": self.categories[product["category"]]["name"],
                "material": product["material"],
                "description": product["description"],
                "colors": list(dict.fromkeys(v["color"] for v in product["variants"])),
            }
        if source_type == "FAQ" and doc_id in self.faqs:
            faq = self.faqs[doc_id]
            return {
                "source_type": "FAQ",
                "id": doc_id,
                "visible": faq["active"],
                "kind": faq["kind"],
                "question": faq["question"],
                "answer": faq["answer"],
            }
        return None


def _tryon_image(product: dict[str, Any], color: str, slot: str) -> str | None:
    """ADR 0003: the FLAT_LAY image of the colour, else the MODEL image with the lowest position."""
    if slot == "ACCESSORY":
        return None
    images = [i for i in product["images"] if i["color"] in (None, color)]
    images.sort(key=lambda i: (i["kind"] != "FLAT_LAY", i["position"]))
    return images[0]["url"] if images else None

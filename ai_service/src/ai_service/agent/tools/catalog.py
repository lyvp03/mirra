"""Catalog tools: search_products, get_product, faq_policy, start_tryon (B7 4-4, 4-5).

Conventions (B7 4-3): slugs only, at most 8 items, descriptions cut to 200 characters, ratings as
numbers only. Prices and stock always come fresh from core; the vector index only picks candidates.
"""

from __future__ import annotations

from typing import Any, ClassVar
from urllib.parse import quote, urlencode
from uuid import UUID

from pydantic import BaseModel, Field

from ai_service.agent.tools.base import AgentTool, CoreBackedTool, ToolRuntime
from ai_service.domain.cards import ProductCardItem, ProductsCard, ToolResult
from ai_service.domain.guardrail import free_text
from ai_service.domain.search import ProductSearch, SearchFilters, SourceType

SEMANTIC_CANDIDATES = 30  # B7 4-5: without filters, the top 30 search_documents
# ADR 0036: with filters core lists what passes them, page by page, and the index ranks that.
FILTERED_PAGE_SIZE = 100  # core's largest page
FILTERED_MAX_PAGES = 5
FAQ_TOP_K = 3
DESCRIPTION_CHARS = 200
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
NO_PRODUCT = "Không tìm thấy sản phẩm phù hợp còn hàng."
NO_FAQ = "Không tìm thấy thông tin phù hợp trong chính sách của cửa hàng."
NO_NUL = r"^[^\x00]*$"  # core refuses a NUL character: Postgres cannot store it


def vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + "đ"


def _stock(product: dict[str, Any]) -> str:
    """Sizes per colour, in core's order (B7 4-4: colour x size, in stock or not).

    Only what core gives: whether a variant can be bought, and on a product page how few are
    left (`low_stock`); never a stock count of its own.
    """
    by_color: dict[str, list[dict[str, Any]]] = {}
    for variant in product.get("variants", []):
        by_color.setdefault(variant["color"], []).append(variant)
    if not by_color:
        return "hết hàng"
    parts = []
    for color, variants in by_color.items():
        left = [
            f"{v['size']} (còn {v['low_stock']} chiếc)" if v.get("low_stock") else v["size"]
            for v in variants
            if v.get("in_stock")
        ]
        gone = [v["size"] for v in variants if not v.get("in_stock")]
        if not left:
            parts.append(f"màu {color}: hết hàng")
            continue
        text = f"màu {color}: còn size {', '.join(left)}"
        parts.append(f"{text}, hết size {', '.join(gone)}" if gone else text)
    return "; ".join(parts)


def card_item(product: dict[str, Any]) -> ProductCardItem:
    images = product.get("images") or []
    sale_price = product.get("sale_price")
    return ProductCardItem(
        product_id=product["id"],
        slug=product["slug"],
        name=product["name"],
        thumbnail_url=images[0]["url"] if images else "",
        price=product["price"] if sale_price is None else sale_price,
        original_price=product["price"],
        sale_price=sale_price,
        in_stock=any(v.get("in_stock") for v in product.get("variants", [])),
        try_on_enabled=product["try_on_enabled"],
    )


def _price_text(product: dict[str, Any]) -> str:
    text = vnd(product["price"])
    if product.get("sale_price") is not None:
        text += f", giá khuyến mãi {vnd(product['sale_price'])}"
    return text


def describe(product: dict[str, Any]) -> str:
    line = (
        f"- {product['name']} (slug: {product['slug']}): {_price_text(product)}; {_stock(product)}"
    )
    if product.get("rating_count"):  # numbers only, never review text (B7 4-3)
        line += f"; đánh giá {product['rating_avg']}/5 ({product['rating_count']} lượt)"
    if product.get("material"):
        line += f"; chất liệu: {free_text(product['material'])}"
    description = (product.get("description") or "")[:DESCRIPTION_CHARS]
    return f"{line}. {free_text(description)}" if description else line


class SearchProductsArgs(BaseModel):
    # B7 5-5: argument descriptions carry Vietnamese example values, as the user types them.
    query: str = Field(
        "",
        max_length=200,
        description='the user\'s description in their words, e.g. "đầm đi tiệc nhẹ nhàng"',
    )
    # Lengths of core's GET /products, which answers 422 beyond them (core_api api/catalog.py).
    category: str | None = Field(
        None,
        max_length=500,
        pattern=NO_NUL,
        # Every slug of the shop, and when to set one: without "tui-xach" the model searched
        # bags by words alone and got the dress they were for, and other dresses, back.
        description=(
            'category slug, to get one kind of item only, e.g. "dam-vay-lien", '
            '"ao-so-mi-ao-kieu", "ao-thun-croptop", "ao-len-cardigan", "ao-khoac", "quan", '
            '"chan-vay", "jumpsuit", "giay-dep", "tui-xach". Set it whenever the user asks for '
            "one kind of item, also when it must go with a product they already chose: for "
            '"túi nào hợp với váy này" use "tui-xach" and keep the name of that product out of '
            "query"
        ),
    )
    color: str | None = Field(
        None, max_length=50, pattern=NO_NUL, description='color in Vietnamese, e.g. "Kem", "Đen"'
    )
    size: str | None = Field(
        None, max_length=10, pattern=NO_NUL, description='size, e.g. "S", "M", "L"'
    )
    price_min: int | None = Field(None, ge=0, description="minimum price in VND, e.g. 200000")
    price_max: int | None = Field(
        None, ge=0, description='maximum price in VND, "dưới 1 triệu" = 1000000'
    )
    # Core's filters of ADR 0016; ADR 0020 hands them to the model.
    on_sale: bool = Field(
        False, description='only products on promotion now, e.g. "đang giảm giá", "đang sale"'
    )
    try_on: bool = Field(
        False, description='only products that can be tried on with AI, e.g. "thử đồ được"'
    )
    limit: int = Field(5, ge=1, le=8, description="number of products to return, 1-8")

    def core_filters(self) -> dict[str, str]:
        filters = {
            "category": self.category,
            "color": self.color,
            "size": self.size,
            "price_min": self.price_min,
            "price_max": self.price_max,
            "on_sale": "true" if self.on_sale else None,
            "try_on": "true" if self.try_on else None,
        }
        return {key: str(value) for key, value in filters.items() if value is not None}


class SearchProductsTool(CoreBackedTool):
    name: ClassVar[str] = "search_products"
    label: ClassVar[str] = "Đang tìm sản phẩm"
    description: ClassVar[str] = (  # the B7 5-5 example, verbatim
        "Find products in the Mirra catalog by a natural-language description and optional "
        "filters. Use it when the user describes what they want or asks for options. Do not use "
        "it for one known product (use get_product with its slug). Returns up to 8 products with "
        "current price and stock."
    )
    args_schema: ClassVar[type[BaseModel]] = SearchProductsArgs

    def __init__(self, core: Any, search: ProductSearch) -> None:
        super().__init__(core)
        self._search = search

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, SearchProductsArgs)
        filters = args.core_filters()
        params = {**filters, "in_stock": "true"}
        if args.query.strip() and filters:
            products = await self._filter_then_rank(args, params, runtime)
        elif args.query.strip():
            hits = await self._search.search(
                args.query, SearchFilters(SourceType.PRODUCT), SEMANTIC_CANDIDATES
            )
            if not hits:
                return ToolResult(content=NO_PRODUCT)
            order = [hit.source_id for hit in hits]
            # All candidates in one page: core's default page of 20 could cut off good matches.
            page = {"ids": ",".join(str(i) for i in order), "page_size": str(SEMANTIC_CANDIDATES)}
            params = {**page, **params}
            products = await self._get_products(params, runtime)
            rank = {source_id: n for n, source_id in enumerate(order)}
            products.sort(key=lambda p: rank.get(UUID(p["id"]), len(rank)))  # semantic order
        else:
            products = await self._get_products({**params, "page_size": str(args.limit)}, runtime)
        products = products[: args.limit]
        if not products:
            return ToolResult(content=NO_PRODUCT)
        return ToolResult(
            content="\n".join(describe(p) for p in products),
            card=ProductsCard(items=[card_item(p) for p in products]),
        )

    async def _filter_then_rank(
        self, args: SearchProductsArgs, params: dict[str, str], runtime: ToolRuntime
    ) -> list[dict[str, Any]]:
        """Everything core's filters keep, the closest to the query first (ADR 0036)."""
        products: list[dict[str, Any]] = []
        for page in range(1, FILTERED_MAX_PAGES + 1):
            paging = {"page_size": str(FILTERED_PAGE_SIZE), "page": str(page)}
            listed = await self._get_products({**params, **paging}, runtime)
            products += listed
            if len(listed) < FILTERED_PAGE_SIZE:
                break
        if len(products) < 2:
            return products  # nothing to rank: save the embedding
        kept = frozenset(UUID(p["id"]) for p in products)
        hits = await self._search.search(
            args.query, SearchFilters(SourceType.PRODUCT, kept), args.limit
        )
        rank = {hit.source_id: n for n, hit in enumerate(hits)}
        # A product the index does not have (yet) still passes the filters: it goes last.
        products.sort(key=lambda p: rank.get(UUID(p["id"]), len(rank)))
        return products

    async def _get_products(
        self, params: dict[str, str], runtime: ToolRuntime
    ) -> list[dict[str, Any]]:
        path = f"/products?{urlencode(params, quote_via=quote, safe=',')}"
        page = await self._core.request("GET", path, runtime.context.access_token)
        return list(page["items"])


class GetProductArgs(BaseModel):
    slug: str = Field(
        pattern=SLUG_PATTERN, max_length=200, description='product slug, e.g. "lily-mini-dress"'
    )


class GetProductTool(CoreBackedTool):
    name: ClassVar[str] = "get_product"
    label: ClassVar[str] = "Đang xem chi tiết sản phẩm"
    description: ClassVar[str] = (
        "Get one product's details, current price, and the colors and sizes in stock, by its "
        "slug. Use it when the user asks about one product whose slug you know: the product they "
        "are viewing, or one they call by its name (its slug is that name in lower case with "
        "hyphens). Do not use it to browse or compare options (use search_products)."
    )
    args_schema: ClassVar[type[BaseModel]] = GetProductArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, GetProductArgs)
        product = await self._core.request(
            "GET", f"/products/{args.slug}", runtime.context.access_token
        )
        return ToolResult(content=describe(product), card=ProductsCard(items=[card_item(product)]))


class FaqPolicyArgs(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=500,
        description='the policy question in the user\'s words, e.g. "phí ship bao nhiêu"',
    )


class FaqPolicyTool(AgentTool):
    name: ClassVar[str] = "faq_policy"
    label: ClassVar[str] = "Đang tra cứu chính sách"
    description: ClassVar[str] = (
        "Look up Mirra's store policies and FAQs: returns and exchanges, shipping fees and "
        "delivery times, payment methods, how to choose a size. Use it for any policy question. "
        "Do not use it for a product's price or stock (use search_products or get_product)."
    )
    args_schema: ClassVar[type[BaseModel]] = FaqPolicyArgs

    def __init__(self, search: ProductSearch) -> None:
        self._search = search

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, FaqPolicyArgs)
        hits = await self._search.search(args.question, SearchFilters(SourceType.FAQ), FAQ_TOP_K)
        if not hits:
            return ToolResult(content=NO_FAQ)
        return ToolResult(content="\n\n".join(hit.content for hit in hits))


class StartTryonArgs(BaseModel):
    slug: str = Field(
        pattern=SLUG_PATTERN, max_length=200, description='product slug, e.g. "lily-mini-dress"'
    )
    color: str = Field(min_length=1, max_length=50, description='color to try on, e.g. "Kem"')


class StartTryonTool(CoreBackedTool):
    name: ClassVar[str] = "start_tryon"
    label: ClassVar[str] = "Đang mở thử đồ"
    description: ClassVar[str] = (
        "Open the virtual try-on box for one product in one color. Use it when the customer asks "
        'to try an item on, e.g. "cho mình thử cái này". Do not use it for a whole outfit set '
        "(the set card has its own try-on button) or for shoes and bags."
    )
    args_schema: ClassVar[type[BaseModel]] = StartTryonArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, StartTryonArgs)
        product = await self._core.request(
            "GET", f"/products/{args.slug}", runtime.context.access_token
        )
        if not product["try_on_enabled"]:  # BR15; accessories never are (ADR 0003)
            return ToolResult(content=f"{product['name']} chưa hỗ trợ thử đồ.")
        colors = list(dict.fromkeys(v["color"] for v in product["variants"]))
        color = next((c for c in colors if c.casefold() == args.color.casefold()), None)
        if color is None:
            options = ", ".join(colors)
            return ToolResult(
                content=f"{product['name']} không có màu {args.color}. Các màu: {options}."
            )
        # ADR 0003: the colour needs a reference image, its own or one shared by all colours.
        if not any(i["color"] in (None, color) for i in product["images"]):
            return ToolResult(content=f"Màu {color} chưa có ảnh để thử đồ.")
        card = ProductsCard(items=[card_item(product)], action="open_tryon")
        return ToolResult(content=f"Đã mở hộp thử đồ {product['name']}, màu {color}.", card=card)

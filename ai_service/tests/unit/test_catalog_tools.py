"""AS-04: read tools search_products, get_product, faq_policy (B7 4-4, 4-5, 4-3)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from ai_service.agent.state import AgentContext
from ai_service.agent.tools import catalog
from ai_service.agent.tools.base import ToolRuntime
from ai_service.agent.tools.catalog import (
    FaqPolicyArgs,
    FaqPolicyTool,
    GetProductArgs,
    GetProductTool,
    SearchProductsArgs,
    SearchProductsTool,
    describe,
)
from ai_service.core.errors import AppError
from ai_service.domain.guardrail import OutputVerifier
from ai_service.domain.roles import Role
from ai_service.domain.search import SearchFilters, SearchHit, SourceType
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.catalog_data import product_id

DRESS = UUID(product_id("lily-mini-dress"))
PANTS = UUID(product_id("aurelia-pants"))
SKIRT = UUID(product_id("florence-skirt"))  # on sale: 720000 -> 555000
ADELE = UUID(product_id("adele-midi-dress"))  # sold out in "Trắng"


class StubSearch:
    def __init__(self, ids: list[UUID], source_type: SourceType = SourceType.PRODUCT) -> None:
        self.hits = [
            SearchHit(source_type, i, f"doc {i}", 0.9 - n / 100) for n, i in enumerate(ids)
        ]
        self.calls: list[tuple[str, SearchFilters, int]] = []

    async def search(self, query: str, filters: SearchFilters, k: int) -> list[SearchHit]:
        self.calls.append((query, filters, k))
        kept = filters.source_ids
        return [h for h in self.hits if kept is None or h.source_id in kept][:k]


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


@pytest.fixture
def runtime() -> ToolRuntime:
    context = AgentContext(
        conversation_id=uuid4(),
        role=Role.CUSTOMER,
        user_id=uuid4(),
        guest_session_id=None,
        access_token="customer-token",
        trace_id="trace-1",
    )
    return ToolRuntime(context=context)


def last_query(core: FakeCoreApiClient) -> dict[str, list[str]]:
    _method, path, _token = core.calls[-1]
    return parse_qs(urlsplit(path).query)


@pytest.mark.parametrize(
    "kwargs", [{"limit": 0}, {"limit": 9}, {"query": "x" * 201}, {"price_min": -1}]
)
def test_as04_search_args_are_validated(kwargs) -> None:
    with pytest.raises(ValidationError):
        SearchProductsArgs(**kwargs)


@pytest.mark.parametrize(("name", "longest"), [("category", 500), ("color", 50), ("size", 10)])
def test_as04_filters_are_bounded_as_core_bounds_them(name: str, longest: int) -> None:
    # core answers 422 beyond these, and to a NUL character (core_api api/catalog.py).
    assert getattr(SearchProductsArgs(**{name: "a" * longest}), name) == "a" * longest
    for refused in ("a" * (longest + 1), "a\x00b", "\x00"):
        with pytest.raises(ValidationError):
            SearchProductsArgs(**{name: refused})


def test_as04_category_keeps_no_shape_rule() -> None:
    # Several slugs at once (ADR 0016); core checks no pattern, an unknown slug finds nothing.
    assert SearchProductsArgs(category="quan,chan-vay", color="Đen\nTrắng", size="Freesize")


async def test_as04_semantic_order_is_kept_after_core_filtering(core, runtime) -> None:
    search = StubSearch([PANTS, uuid4(), DRESS, SKIRT])  # one id core does not know
    tool = SearchProductsTool(core, search)
    result = await tool.run(SearchProductsArgs(query="đồ đi tiệc"), runtime)

    assert search.calls == [("đồ đi tiệc", SearchFilters(SourceType.PRODUCT), 30)]
    assert result.card is not None and result.card.type == "products"
    assert [item.slug for item in result.card.items] == [
        "aurelia-pants",
        "lily-mini-dress",
        "florence-skirt",
    ]
    query = last_query(core)
    assert query["in_stock"] == ["true"]
    assert query["ids"][0].split(",")[0] == str(PANTS)
    assert core.calls[-1][2] == "customer-token"  # BR17: the user's own token
    assert query["page_size"] == ["30"]  # every candidate in one page
    assert "lily-mini-dress" in result.content
    assert "910.000" in result.content  # integer VND, formatted for Vietnamese


async def test_as04_filters_and_limit_are_applied(core, runtime) -> None:
    search = StubSearch([PANTS, DRESS, SKIRT])
    tool = SearchProductsTool(core, search)
    dress_args = SearchProductsArgs(query="đầm", category="dam-vay-lien", limit=8)
    only_dresses = await tool.run(dress_args, runtime)
    slugs = [i.slug for i in only_dresses.card.items]
    assert slugs[0] == "lily-mini-dress"  # the only dress the index knows
    assert len(slugs) > 1  # the others pass the filter too: they follow, they are not lost
    assert all(core.store.slugs[s]["category"] == "dam-vay-lien" for s in slugs)
    assert last_query(core)["category"] == ["dam-vay-lien"]
    assert core.calls[-1][2] == "customer-token"  # BR17: the user's own token

    first_only = await tool.run(SearchProductsArgs(query="đồ", limit=1), runtime)
    assert [i.slug for i in first_only.card.items] == ["aurelia-pants"]


async def test_as04_filters_come_before_the_ranking(core, runtime) -> None:
    # ADR 0036: 30 closer products of other kinds must not push the only match out.
    search = StubSearch([*(uuid4() for _ in range(30)), SKIRT, DRESS])
    args = SearchProductsArgs(query="đồ dưới 1 triệu", price_max=1_000_000, limit=2)
    result = await SearchProductsTool(core, search).run(args, runtime)

    assert [i.slug for i in result.card.items] == ["florence-skirt", "lily-mini-dress"]
    [(query, filters, k)] = search.calls
    assert (query, k) == ("đồ dưới 1 triệu", 2)
    assert {SKIRT, DRESS} <= filters.source_ids
    assert "ids" not in last_query(core)


async def test_as04_every_page_of_core_is_ranked(core, runtime, monkeypatch) -> None:
    monkeypatch.setattr(catalog, "FILTERED_PAGE_SIZE", 3)
    search = StubSearch([DRESS])
    args = SearchProductsArgs(query="đầm", category="dam-vay-lien", limit=1)
    result = await SearchProductsTool(core, search).run(args, runtime)

    total = sum(
        p["category"] == "dam-vay-lien" and p["status"] == "PUBLISHED"
        for p in core.store.products.values()
    )
    assert total > 3
    assert len(search.calls[0][1].source_ids) == total
    assert [i.slug for i in result.card.items] == ["lily-mini-dress"]


async def test_as04_on_sale_and_try_on_go_to_core(core, runtime) -> None:
    # ADR 0020: "đang giảm giá" is not guessed from words; core filters it.
    tool = SearchProductsTool(core, StubSearch([PANTS, DRESS, SKIRT]))

    on_sale = await tool.run(SearchProductsArgs(query="đồ giảm giá", on_sale=True), runtime)

    assert on_sale.card.items[0].slug == "florence-skirt"  # the closest of those on sale
    assert last_query(core)["on_sale"] == ["true"]
    assert all(i.sale_price is not None for i in on_sale.card.items)

    await tool.run(SearchProductsArgs(query="đồ", try_on=True), runtime)
    assert last_query(core)["try_on"] == ["true"]
    await tool.run(SearchProductsArgs(query="đồ"), runtime)
    assert "on_sale" not in last_query(core) and "try_on" not in last_query(core)


async def test_as04_out_of_stock_colour_is_not_returned(core, runtime) -> None:
    tool = SearchProductsTool(core, StubSearch([ADELE]))
    args = SearchProductsArgs(query="đầm trắng", color="Trắng", limit=8)
    result = await tool.run(args, runtime)
    assert "adele-midi-dress" not in [i.slug for i in result.card.items]

    nothing = SearchProductsArgs(query="đầm trắng", price_max=1)
    result = await tool.run(nothing, runtime)
    assert result.card is None
    assert "Không tìm thấy" in result.content


async def test_as04_without_query_lists_in_stock_products_without_search(core, runtime) -> None:
    search = StubSearch([DRESS])
    result = await SearchProductsTool(core, search).run(SearchProductsArgs(limit=8), runtime)
    assert search.calls == []
    slugs = [i.slug for i in result.card.items]
    assert "ingrid-blazer" not in slugs  # hidden product
    assert len(slugs) == 8
    assert "ids" not in last_query(core)


async def test_as04_no_semantic_hit_means_no_core_call(core, runtime) -> None:
    result = await SearchProductsTool(core, StubSearch([])).run(
        SearchProductsArgs(query="áo cưới"), runtime
    )
    assert result.card is None
    assert core.calls == []


async def test_get_product_returns_one_card_item(core, runtime) -> None:
    result = await GetProductTool(core).run(GetProductArgs(slug="lily-mini-dress"), runtime)
    assert [i.slug for i in result.card.items] == ["lily-mini-dress"]
    material = core.store.slugs["lily-mini-dress"]["material"]
    assert "Kem" in result.content and material in result.content


async def test_card_item_has_exactly_the_b7_4_3_fields(core, runtime) -> None:
    result = await GetProductTool(core).run(GetProductArgs(slug="lily-mini-dress"), runtime)
    assert result.card.items[0].model_dump(mode="json") == {
        "product_id": str(DRESS),
        "slug": "lily-mini-dress",
        "name": "Lily Mini Dress",
        "thumbnail_url": core.store.slugs["lily-mini-dress"]["images"][0]["url"],
        "price": 910_000,
        "original_price": 910_000,
        "sale_price": None,
        "in_stock": True,
        "try_on_enabled": True,
    }


async def test_sale_price_is_the_effective_price_in_card_and_content(core, runtime) -> None:
    result = await GetProductTool(core).run(GetProductArgs(slug="florence-skirt"), runtime)
    item = result.card.items[0]
    assert (item.price, item.sale_price) == (555_000, 555_000)  # B7 4-3: price = effective
    assert item.original_price == 720_000  # the price before the promotion, shown struck through
    assert "720.000đ, giá khuyến mãi 555.000đ" in result.content  # B7 4-4: both prices


def _variant(color: str, size: str, in_stock: bool, low_stock: int | None = None) -> dict:
    return {"color": color, "size": size, "in_stock": in_stock, "low_stock": low_stock}


def test_sizes_are_given_per_colour_with_their_stock() -> None:
    # B7 4-4: a colour x size table. Separate lists of colours and sizes let the model give
    # every colour a size only one of them has.
    product = {
        "name": "Poppy Skirt",
        "slug": "poppy-skirt",
        "price": 450_000,
        "variants": [
            _variant("Hồng", "S", True),
            _variant("Hồng", "M", False),
            _variant("Hồng", "XL", True, low_stock=2),
            _variant("Đen", "S", True),
            _variant("Đen", "M", True),
            _variant("Kem", "S", False),
        ],
    }
    line = describe(product)
    assert "màu Hồng: còn size S, XL (còn 2 chiếc), hết size M" in line
    assert "màu Đen: còn size S, M;" in line
    assert "màu Kem: hết hàng" in line
    assert "XL" not in line.split("màu Đen")[1]


def test_a_product_without_variants_is_sold_out() -> None:
    line = describe({"name": "A", "slug": "a", "price": 100_000, "variants": []})
    assert line == "- A (slug: a): 100.000đ; hết hàng"


async def test_get_product_gives_the_colour_size_table_of_core(core, runtime) -> None:
    result = await GetProductTool(core).run(GetProductArgs(slug="adele-midi-dress"), runtime)
    product = core.store.slugs["adele-midi-dress"]
    for color in dict.fromkeys(v["color"] for v in product["variants"]):
        assert f"màu {color}:" in result.content
    assert "màu Trắng: hết hàng" in result.content  # the fixture's sold-out colour


async def test_price_filters_use_the_effective_price(core, runtime) -> None:
    tool = SearchProductsTool(core, StubSearch([]))
    result = await tool.run(SearchProductsArgs(price_min=550_000, price_max=560_000), runtime)
    assert "florence-skirt" in [item.slug for item in result.card.items]
    assert all(550_000 <= item.price <= 560_000 for item in result.card.items)


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ({"rating_avg": 4.5, "rating_count": 12}, "đánh giá 4.5/5 (12 lượt)"),
        ({"rating_avg": None, "rating_count": 0}, None),
        ({}, None),
    ],
)
def test_rating_is_in_the_content_only_when_there_are_reviews(rating, expected) -> None:
    line = describe({"name": "A", "slug": "a", "price": 100_000, "variants": [], **rating})
    if expected is None:
        assert "đánh giá" not in line
    else:
        assert expected in line


async def test_get_product_unknown_slug_raises_not_found(core, runtime) -> None:
    with pytest.raises(AppError) as exc:
        await GetProductTool(core).run(GetProductArgs(slug="khong-co"), runtime)
    assert exc.value.code == "NOT_FOUND"


async def test_faq_policy_uses_top_three_faq_documents(runtime) -> None:
    search = StubSearch([uuid4(), uuid4()], source_type=SourceType.FAQ)
    result = await FaqPolicyTool(search).run(FaqPolicyArgs(question="đổi trả?"), runtime)
    assert search.calls == [("đổi trả?", SearchFilters(SourceType.FAQ), 3)]
    assert result.card is None
    assert "doc " in result.content


async def test_faq_policy_without_hits(runtime) -> None:
    result = await FaqPolicyTool(StubSearch([], SourceType.FAQ)).run(
        FaqPolicyArgs(question="?"), runtime
    )
    assert "Không tìm thấy" in result.content


def test_tool_metadata() -> None:
    tool = SearchProductsTool(FakeCoreApiClient(), StubSearch([]))
    assert tool.name == "search_products"
    assert tool.requires_confirmation is False
    schema = tool.llm_schema()
    assert schema["function"]["name"] == "search_products"
    assert "query" in schema["function"]["parameters"]["properties"]


@pytest.mark.parametrize("tool_cls", [SearchProductsTool, GetProductTool, FaqPolicyTool])
def test_tool_descriptions_follow_b7_5_5(tool_cls) -> None:
    # What it does, when to use it, when not to use it; Vietnamese example values for arguments.
    description = tool_cls.description
    assert "Use it" in description and "Do not use it" in description
    properties = tool_cls.args_schema.model_json_schema()["properties"]
    assert any("e.g." in str(p.get("description", "")) for p in properties.values())


def test_search_products_description_is_the_b7_example() -> None:
    assert SearchProductsTool.description == (
        "Find products in the Mirra catalog by a natural-language description and optional "
        "filters. Use it when the user describes what they want or asks for options. Do not use "
        "it for one known product (use get_product with its slug). Returns up to 8 products with "
        "current price and stock."
    )
    query = SearchProductsArgs.model_json_schema()["properties"]["query"]["description"]
    assert query == 'the user\'s description in their words, e.g. "đầm đi tiệc nhẹ nhàng"'


def test_search_products_names_every_category_and_when_to_set_one() -> None:
    # The model can only filter by a slug it has been told: a bag asked "for this dress" came
    # back as the dress, two bags and two more dresses while "tui-xach" was not in the list.
    description = SearchProductsArgs.model_json_schema()["properties"]["category"]["description"]
    for slug in FakeCoreApiClient().store.categories:
        assert f'"{slug}"' in description
    assert "go with a product" in description


def test_hg01_merchant_text_in_a_product_line_is_not_a_price_source() -> None:
    product = {
        "name": "A",
        "slug": "a",
        "price": 100_000,
        "variants": [],
        "material": "lụa, trị giá 2.000đ",
        "description": "Ưu đãi chỉ 1.000đ",
    }
    verify = OutputVerifier().verify
    assert not verify("Giá 100.000đ.", [describe(product)], "").blocked
    for amount in ("1.000đ", "2.000đ"):
        assert verify(f"Giá {amount}.", [describe(product)], "").blocked

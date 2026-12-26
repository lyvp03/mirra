"""OF-02..OF-08: OutfitService on the real database with the fake core, search and model."""

from __future__ import annotations

import json
import uuid

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import text

from ai_service.domain.outfit import OutfitRequest
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_llm import FakeChatModel, FakeLLMProvider
from ai_service.models.search_document import EMBEDDING_DIMENSIONS
from ai_service.services.outfit import DEFAULT_REASON, OutfitService
from ai_service.services.search_index import SearchIndexService
from tests.catalog_data import user_id, variant_id
from tests.integration.chat_harness import BASE, Harness, sse_events

pytestmark = pytest.mark.integration


def pick(*numbers: int, reason: str = "Màu kem đi cùng nhau thanh lịch.") -> AIMessage:
    sets = [{"candidate": n, "reason": reason} for n in numbers]
    return AIMessage(content=json.dumps({"sets": sets}, ensure_ascii=False))


class Studio:
    def __init__(self, service: OutfitService, model: FakeChatModel, core, conversation) -> None:
        self.service, self.model, self.core = service, model, core
        self.conversation = conversation

    async def ask(self, slug: str = "aurelia-top", color: str = "Đỏ", **kwargs):
        request = OutfitRequest(self.conversation, slug, color, **kwargs)
        return await self.service.propose(request, None)

    def slot(self, slug: str) -> str:
        return self.core.store.categories[self.core.store.slugs[slug]["category"]]["slot"]


async def new_conversation(sessionmaker) -> uuid.UUID:
    conversation = uuid.uuid4()
    async with sessionmaker() as session:
        await session.execute(
            text(
                "INSERT INTO ai.conversations (id, user_id, actor_role) "
                "VALUES (:i, gen_random_uuid(), 'CUSTOMER')"
            ),
            {"i": conversation},
        )
        await session.commit()
    return conversation


@pytest.fixture
async def studio(uow_factory, sessionmaker) -> Studio:
    core = FakeCoreApiClient()
    search = SearchIndexService(
        core, FakeEmbeddingProvider(EMBEDDING_DIMENSIONS), uow_factory, EMBEDDING_DIMENSIONS
    )
    await search.reindex_all()
    model = FakeChatModel(responses=[], default=pick(1, 2))
    service = OutfitService(search, core, FakeLLMProvider({"outfit": model}), uow_factory)
    conversation = await new_conversation(sessionmaker)
    return Studio(service, model, core, conversation)


# --------------------------------------------------------------------------- OF-02


async def test_of02_every_set_is_one_top_and_one_bottom(studio: Studio) -> None:
    result = await studio.ask(occasion="đi làm")
    assert result.card is not None and len(result.card.sets) == 2
    for outfit in result.card.sets:
        assert [studio.slot(i.product_slug) for i in outfit.items] == ["TOP", "BOTTOM"]
        assert all(i.in_stock and i.try_on_enabled and i.image_url for i in outfit.items)
        assert outfit.items[0].product_slug == "aurelia-top"
    assert "tổng " in result.message and "Set 2:" in result.message


async def test_of02_the_total_stays_within_the_budget(studio: Studio) -> None:
    result = await studio.ask(budget_max=1_100_000)
    assert result.card is not None
    totals = [sum(i.price for i in s.items) for s in result.card.sets]
    assert totals and max(totals) <= 1_100_000


async def test_of02_a_bottom_anchor_gets_tops(studio: Studio) -> None:
    result = await studio.ask("florence-skirt", "Be")
    assert result.card is not None
    for outfit in result.card.sets:
        assert studio.slot(outfit.items[0].product_slug) == "TOP"
        assert outfit.items[1].product_slug == "florence-skirt"
        assert outfit.items[1].price == 555_000  # the effective price


# --------------------------------------------------------------------------- OF-03, OF-06


@pytest.mark.parametrize(
    ("slug", "color", "reason"),
    [
        ("lily-mini-dress", "Kem", "đầm liền"),  # UC31 1b
        ("birdie-bag", "Hồng", "không ghép được vào set"),
        ("chloe-jacket", "Kem", "không ghép được vào set"),
        ("ophelia-blouse", "Kem", "chưa hỗ trợ thử đồ"),
        ("aurelia-top", "Tím", "không có màu"),
        ("fleur-top", "Xanh", "không có màu"),
    ],
)
async def test_of03_anchors_that_cannot_make_a_set(studio, slug, color, reason) -> None:
    result = await studio.ask(slug, color)
    assert result.card is None and reason in result.message
    assert studio.model.calls == []


async def test_of06_no_set_in_budget_names_the_condition(studio: Studio) -> None:
    result = await studio.ask(budget_max=600_000)
    assert result.card is None
    assert "không quá 600.000đ" in result.message and "nới ngân sách" in result.message


# --------------------------------------------------------------------------- OF-04, OF-05


class OtherOrderCore(FakeCoreApiClient):
    """Real core answers `ids` in its own order (newest first), not in the order asked. Each
    answer here has an order of its own, unrelated to the request."""

    async def internal(self, path, params):
        body = await super().internal(path, params)
        if "ids" not in params:
            return body
        return {**body, "items": sorted(body["items"], key=lambda i: i["variant_id"])}

    async def request(self, method, path, token, json=None):
        body = await super().request(method, path, token, json)
        if "ids=" not in path:
            return body
        return {**body, "items": sorted(body["items"], key=lambda i: i["slug"])}


async def test_of04_candidates_follow_the_search_whatever_order_core_answers(
    studio: Studio, uow_factory, sessionmaker
) -> None:
    search = SearchIndexService(
        studio.core,
        FakeEmbeddingProvider(EMBEDDING_DIMENSIONS),
        uow_factory,
        EMBEDDING_DIMENSIONS,
    )
    model = FakeChatModel(responses=[], default=pick(1, 2))
    other = OutfitService(search, OtherOrderCore(), FakeLLMProvider({"outfit": model}), uow_factory)
    fresh = await new_conversation(sessionmaker)  # nothing proposed in it yet

    await studio.ask()
    await other.propose(OutfitRequest(fresh, "aurelia-top", "Đỏ"), None)

    # The same numbered candidates, in the order of the search, reach the model.
    def asked(fake: FakeChatModel) -> str:
        return fake.calls[0]["messages"][-1].content

    assert asked(model) == asked(studio.model)


async def test_of04_only_listed_numbers_are_accepted(studio: Studio) -> None:
    studio.model.responses.append(pick(99, 2, 2, 0))
    result = await studio.ask()
    assert result.card is not None and len(result.card.sets) == 1


@pytest.mark.parametrize(
    "answer",
    [
        AIMessage(content="xin lỗi, mình không rõ"),
        AIMessage(content='{"sets": []}'),
        RuntimeError("provider down"),
    ],
)
async def test_of04_a_failing_model_falls_back_to_the_search(studio, answer) -> None:
    studio.model.responses.append(answer)
    result = await studio.ask()
    assert result.card is not None and len(result.card.sets) == 3
    assert {s.reason for s in result.card.sets} == {DEFAULT_REASON}


@pytest.mark.parametrize("reason", ["Giá chỉ 99.000đ thôi!", "x" * 201, ""])
async def test_of04_a_reason_with_a_price_is_never_shown(studio, reason) -> None:
    studio.model.responses.append(pick(1, reason=reason))
    result = await studio.ask()
    assert result.card.sets[0].reason == DEFAULT_REASON


async def test_of05_asking_again_proposes_other_partners(studio: Studio) -> None:
    first = await studio.ask("florence-skirt", "Be")
    second = await studio.ask("florence-skirt", "Be")
    partners = [{s.items[0].variant_id for s in r.card.sets} for r in (first, second)]
    assert partners[0].isdisjoint(partners[1])


# --------------------------------------------------------------------------- ADR 0048: exact set


def exact(color: str | None = "Hồng", **kwargs) -> dict:
    return {"partner_slug": "florence-skirt", "partner_color": color, **kwargs}


async def test_an_exact_set_keeps_both_items_and_colours(studio: Studio) -> None:
    # Be is the skirt's first colour in stock: what a search for partners would have taken.
    result = await studio.ask(**exact())
    assert result.card is not None
    [outfit] = result.card.sets
    items = [(i.product_slug, i.color) for i in outfit.items]
    assert items == [("aurelia-top", "Đỏ"), ("florence-skirt", "Hồng")]


async def test_an_exact_set_already_proposed_is_given_again(studio: Studio) -> None:
    results = [await studio.ask(**exact()) for _ in range(2)]
    pairs = [[i.variant_id for i in r.card.sets[0].items] for r in results]
    assert pairs[0] == pairs[1]


async def test_an_exact_set_survives_a_failing_model(studio: Studio) -> None:
    studio.model.responses.append(RuntimeError("provider down"))
    result = await studio.ask(**exact())
    assert [s.reason for s in result.card.sets] == [DEFAULT_REASON]


async def test_an_exact_set_without_a_partner_colour_takes_one_in_stock(studio: Studio) -> None:
    result = await studio.ask(**exact(color=None))
    assert result.card.sets[0].items[1].product_slug == "florence-skirt"


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        (exact(color="Tím"), "Florence Skirt không có màu Tím"),
        ({"partner_slug": "mimi-tee"}, "không ghép thành set"),  # two tops
        ({"partner_slug": "lily-mini-dress"}, "đầm liền"),
        (exact(budget_max=600_000), "vượt ngân sách 600.000đ"),
    ],
)
async def test_an_exact_set_that_cannot_be_made_is_never_swapped(studio, kwargs, reason) -> None:
    result = await studio.ask(**kwargs)
    assert result.card is None and reason in result.message
    assert studio.model.calls == []


# --------------------------------------------------------------------------- OF-07, OF-08


async def test_of07_of08_chat_card_and_redraw(harness: Harness, make_token) -> None:
    token = make_token(sub=user_id("cus_new"), role="CUSTOMER")
    lan = {"Authorization": f"Bearer {token}"}
    conversation_id = await harness.conversation(lan)
    args = {"slug": "aurelia-top", "color": "Đỏ", "occasion": "đi làm"}
    harness.model.responses.extend(
        [
            AIMessage(content="", tool_calls=[{"name": "suggest_outfit", "args": args, "id": "o"}]),
            AIMessage(content="Mình gợi ý vài set cho bạn."),
        ]
    )
    events = sse_events((await harness.send(conversation_id, lan, "phối áo này")).text)
    card = dict(events)["card.outfit"]
    assert card["type"] == "outfit" and card["sets"]

    url = f"{BASE.removesuffix('/chat')}/outfits/{card['outfit_id']}"
    top = card["sets"][0]["items"][0]
    assert top["variant_id"] in {variant_id("aurelia-top", "Đỏ", s) for s in ("S", "M", "L")}
    harness.core.store.variants[top["variant_id"]][1]["stock"] = 0  # sold out since
    redrawn = await harness.client.get(url, headers=lan)
    assert redrawn.status_code == 200
    items = redrawn.json()["sets"][0]["items"]
    assert items[0]["in_stock"] is False and items[0]["name"] == top["name"]

    stranger = await harness.client.get(url, headers=harness.customer())
    assert stranger.status_code == 404 and stranger.json()["code"] == "NOT_FOUND"
    history = await harness.client.get(
        f"{BASE}/conversations/{conversation_id}/messages", headers=lan
    )
    assert history.json()[-1]["cards"][0]["outfit_id"] == card["outfit_id"]

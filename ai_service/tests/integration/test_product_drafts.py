"""PD-01..PD-05: product drafts over HTTP; fake core and model, real cost records."""

from __future__ import annotations

import base64
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import text

from ai_service.api.product_drafts import get_product_draft_service
from ai_service.core.cost import CostGuard, CostRecorder, PriceTable, TokenPrice
from ai_service.core.settings_provider import StaticSettings
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.images import ImageValidator
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_llm import FakeChatModel, FakeLLMProvider
from ai_service.eval.fake_tryon import FakePersonDetector
from ai_service.main import create_app
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.product_draft import ProductDraftService
from tests.images import opened, picture

pytestmark = pytest.mark.integration

URL = "/ai/v1/product-drafts"
ARGS = {
    "name": " Lily Mini Dress ",
    "name_vi": " Đầm Mini Trắng Dáng Chữ A ",
    "description": "Đầm ngắn màu trắng, dáng chữ A.",
    "material": None,
    "category": "dam-vay-lien",
    "colors": ["Trắng", "Trắng", " "],
    "tags": [f"tag {n}" for n in range(12)],
}


def answer(args: dict | None = None) -> AIMessage:
    calls = [{"name": "ProductDraftOutput", "args": args, "id": "c1"}] if args else []
    return AIMessage(
        content="" if args else "Sorry",
        tool_calls=calls,
        usage_metadata={"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100},
    )


class Desk:
    def __init__(self, sessionmaker, make_token) -> None:
        self.model = FakeChatModel(responses=[])
        self.core = FakeCoreApiClient()
        self.settings = StaticSettings()
        self.make_token = make_token

        def uow_factory() -> SqlAlchemyUnitOfWork:
            return SqlAlchemyUnitOfWork(sessionmaker)

        store = SqlCostStore(uow_factory)
        prices = PriceTable(tokens={"fake:draft": TokenPrice(input=1, output=10)})
        self.service = ProductDraftService(
            FakeLLMProvider({"draft": self.model}),
            self.core,
            CostRecorder(store, prices),
            CostGuard(store, self.settings),
            ImageValidator(FakePersonDetector()),
        )
        self.client: httpx.AsyncClient

    async def post(self, images: list[bytes], note: str = "", role: str = "STAFF"):
        token = self.make_token(sub=str(uuid.uuid4()), role=role)
        return await self.client.post(
            URL,
            files=[("images", (f"{n}.jpg", data, "image/jpeg")) for n, data in enumerate(images)],
            data={"note": note},
            headers={"Authorization": f"Bearer {token}"},
        )


@pytest.fixture
async def desk(settings, sessionmaker, make_token) -> AsyncIterator[Desk]:
    desk = Desk(sessionmaker, make_token)
    app = create_app(settings)
    app.dependency_overrides[get_product_draft_service] = lambda: desk.service
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        desk.client = client
        yield desk


async def costs(sessionmaker) -> list[tuple]:
    async with sessionmaker() as session:
        sql = "SELECT feature, provider, units, cost_usd::text FROM ai.ai_cost_records"
        return [tuple(r) for r in await session.execute(text(sql))]


async def test_pd01_a_draft_from_two_photos(desk: Desk, sessionmaker) -> None:
    desk.model.responses = [answer(ARGS)]
    photos = [picture(metadata=True), picture(size=(3000, 2000), kind="PNG")]

    response = await desk.post(photos, note="vải lụa")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "name": "Lily Mini Dress",
        "name_vi": "Đầm Mini Trắng Dáng Chữ A",
        "description": "Đầm ngắn màu trắng, dáng chữ A.",
        "material": None,
        "suggested_category": {"slug": "dam-vay-lien", "name": "Đầm & váy liền"},
        "colors": ["Trắng"],
        "tags": [f"tag {n}" for n in range(8)],
        "ai_generated": True,
    }
    system, human = desk.model.calls[0]["messages"]
    assert "Mirra" in system.content and "name_vi" in system.content  # the prompt asks for it
    words, *sent = human.content
    assert "dam-vay-lien: Đầm & váy liền" in words["text"] and "vải lụa" in words["text"]
    decoded = [base64.b64decode(p["image_url"]["url"].split(",", 1)[1]) for p in sent]
    assert [opened(d).format for d in decoded] == ["JPEG", "JPEG"]
    assert max(opened(decoded[1]).size) == 1536 and b"SecretPhone" not in decoded[0]
    assert await costs(sessionmaker) == [("PRODUCT_DRAFT", "fake:draft", 1100, "0.0020")]
    assert [c[:2] for c in desk.core.calls] == [("GET", "/categories")]  # nothing saved


@pytest.mark.parametrize("name_vi", [None, "   ", "x" * 250])
async def test_pd01_name_vi_is_optional_and_trimmed(desk: Desk, name_vi) -> None:
    """ADR 0028 D12: a draft without a Vietnamese name still prefills the form."""
    desk.model.responses = [answer({**ARGS, "name_vi": name_vi})]

    response = await desk.post([picture()])

    assert response.status_code == 200, response.text
    expected = None if name_vi is None or not name_vi.strip() else "x" * 200
    assert response.json()["name_vi"] == expected and response.json()["name"] == "Lily Mini Dress"


async def test_pd01_the_web_origin_may_call_it(desk: Desk, settings) -> None:
    """Plan c8 section 6: the browser's preflight for the multipart POST with a bearer token
    (dev: CORS on the web origin; the `app` profile serves /ai/* on the web's own origin)."""
    response = await desk.client.options(
        URL,
        headers={
            "Origin": settings.web_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == settings.web_origin
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
    assert "POST" in response.headers["access-control-allow-methods"]


@pytest.mark.parametrize(
    "response",
    [
        answer(),  # no structured output
        answer(ARGS | {"category": "made-up"}),
        answer({k: v for k, v in ARGS.items() if k != "description"}),
        answer(ARGS | {"name": "  "}),
    ],
)
async def test_pd02_unusable_output(desk: Desk, sessionmaker, response) -> None:
    desk.model.responses = [response]
    failed = await desk.post([picture()])
    assert (failed.status_code, failed.json()["code"]) == (502, "DRAFT_FAILED")
    assert [row[0] for row in await costs(sessionmaker)] == ["PRODUCT_DRAFT"]


async def test_pd02_model_error(desk: Desk, sessionmaker) -> None:
    desk.model.responses = [TimeoutError("slow")]
    failed = await desk.post([picture()])
    assert (failed.status_code, failed.json()["code"]) == (502, "DRAFT_FAILED")
    assert await costs(sessionmaker) == []


@pytest.mark.parametrize(("role", "status"), [("CUSTOMER", 403), ("ADMIN", 200)])
async def test_pd03_roles(desk: Desk, role: str, status: int) -> None:
    desk.model.responses = [answer(ARGS)]
    assert (await desk.post([picture()], role=role)).status_code == status


async def test_pd03_needs_a_token(desk: Desk) -> None:
    response = await desk.client.post(URL, files=[("images", ("a.jpg", picture()))])
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("images", "note", "expected"),
    [
        ([picture()] * 5, "", (422, "VALIDATION_ERROR")),
        ([picture()], "x" * 1001, (422, "VALIDATION_ERROR")),
        ([picture(), b"not a picture"], "", (415, "UNSUPPORTED_FILE_TYPE")),
        ([b"0" * (5 * 1024 * 1024 + 1)], "", (413, "FILE_TOO_LARGE")),
    ],
)
async def test_pd04_input_limits(desk: Desk, images, note, expected) -> None:
    response = await desk.post(images, note)
    assert (response.status_code, response.json()["code"]) == expected
    assert desk.model.calls == []


async def test_pd04_images_are_required(desk: Desk) -> None:
    response = await desk.post([])
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


async def test_pd05_no_call_over_budget(desk: Desk) -> None:
    desk.settings.values["ai.budget_usd_month"] = 0
    response = await desk.post([picture()])
    assert (response.status_code, response.json()["code"]) == (503, "AI_BUDGET_EXCEEDED")
    assert desk.model.calls == []

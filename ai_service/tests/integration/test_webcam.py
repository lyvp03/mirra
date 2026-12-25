"""WC-01..WC-08: webcam try-on over HTTP with the real database; fake core, provider, storage."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from ai_service.api.tryon import get_tryon_service
from ai_service.api.webcam import get_webcam_service
from ai_service.core.cost import CostGuard, CostRecorder, PriceTable
from ai_service.domain.images import ImageValidator
from ai_service.domain.search import SourceType, build_content
from ai_service.domain.webcam import WebcamBudgetPolicy, WebcamLimits, prompt_kinds
from ai_service.eval.fake_tryon import FakePersonDetector, FakeRealtimeProvider
from ai_service.main import create_app
from ai_service.models.search_document import EMBEDDING_DIMENSIONS, SearchDocument
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.repositories.search_document import SearchDocumentRepository
from ai_service.services.webcam import WebcamDeps, WebcamService
from ai_service.workers.webcam_sweep import WebcamSweepJob
from tests.catalog_data import product_id
from tests.images import opened, picture
from tests.integration.tryon_fixtures import BAG, BASE, BOTTOM, DRESS, TOP, Atelier

pytestmark = pytest.mark.integration

WEBCAM = "/ai/v1/webcam"
LIMITS = WebcamLimits(session_seconds=20, daily_sessions=1, budget_seconds=250)


# --------------------------------------------------------------------------- WC-01 policy


@pytest.mark.parametrize(
    ("today", "used", "reserved", "code"),
    [
        (0, 0, 0, None),
        (1, 0, 0, "WEBCAM_DAILY_LIMIT"),
        (0, 230, 0, None),  # exactly the budget
        (0, 231, 0, "WEBCAM_BUDGET_EXHAUSTED"),
        (0, 200, 40, "WEBCAM_BUDGET_EXHAUSTED"),  # open sessions count in full
    ],
)
def test_wc01_can_open(today: int, used: int, reserved: int, code: str | None) -> None:
    decision = WebcamBudgetPolicy().can_open(today, used, reserved, LIMITS)
    assert (decision.allowed, decision.code) == (code is None, code)


@pytest.mark.parametrize(("used", "charged"), [(-5, 0), (0, 0), (7, 7), (20, 20), (999, 20)])
def test_wc01_charge_is_clamped(used: int, charged: int) -> None:
    assert WebcamBudgetPolicy().charge(used, 20) == charged


# --------------------------------------------------------------------------- harness


class Booth:
    def __init__(self, atelier: Atelier) -> None:
        self.atelier = atelier
        self.provider = FakeRealtimeProvider()
        self.offset = timedelta()
        costs = CostRecorder(
            SqlCostStore(atelier.uow_factory), PriceTable(units={"fake:webcam": 0.01})
        )
        self.service = WebcamService(
            WebcamDeps(
                atelier.uow_factory,
                atelier.core,
                self.provider,
                atelier.fetcher,
                atelier.storage,
                atelier.settings,
                costs,
                CostGuard(SqlCostStore(atelier.uow_factory), atelier.settings),
                ImageValidator(FakePersonDetector()),
            ),
            clock=lambda: datetime.now(UTC) + self.offset,
        )
        self.client: httpx.AsyncClient

    async def customer(self) -> dict[str, str]:
        headers = self.atelier.user()
        await self.client.post(
            f"{BASE}/consent", json={"terms_version": "2026-12"}, headers=headers
        )
        return headers

    async def index(self, *slugs: str) -> None:
        """Put these products in the search index, with the text the ai-worker stores."""
        async with self.atelier.uow_factory() as uow:
            for slug in slugs:
                product = self.atelier.core.store.index_document("PRODUCT", product_id(slug))
                document = SearchDocument(
                    source_type=SourceType.PRODUCT,
                    source_id=uuid.UUID(product_id(slug)),
                    content=build_content(SourceType.PRODUCT, product),
                    embedding=[1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1),
                    visible=True,
                )
                await SearchDocumentRepository(uow.session).upsert(document)
            await uow.commit()

    async def open(self, headers, variants=(TOP,)):
        body = {"variant_ids": list(variants)}
        return await self.client.post(f"{WEBCAM}/sessions", json=body, headers=headers)

    async def end(self, headers, session_id: str, used: int):
        return await self.client.post(
            f"{WEBCAM}/sessions/{session_id}/end", json={"used_seconds": used}, headers=headers
        )

    async def available(self, headers) -> dict:
        return (await self.client.get(f"{WEBCAM}/availability", headers=headers)).json()


@pytest.fixture
async def booth(atelier: Atelier, settings, sessionmaker) -> AsyncIterator[Booth]:
    async with sessionmaker() as session:
        await session.execute(text("TRUNCATE ai.webcam_sessions CASCADE"))
        await session.commit()
    studio = Booth(atelier)
    app = create_app(settings)
    app.dependency_overrides[get_webcam_service] = lambda: studio.service
    app.dependency_overrides[get_tryon_service] = lambda: atelier.service
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        studio.client = client
        yield studio


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


async def rows(sessionmaker, sql: str) -> list[tuple]:
    async with sessionmaker() as session:
        return [tuple(r) for r in await session.execute(text(sql))]


# --------------------------------------------------------------------------- WC-02, WC-03


async def test_wc02_open_use_and_the_day_is_spent(booth: Booth, sessionmaker) -> None:
    lan = await booth.customer()
    assert (await booth.available(lan)) == {
        "available": True,
        "has_session_today": True,
        "has_budget": True,
        "provider": "fake",
        "session_seconds": 20,
    }

    opened_ = await booth.open(lan)

    assert opened_.status_code == 201, opened_.text
    session = opened_.json()
    assert (session["status"], session["max_seconds"]) == ("OPEN", 20)
    client = session["provider_session"]  # what the browser's fake client reads (ADR 0029)
    assert client["token"].startswith("token-")
    assert (client["provider"], client["model"], client["image_url"]) == ("fake", "fake", None)
    assert client["prompt"] == booth.provider.created[0]["prompt"]
    assert set(client) == {"provider", "model", "token", "prompt", "image_url"}
    assert booth.provider.created[0]["max_seconds"] == 20
    assert not (await booth.available(lan))["has_session_today"]

    ended = await booth.end(lan, session["id"], 12)

    assert (ended.json()["status"], ended.json()["used_seconds"]) == ("CLOSED", 12)
    assert ended.json()["provider_session"] is None
    second = await booth.open(lan)
    assert code(second) == (429, "WEBCAM_DAILY_LIMIT") and second.json()["reset_at"]
    assert await rows(
        sessionmaker,
        "SELECT feature, units, cost_usd::text FROM ai.ai_cost_records",
    ) == [("WEBCAM", 12, "0.1200")]


async def test_wc02_a_refused_camera_does_not_use_the_session(booth: Booth) -> None:
    lan = await booth.customer()
    first = (await booth.open(lan)).json()
    await booth.end(lan, first["id"], 0)  # UC33 5a
    assert (await booth.available(lan))["has_session_today"]
    assert (await booth.open(lan)).status_code == 201


async def test_wc03_a_set_sends_one_composed_reference(booth: Booth, sessionmaker) -> None:
    lan = await booth.customer()
    assert (await booth.open(lan, [BOTTOM, TOP])).status_code == 201
    urls = [booth.atelier.core.store.variant_info(v)["tryon_image_url"] for v in (TOP, BOTTOM)]
    assert booth.atelier.fetcher.fetched == urls  # the top first
    assert opened(booth.provider.created[0]["image"]).size == (120, 480)  # stacked
    prompt = booth.provider.created[0]["prompt"]  # ADR 0023: top first, both garments
    assert prompt.startswith("Substitute the current top with the ")
    assert " and the current bottoms with the " in prompt
    [(target,)] = await rows(sessionmaker, "SELECT target FROM ai.webcam_sessions")
    assert target["variant_ids"] == [TOP, BOTTOM]


async def test_wc03_a_set_tells_the_provider_what_its_garments_are(booth: Booth, caplog) -> None:
    # Told only "a top and bottoms", the self-hosted model dressed one of the two (ADR 0040).
    await booth.index("aurelia-top", "florence-skirt")
    lan = await booth.customer()

    assert (await booth.open(lan, [BOTTOM, TOP])).status_code == 201

    prompt = booth.provider.created[0]["prompt"]
    assert prompt_kinds(prompt) == {"TOP": "halter-neck top", "BOTTOM": "maxi skirt"}
    assert "no garment kind" not in caplog.text


async def test_wc03_a_set_the_index_does_not_know_still_opens(booth: Booth, caplog) -> None:
    await booth.index("florence-skirt")
    lan = await booth.customer()

    assert (await booth.open(lan, [TOP, BOTTOM])).status_code == 201

    assert prompt_kinds(booth.provider.created[0]["prompt"]) == {"BOTTOM": "maxi skirt"}
    assert "no garment kind in the text of 'Aurelia Top'" in caplog.text


async def test_wc03_one_garment_keeps_its_plain_prompt(booth: Booth) -> None:
    await booth.index("aurelia-top")
    lan = await booth.customer()
    assert (await booth.open(lan, [TOP])).status_code == 201
    prompt = booth.provider.created[0]["prompt"]
    assert prompt.startswith("Substitute the current top with the red top shown in the image, ")


@pytest.mark.parametrize(
    ("variants", "expected"),
    [
        ([BAG], (409, "TRYON_NOT_AVAILABLE")),
        ([TOP, DRESS], (409, "INVALID_SET")),
        ([TOP, TOP], (409, "INVALID_SET")),
        ([str(uuid.UUID(int=1))], (409, "TRYON_NOT_AVAILABLE")),
    ],
)
async def test_wc03_unusable_items_reserve_nothing(booth, sessionmaker, variants, expected) -> None:
    lan = await booth.customer()
    assert code(await booth.open(lan, variants)) == expected
    assert await rows(sessionmaker, "SELECT 1 FROM ai.webcam_sessions") == []


async def test_wc03_consent_switch_and_ai_budget(booth: Booth) -> None:
    stranger = booth.atelier.user()
    assert code(await booth.open(stranger)) == (403, "CONSENT_REQUIRED")
    lan = await booth.customer()
    booth.atelier.settings.values["ai.budget_usd_month"] = 0
    assert code(await booth.open(lan)) == (503, "AI_BUDGET_EXCEEDED")
    assert not (await booth.available(lan))["available"]
    booth.atelier.settings.values["webcam.enabled"] = False
    assert code(await booth.open(lan)) == (503, "FEATURE_DISABLED")


# --------------------------------------------------------------------------- WC-04, WC-05


async def test_wc04_concurrent_opens_never_exceed_the_budget(booth: Booth) -> None:
    booth.atelier.settings.values["webcam.budget_seconds"] = 50  # room for two of 20 s
    customers = [await booth.customer() for _ in range(5)]

    responses = await asyncio.gather(*(booth.open(c) for c in customers))

    assert sorted(r.status_code for r in responses) == [201, 201, 503, 503, 503]
    assert {r.json().get("code") for r in responses if r.status_code == 503} == {
        "WEBCAM_BUDGET_EXHAUSTED"
    }


async def test_wc05_a_provider_failure_returns_the_reservation(booth, sessionmaker) -> None:
    booth.atelier.settings.values["webcam.budget_seconds"] = 20
    booth.provider.fail_create = RuntimeError("provider down")
    lan = await booth.customer()
    assert code(await booth.open(lan)) == (502, "REALTIME_PROVIDER_ERROR")
    assert await rows(sessionmaker, "SELECT status, used_seconds FROM ai.webcam_sessions") == [
        ("CLOSED", 0)
    ]
    booth.provider.fail_create = None
    assert (await booth.open(lan)).status_code == 201


async def test_wc05_a_provider_slower_than_the_session_is_stopped(booth, sessionmaker) -> None:
    lan = await booth.customer()
    create = booth.provider.create_session

    async def slow(reference_image: bytes, max_seconds: int, *, prompt: str = ""):
        booth.offset = timedelta(seconds=31)
        await booth.service.sweep_stale()  # runs while the provider is still answering
        return await create(reference_image, max_seconds, prompt=prompt)

    booth.provider.create_session = slow

    assert code(await booth.open(lan)) == (502, "REALTIME_PROVIDER_ERROR")
    assert booth.provider.stopped == [booth.provider.created[0]["ref"]]
    assert await rows(sessionmaker, "SELECT status FROM ai.webcam_sessions") == [("EXPIRED",)]


# --------------------------------------------------------------------------- WC-06


async def test_wc06_the_provider_figure_wins(booth: Booth) -> None:
    booth.provider.reported = 18
    lan = await booth.customer()
    session = (await booth.open(lan)).json()
    ended = await booth.end(lan, session["id"], 0)  # a client claiming it used nothing
    assert ended.json()["used_seconds"] == 18
    assert booth.provider.stopped == [booth.provider.created[0]["ref"]]


async def test_wc06_ownership_and_closed_sessions(booth: Booth) -> None:
    lan, other = await booth.customer(), await booth.customer()
    session = (await booth.open(lan)).json()
    assert code(await booth.end(other, session["id"], 1)) == (404, "NOT_FOUND")
    assert (await booth.end(lan, session["id"], 99)).json()["used_seconds"] == 20
    assert code(await booth.end(lan, session["id"], 1)) == (409, "SESSION_NOT_OPEN")
    negative = await booth.end(lan, session["id"], -1)
    assert code(negative) == (422, "VALIDATION_ERROR")


# --------------------------------------------------------------------------- WC-07


async def test_wc07_a_snapshot_joins_the_history(booth: Booth) -> None:
    lan = await booth.customer()
    session = (await booth.open(lan, [TOP, BOTTOM])).json()
    url = f"{WEBCAM}/sessions/{session['id']}/snapshots"
    files = {"file": ("frame.jpg", picture(metadata=True), "image/jpeg")}

    saved = await booth.client.post(url, files=files, headers=lan)

    assert saved.status_code == 201, saved.text
    job = saved.json()
    assert (job["kind"], job["status"]) == ("WEBCAM_SNAPSHOT", "COMPLETED")
    assert [i["product_name"] for i in job["items"]] == ["Aurelia Top", "Florence Skirt"]
    [(data, _)] = booth.atelier.storage.objects.values()
    assert b"SecretPhone" not in data
    page = (await booth.client.get(f"{BASE}/history", headers=lan)).json()
    assert [j["id"] for j in page["items"]] == [job["id"]]
    assert len(page["items"][0]["items"]) == 2

    bad = {"file": ("x.txt", b"nope", "text/plain")}
    refused = await booth.client.post(url, files=bad, headers=lan)
    assert code(refused) == (415, "UNSUPPORTED_FILE_TYPE")
    await booth.end(lan, session["id"], 5)
    late = await booth.client.post(url, files=files, headers=lan)
    assert code(late) == (409, "SESSION_NOT_OPEN")


# --------------------------------------------------------------------------- WC-08


async def test_wc08_abandoned_sessions_are_charged_in_full(booth, sessionmaker) -> None:
    lan = await booth.customer()
    session = (await booth.open(lan)).json()

    booth.offset = timedelta(seconds=25)  # within max_seconds + grace
    await WebcamSweepJob(booth.service).run()
    assert await rows(sessionmaker, "SELECT status FROM ai.webcam_sessions") == [("OPEN",)]
    booth.offset = timedelta(seconds=31)
    await WebcamSweepJob(booth.service).run()
    await WebcamSweepJob(booth.service).run()

    assert await rows(sessionmaker, "SELECT status, used_seconds FROM ai.webcam_sessions") == [
        ("EXPIRED", 20)
    ]
    assert booth.provider.stopped == [booth.provider.created[0]["ref"]]
    assert len(await rows(sessionmaker, "SELECT 1 FROM ai.ai_cost_records")) == 1
    assert code(await booth.end(lan, session["id"], 5)) == (409, "SESSION_NOT_OPEN")


async def test_wc08_a_slow_starting_provider_gets_its_start_up_time(booth, sessionmaker) -> None:
    # ADR 0033: iKawn shows its first frame 15 to 25 s after the session was created, so the
    # sweeper must not cut a session that has only just begun.
    booth.provider.startup_seconds = 60
    lan = await booth.customer()
    await booth.open(lan)

    booth.offset = timedelta(seconds=85)  # within max_seconds + start-up + grace
    await WebcamSweepJob(booth.service).run()
    assert await rows(sessionmaker, "SELECT status FROM ai.webcam_sessions") == [("OPEN",)]
    assert booth.provider.stopped == []
    booth.offset = timedelta(seconds=91)
    await WebcamSweepJob(booth.service).run()

    assert await rows(sessionmaker, "SELECT status, used_seconds FROM ai.webcam_sessions") == [
        ("EXPIRED", 20)
    ]
    assert booth.provider.stopped == [booth.provider.created[0]["ref"]]


# --------------------------------------------------------------------------- WC-09 warm-up


async def warm(booth: Booth, headers) -> int:
    response = await booth.client.post(f"{WEBCAM}/warm", headers=headers)
    for _ in range(3):  # the provider is warmed in the background
        await asyncio.sleep(0)
    return response.status_code


async def test_wc09_the_box_warms_the_provider_at_most_every_two_minutes(booth: Booth) -> None:
    lan = await booth.customer()

    assert await warm(booth, lan) == 204
    assert booth.provider.warmed == 1
    assert await warm(booth, lan) == 204  # ADR 0040: one warm-up per user every 2 minutes
    assert booth.provider.warmed == 1
    assert await warm(booth, await booth.customer()) == 204  # another shopper
    assert booth.provider.warmed == 2

    booth.offset = timedelta(minutes=2)
    assert await warm(booth, lan) == 204
    assert booth.provider.warmed == 3
    assert not booth.provider.created  # a warm-up opens nothing and reserves nothing
    assert (await booth.available(lan))["has_session_today"]


async def test_wc09_no_warm_up_without_a_session_left_or_for_staff(booth: Booth) -> None:
    lan = await booth.customer()
    first = (await booth.open(lan)).json()
    await booth.end(lan, first["id"], 5)  # the day is spent

    assert await warm(booth, lan) == 204
    assert booth.provider.warmed == 0

    token = booth.atelier._make_token(sub=str(uuid.uuid4()), role="ADMIN")
    staff = {"Authorization": f"Bearer {token}"}
    response = await booth.client.post(f"{WEBCAM}/warm", headers=staff)
    assert code(response) == (403, "FORBIDDEN")
    assert booth.provider.warmed == 0

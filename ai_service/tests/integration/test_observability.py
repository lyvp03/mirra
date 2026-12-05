"""OB-01..OB-05: admin trace viewer and usage summary over HTTP with the real database."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from ai_service.adapters.trace_store import NullTraceStore
from ai_service.api.admin import get_trace_service
from ai_service.api.internal import get_usage_service
from ai_service.core.cost import CostGuard
from ai_service.core.settings_provider import StaticSettings
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.observability import TraceDetail, TraceSpan
from ai_service.main import create_app
from ai_service.models.ai_cost_record import AICostRecord
from ai_service.models.conversation import ChatMessage, Conversation, PendingAction
from ai_service.models.tryon import TryOnJob, TryOnJobItem, UserPhoto
from ai_service.models.webcam import WebcamSession
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.trace import TraceService
from ai_service.services.usage import UsageService

pytestmark = pytest.mark.integration

ADMIN = "/ai/v1/admin/conversations"
SUMMARY = "/internal/v1/usage/summary"
KEY = "core-to-ai-key"
NOW = datetime(2026, 11, 20, 3, 0, tzinfo=UTC)
LAN = uuid.uuid4()


class FakeTraces(NullTraceStore):
    def __init__(self) -> None:
        self.known: set[str] = set()
        self.asked: list[str] = []

    async def fetch_trace(self, trace_id: str) -> TraceDetail | None:
        self.asked.append(trace_id)
        if trace_id not in self.known:
            return None
        span = TraceSpan(id="s1", parent_id=None, type="TOOL", name="get_product", started_at=NOW)
        return TraceDetail(trace_id, f"https://langfuse.example/{trace_id}", [span])


class Back:
    def __init__(self, sessionmaker, make_token) -> None:
        self.sessionmaker = sessionmaker
        self.make_token = make_token
        self.traces = FakeTraces()
        self.settings = StaticSettings({"ai.budget_usd_month": 10})

        def uow_factory() -> SqlAlchemyUnitOfWork:
            return SqlAlchemyUnitOfWork(sessionmaker)

        self.trace_service = TraceService(uow_factory, self.traces)
        self.usage_service = UsageService(
            uow_factory,
            CostGuard(SqlCostStore(uow_factory), self.settings),
            clock=lambda: NOW,
        )
        self.client: httpx.AsyncClient

    def headers(self, role: str = "ADMIN") -> dict[str, str]:
        token = self.make_token(sub=str(uuid.uuid4()), role=role)
        return {"Authorization": f"Bearer {token}"}

    async def add(self, *rows) -> None:
        async with self.sessionmaker() as session:
            for row in rows:  # one by one: foreign keys need this order
                session.add(row)
                await session.flush()
            await session.commit()

    async def conversation(self, at: datetime, user=LAN, role="CUSTOMER", flag=None, trace=None):
        id = uuid.uuid4()
        await self.add(
            Conversation(
                id=id,
                user_id=user,
                guest_session_id="guest-secret" if user is None else None,
                actor_role=role,
                created_at=at,
            ),
            ChatMessage(
                conversation_id=id, role="USER", content="hi", guardrail_flag=flag, created_at=at
            ),
            ChatMessage(
                conversation_id=id,
                role="ASSISTANT",
                content="chào bạn",
                trace_id=trace,
                created_at=at + timedelta(seconds=5),
            ),
        )
        return id

    async def get(self, url: str, **params):
        return await self.client.get(url, params=params, headers=self.headers())


@pytest.fixture
async def back(settings, sessionmaker, make_token) -> AsyncIterator[Back]:
    back = Back(sessionmaker, make_token)
    app = create_app(settings.model_copy(update={"internal_service_key": SecretStr(KEY)}))
    app.dependency_overrides[get_trace_service] = lambda: back.trace_service
    app.dependency_overrides[get_usage_service] = lambda: back.usage_service
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        back.client = client
        yield back


def cost(feature: str, usd: str | None, at: datetime = NOW, units: int = 10, **ref):
    return AICostRecord(
        feature=feature,
        provider="fake:x",
        units=units,
        cost_usd=None if usd is None else Decimal(usd),
        created_at=at,
        **ref,
    )


# --------------------------------------------------------------------------- OB-01 list


async def test_ob01_rows_filters_and_pages(back: Back) -> None:
    old = await back.conversation(NOW - timedelta(days=3), flag="INPUT_INJECTION")
    new = await back.conversation(NOW)
    guest = await back.conversation(NOW - timedelta(days=1), user=None, role="GUEST")
    await back.add(
        cost("CHAT", "0.0100", conversation_id=new),
        cost("GUARDRAIL", "0.0005", conversation_id=new),
        cost("CHAT", None, conversation_id=new),
    )

    page = (await back.get(ADMIN)).json()

    assert (page["total"], page["page"], page["page_size"]) == (3, 1, 20)
    assert [r["id"] for r in page["items"]] == [str(new), str(guest), str(old)]
    first = page["items"][0]
    assert (first["message_count"], first["cost_usd"], first["guardrail_flags"]) == (2, 0.0105, [])
    assert first["last_message_at"] > first["created_at"]
    assert page["items"][1]["user_id"] is None
    assert "guest-secret" not in (await back.get(ADMIN)).text

    async def ids(**params) -> list[str]:
        return [r["id"] for r in (await back.get(ADMIN, **params)).json()["items"]]

    assert await ids(user_id=str(LAN)) == [str(new), str(old)]
    assert await ids(flagged=True) == [str(old)]
    assert await ids(**{"from": "2026-11-19", "to": "2026-11-19"}) == [str(guest)]
    assert await ids(page=2, page_size=2) == [str(old)]
    too_big = await back.get(ADMIN, page_size=101)
    assert (too_big.status_code, too_big.json()["code"]) == (422, "VALIDATION_ERROR")


# --------------------------------------------------------------------------- OB-02 detail


async def test_ob02_messages_actions_costs_and_traces(back: Back) -> None:
    trace_id = "a" * 32
    id = await back.conversation(NOW, trace=trace_id)
    await back.add(
        PendingAction(
            id=uuid.uuid4(),
            conversation_id=id,
            tool_name="add_to_cart",
            args={"qty": 1},
            status="REJECTED",
            expires_at=NOW,
            decided_at=NOW,
        ),
        cost("CHAT", "0.0100", conversation_id=id),
    )

    without = (await back.get(f"{ADMIN}/{id}")).json()

    assert without["traces"] == [] and without["traces_available"] is False
    assert [m["content"] for m in without["messages"]] == ["hi", "chào bạn"]
    assert [(a["tool_name"], a["status"]) for a in without["actions"]] == [
        ("add_to_cart", "REJECTED")
    ]
    assert without["costs"] == [{"feature": "CHAT", "units": 10, "cost_usd": 0.01}]

    back.traces.known = {trace_id}
    detail = (await back.get(f"{ADMIN}/{id}")).json()

    assert detail["traces_available"] is True
    [trace] = detail["traces"]
    assert trace["url"].endswith(trace_id) and trace["spans"][0]["name"] == "get_product"


async def test_ob02_unknown_conversation(back: Back) -> None:
    missing = await back.get(f"{ADMIN}/{uuid.uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "NOT_FOUND")


# --------------------------------------------------------------------------- OB-03 roles


@pytest.mark.parametrize("role", ["CUSTOMER", "STAFF"])
async def test_ob03_admins_only(back: Back, role: str) -> None:
    for url in (ADMIN, f"{ADMIN}/{uuid.uuid4()}"):
        response = await back.client.get(url, headers=back.headers(role))
        assert (response.status_code, response.json()["code"]) == (403, "FORBIDDEN")
    assert (await back.client.get(ADMIN)).status_code == 401


# --------------------------------------------------------------------------- OB-04 usage


async def test_ob04_summary_of_a_period(back: Back) -> None:
    # 18:00 UTC on the 19th is already the 20th in Vietnam.
    late = datetime(2026, 11, 19, 18, 0, tzinfo=UTC)
    outside = datetime(2026, 11, 18, 18, 0, tzinfo=UTC) - timedelta(hours=2)
    await back.conversation(late)
    await back.conversation(NOW, user=None, role="GUEST")
    await back.conversation(outside)
    photo = UserPhoto(id=uuid.uuid4(), user_id=LAN, object_key="k", sha256="0" * 64, created_at=NOW)

    def job(status: str, at: datetime = NOW, done: datetime | None = None):
        return TryOnJob(
            id=uuid.uuid4(),
            user_id=LAN,
            kind="IMAGE",
            status=status,
            photo_id=photo.id,
            created_at=at,
            completed_at=done,
        )

    # The pairs core joins with its orders (plan c9 D17): the dress twice, then the top; the
    # job outside the period does not count, nor do unfinished ones.
    dress, top, bag = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    first = job("COMPLETED", done=NOW)
    second = job("COMPLETED", done=NOW + timedelta(seconds=1))
    earlier = job("COMPLETED", outside, done=outside)
    session = uuid.uuid4()
    await back.add(
        photo,
        first,
        second,
        job("FAILED"),
        job("PENDING"),
        earlier,
        TryOnJobItem(job_id=first.id, variant_id=dress),
        TryOnJobItem(job_id=second.id, variant_id=dress),
        TryOnJobItem(job_id=second.id, variant_id=top),
        TryOnJobItem(job_id=earlier.id, variant_id=bag),
        WebcamSession(
            id=session,
            user_id=LAN,
            target={"variant_ids": []},
            max_seconds=20,
            used_seconds=12,
            status="CLOSED",
            started_at=NOW,
        ),
        cost("WEBCAM", "8.0000", units=12, webcam_session_id=session),
        cost("CHAT", "0.5000", at=late),
        cost("CHAT", "3.0000", at=outside),  # same month: counts for the budget only
    )

    response = await back.client.get(
        SUMMARY,
        params={"from": "2026-11-20", "to": "2026-11-20"},
        headers={"X-Service-Key": KEY},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["tryon_jobs"] == [
        {"kind": "IMAGE", "total": 4, "completed": 2, "failed": 1, "success_rate": 0.6667}
    ]
    assert body["webcam_seconds"] == 12
    assert body["conversations"] == [
        {"role": "CUSTOMER", "count": 1},
        {"role": "GUEST", "count": 1},
    ]
    assert body["costs"] == [
        {"feature": "CHAT", "units": 10, "cost_usd": 0.5},
        {"feature": "WEBCAM", "units": 12, "cost_usd": 8.0},
    ]
    assert body["by_day"] == [{"date": "2026-11-20", "cost_usd": 8.5}]
    assert body["budget"] == {"spent_usd": 11.5, "cap_usd": 10.0, "ratio": 1.15, "warning": True}
    assert body["tryon_pairs"] == [
        {
            "user_id": str(LAN),
            "variant_ids": [str(dress), str(top)],
            "first_at": "2026-11-20T03:00:00Z",
        }
    ]


@pytest.mark.parametrize(
    ("start", "end"), [("2026-11-21", "2026-11-20"), ("2025-01-01", "2026-11-20")]
)
async def test_ob04_bad_periods(back: Back, start: str, end: str) -> None:
    response = await back.client.get(
        SUMMARY, params={"from": start, "to": end}, headers={"X-Service-Key": KEY}
    )
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


async def test_ob04_an_empty_period(back: Back) -> None:
    back.settings.values["ai.budget_usd_month"] = 100
    summary = await back.usage_service.summary(date(2026, 1, 1), date(2026, 1, 1))
    assert (summary.tryon_jobs, summary.webcam_seconds, summary.costs) == ([], 0, [])
    assert summary.tryon_pairs == []
    assert summary.budget.warning is False


# --------------------------------------------------------------------------- OB-05 service key


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": "wrong"}])
async def test_ob05_needs_the_service_key(back: Back, headers: dict) -> None:
    response = await back.client.get(SUMMARY, params={}, headers=headers | back.headers())
    assert (response.status_code, response.json()["code"]) == (401, "UNAUTHENTICATED")


async def test_ob05_no_configured_key_refuses_everyone(settings) -> None:
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(SUMMARY, headers={"X-Service-Key": ""})
    assert response.status_code == 401


# --------------------------------------------------------------------------- extreme parameters


@pytest.mark.parametrize(
    "params",
    [{"page": 2**63}, {"from": "0001-01-01"}, {"to": "9999-12-31"}],
)
async def test_ob01_out_of_range_parameters_are_refused(back: Back, params: dict) -> None:
    response = await back.get(ADMIN, **params)
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
async def test_ob04_out_of_range_days_are_refused(back: Back, day: str) -> None:
    response = await back.client.get(
        SUMMARY, params={"from": day, "to": day}, headers={"X-Service-Key": KEY}
    )
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")

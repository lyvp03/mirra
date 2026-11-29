"""CO-01, CO-03, ST-01, CL-01, CL-02, WK-01 on the real Postgres and Redis."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from ai_service.adapters.core_settings import CACHE_KEY, CoreSettingsProvider
from ai_service.core.errors import AppError
from ai_service.core.redis import create_consumer_redis
from ai_service.core.settings_provider import StaticSettings
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.models.search_document import EMBEDDING_DIMENSIONS
from ai_service.repositories.ai_cost_record import AICostRecordRepository
from ai_service.workers.app import create_scheduler, main, run_worker, worker_services
from ai_service.workers.checkpoint_cleanup import CheckpointCleanupJob
from ai_service.workers.settings_sync import SettingsConsumer
from tests.catalog_data import FAQ_COUNT, PRODUCT_COUNT, product_id, user_id
from tests.conftest import build_settings
from tests.integration.chat_harness import BASE, Harness, sse_events

pytestmark = pytest.mark.integration


async def rows(sessionmaker, sql: str, **params) -> list[tuple]:
    async with sessionmaker() as session:
        return [tuple(r) for r in await session.execute(text(sql), params)]


# --------------------------------------------------------------------------- CO-01 table


@pytest.mark.parametrize(
    "values",
    [
        "('OTHER', 'p', 1, NULL, NULL, NULL)",
        "('CHAT', 'p', -1, NULL, NULL, NULL)",
        "('CHAT', 'p', 1, -0.1, NULL, NULL)",
        "('CHAT', 'p', 1, NULL, gen_random_uuid(), gen_random_uuid())",  # two links
    ],
)
async def test_co01_checks(sessionmaker, values: str) -> None:
    sql = (
        "INSERT INTO ai.ai_cost_records "
        "(feature, provider, units, cost_usd, tryon_job_id, webcam_session_id) VALUES " + values
    )
    with pytest.raises(IntegrityError):
        async with sessionmaker() as session:
            await session.execute(text(sql))


async def test_co01_cost_may_be_empty_and_sums_ignore_it(sessionmaker) -> None:
    async with sessionmaker() as session:
        await session.execute(
            text(
                "INSERT INTO ai.ai_cost_records (feature, provider, units, cost_usd, created_at) "
                "VALUES ('CHAT', 'a', 10, 1.5, '2026-11-29 10:00+07'), "
                "('CHAT', 'b', 5, NULL, '2026-11-29 23:30+07'), "
                "('EMBEDDING', 'c', 7, 0.5, '2026-11-30 00:30+07')"
            )
        )
        repo = AICostRecordRepository(session)
        by_feature = await repo.sum_by_feature(date(2026, 11, 29), date(2026, 11, 29))
        by_day = await repo.sum_by_day(date(2026, 11, 29), date(2026, 11, 30))
        total = await repo.sum_since(datetime(2026, 11, 29, tzinfo=UTC))
    assert [(f.feature, f.units, f.cost_usd) for f in by_feature] == [("CHAT", 15, Decimal("1.5"))]
    assert [(d.day, d.cost_usd) for d in by_day] == [
        (date(2026, 11, 29), Decimal("1.5")),
        (date(2026, 11, 30), Decimal("0.5")),
    ]
    assert total == Decimal("2.0")


# --------------------------------------------------------------------------- CO-03 one turn


def usage(input_tokens: int, output_tokens: int) -> dict:
    total = input_tokens + output_tokens
    return {"input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": total}


async def test_co03_one_turn_records_chat_guardrail_and_embedding(harness, sessionmaker) -> None:
    alice = harness.customer()
    conversation_id = await harness.conversation(alice)
    harness.guardrail.default = AIMessage(
        content='{"label": "SAFE", "reason": "ok"}', usage_metadata=usage(200, 10)
    )
    call = {"name": "search_products", "args": {"query": "đầm"}, "id": "c1"}
    harness.model.responses.extend(
        [
            AIMessage(content="", tool_calls=[call], usage_metadata=usage(1000, 20)),
            AIMessage(content="Mình gợi ý vài mẫu.", usage_metadata=usage(1500, 80)),
        ]
    )

    await harness.send(conversation_id, alice, "Tìm đầm")

    recorded = await rows(
        sessionmaker,
        "SELECT feature, provider, units, conversation_id::text FROM ai.ai_cost_records "
        "WHERE conversation_id = :c OR feature = 'EMBEDDING' ORDER BY feature, created_at",
        c=conversation_id,
    )
    chat = [r for r in recorded if r[0] == "CHAT"]
    assert chat == [("CHAT", "fake:chat", 2600, conversation_id)]  # one row per run
    assert ("GUARDRAIL", "fake:guardrail", 210, conversation_id) in recorded
    # The query embedding: estimated tokens, not linked to a conversation (B4).
    assert ("EMBEDDING", "fake:hash", 1, None) in recorded


# --------------------------------------------------------------------------- settings (ST-01)


async def test_st01_settings_are_cached_until_invalidated(redis) -> None:
    core = FakeCoreApiClient()
    provider = CoreSettingsProvider(core, redis)
    await provider.invalidate()

    assert await provider.get("chat.customer_daily_limit", 1) == 50
    assert await provider.get("webcam.budget_seconds", 0) == 250
    assert await provider.get("unknown.key", "default") == "default"
    assert len(core.calls) == 1  # cached

    await provider.invalidate()
    await provider.get("chat.customer_daily_limit", 1)
    assert len(core.calls) == 2


async def test_st01_core_down_falls_back_to_the_default(redis) -> None:
    class Down(FakeCoreApiClient):
        async def internal(self, path, params):
            raise AppError("INTERNAL_ERROR", "unreachable")

    provider = CoreSettingsProvider(Down(), redis)
    await provider.invalidate()
    assert await provider.get("chat.customer_daily_limit", 33) == 33
    assert await redis.get(CACHE_KEY) is None  # a failure is not cached


async def test_st01_the_event_drops_the_cache(redis, stream_names) -> None:
    stream, dead = stream_names
    provider = CoreSettingsProvider(FakeCoreApiClient(), redis)
    await provider.get("tryon.enabled")
    client = create_consumer_redis(build_settings(), block_ms=100)
    consumer = SettingsConsumer(client, "t", provider, block_ms=100, dead_stream=dead)
    consumer.stream = stream
    task = asyncio.create_task(consumer.run())
    try:
        await redis.xadd(
            stream, {"type": "settings.updated", "data": json.dumps({"key": "tryon.enabled"})}
        )
        for _ in range(100):
            if await redis.get(CACHE_KEY) is None:
                break
            await asyncio.sleep(0.05)
        assert await redis.get(CACHE_KEY) is None
    finally:
        consumer.stop()
        await task
        await client.aclose()
        await redis.delete(stream)


async def test_chat_limit_comes_from_core_settings(harness: Harness) -> None:
    harness.settings.values["chat.customer_daily_limit"] = 1
    alice = harness.customer()
    conversation_id = await harness.conversation(alice)
    harness.model.responses.append(AIMessage("Chào bạn."))
    assert (await harness.send(conversation_id, alice, "chào")).status_code == 200
    second = await harness.send(conversation_id, alice, "chào nữa")
    assert second.status_code == 429 and second.json()["code"] == "CHAT_LIMIT_REACHED"


# --------------------------------------------------------------------------- cleanup (CL-01, 02)


def cleanup_job(checkpointer, uow_factory) -> CheckpointCleanupJob:
    return CheckpointCleanupJob(checkpointer, uow_factory, StaticSettings())


async def checkpoint_counts(sessionmaker, conversation_id: str) -> tuple[int, int, int]:
    result = []
    for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
        [(count,)] = await rows(
            sessionmaker, f"SELECT count(*) FROM ai.{table} WHERE thread_id = :t", t=conversation_id
        )
        result.append(count)
    return tuple(result)


async def test_cl01_one_checkpoint_is_kept_and_a_waiting_action_still_resumes(
    harness, make_token, sessionmaker, checkpointer, uow_factory
) -> None:
    token = make_token(sub=user_id("cus_new"), role="CUSTOMER")
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await harness.conversation(headers)
    add = {"slug": "grace-top", "color": "Trắng", "size": "S", "quantity": 1}
    harness.model.responses.extend(
        [
            AIMessage("Chào bạn."),
            AIMessage(content="", tool_calls=[{"name": "add_to_cart", "args": add, "id": "c1"}]),
        ]
    )
    await harness.send(conversation_id, headers, "chào")
    events = sse_events((await harness.send(conversation_id, headers, "thêm vào giỏ")).text)
    action_id = events[-1][1]["action_id"]
    before = await checkpoint_counts(sessionmaker, conversation_id)

    await cleanup_job(checkpointer, uow_factory).run()

    after = await checkpoint_counts(sessionmaker, conversation_id)
    assert after[0] == 1 and before[0] > 1 and after[1] < before[1]
    harness.model.responses.append(AIMessage("Đã thêm."))
    response = await harness.client.post(f"{BASE}/actions/{action_id}/confirm", headers=headers)
    kinds = [kind for kind, _ in sse_events(response.text)]
    assert "action.result" in kinds and kinds[-1] == "message.end"
    # The history survived the pruning.
    contents = [m.content for m in harness.model.calls[-1]["messages"]]
    assert "chào" in contents and "Chào bạn." in contents


async def test_cl02_a_closed_conversation_loses_its_thread(
    harness, sessionmaker, checkpointer, uow_factory
) -> None:
    alice = harness.customer()
    old, fresh = await harness.conversation(alice), await harness.conversation(alice)
    harness.model.responses.extend([AIMessage("một"), AIMessage("hai")])
    await harness.send(old, alice, "chào")
    await harness.send(fresh, alice, "chào")
    async with sessionmaker() as session:
        await session.execute(
            text(
                "UPDATE ai.chat_messages SET created_at = now() - interval '8 days' "
                "WHERE conversation_id = :c"
            ),
            {"c": old},
        )
        await session.execute(
            text(
                "INSERT INTO ai.pending_actions (id, conversation_id, tool_name, args, status, "
                "expires_at) VALUES (gen_random_uuid(), :c, 'add_to_cart', '{}', 'PENDING', :e)"
            ),
            {"c": old, "e": datetime.now(UTC) - timedelta(days=8)},
        )
        await session.commit()

    await cleanup_job(checkpointer, uow_factory).run()

    assert await checkpoint_counts(sessionmaker, old) == (0, 0, 0)
    assert (await checkpoint_counts(sessionmaker, fresh))[0] == 1
    assert await rows(sessionmaker, "SELECT status FROM ai.pending_actions") == [("EXPIRED",)]
    history = await harness.client.get(f"{BASE}/conversations/{old}/messages", headers=alice)
    assert len(history.json()) == 2  # still readable (B7 3-6)


# --------------------------------------------------------------------------- WK-01 worker


async def test_wk01_the_worker_indexes_events(sessionmaker, redis) -> None:
    settings = build_settings()
    core, embedder = FakeCoreApiClient(), FakeEmbeddingProvider(EMBEDDING_DIMENSIONS)
    dress = product_id("lily-mini-dress")
    async with worker_services(settings, core, embedder) as services:
        index, settings_consumer = services.consumers
        index.stream, settings_consumer.stream = "test:wk:catalog", "test:wk:settings"
        assert [job.id for job in create_scheduler(services).get_jobs()] == ["checkpoint-cleanup"]
        stop = asyncio.Event()
        task = asyncio.create_task(run_worker(services, stop))
        try:
            data = json.dumps({"product_id": dress, "change": "UPDATED"})
            await redis.xadd(index.stream, {"type": "product.changed", "data": data})
            found = []
            for _ in range(100):
                found = await rows(sessionmaker, "SELECT source_id::text FROM ai.search_documents")
                if found:
                    break
                await asyncio.sleep(0.05)
            assert found == [(dress,)]
        finally:
            stop.set()
            await asyncio.wait_for(task, timeout=15)
            await redis.delete(index.stream, settings_consumer.stream)


def test_wk01_reindex_command(migrated_db, monkeypatch) -> None:
    settings = build_settings()
    monkeypatch.setattr("ai_service.workers.app.Settings", lambda: settings)
    core = FakeCoreApiClient()
    code = main(["reindex"], core=core, embedder=FakeEmbeddingProvider(EMBEDDING_DIMENSIONS))
    assert code == 0
    fetched = [c for c in core.calls if c[1].count("/") == 5]  # one per document
    assert len(fetched) == PRODUCT_COUNT + FAQ_COUNT


def test_wk01_missing_configuration_is_an_error(monkeypatch) -> None:
    monkeypatch.setattr("ai_service.workers.app.Settings", build_settings)
    assert main(["reindex"]) == 2

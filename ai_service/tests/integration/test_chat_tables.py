"""AS-08: migration 0003 — conversations, chat_messages, pending_actions (B4)."""

from __future__ import annotations

import uuid

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from tests.integration.conftest import alembic_config
from tests.integration.test_migrations import query

pytestmark = pytest.mark.integration


async def scalar(engine: AsyncEngine, sql: str) -> object:
    async with engine.connect() as connection:
        return (await connection.execute(text(sql))).scalar()


async def test_as08_constraints_and_indexes(engine: AsyncEngine) -> None:
    checks = await scalar(
        engine,
        "SELECT string_agg(conname, ',' ORDER BY conname) FROM pg_constraint "
        "WHERE connamespace = 'ai'::regnamespace AND contype = 'c' "
        "AND conrelid::regclass::text IN "
        "('ai.conversations', 'ai.chat_messages', 'ai.pending_actions')",
    )
    assert checks == (
        "ck_chat_messages_guardrail_flag,ck_chat_messages_role,"
        "ck_conversations_actor_role,ck_conversations_owner,"
        "ck_conversations_support_code,"  # migration 0009, ADR 0046
        "ck_pending_actions_status"
    )
    uniques = await scalar(
        engine,
        "SELECT string_agg(conname, ',' ORDER BY conname) FROM pg_constraint "
        "WHERE connamespace = 'ai'::regnamespace AND contype = 'u' "
        "AND conrelid = 'ai.conversations'::regclass",
    )
    assert uniques == "uq_conversations_support_code"  # one code, one conversation
    cascades = await scalar(
        engine,
        "SELECT string_agg(conrelid::regclass::text || ':' || confdeltype::text, ',' "
        "ORDER BY conrelid::regclass::text) FROM pg_constraint "
        "WHERE contype = 'f' AND confrelid = 'ai.conversations'::regclass",
    )
    # c = CASCADE; n = SET NULL, so cost figures survive their conversation (B4 8-2).
    assert (
        cascades
        == "ai.ai_cost_records:n,ai.chat_messages:c,ai.outfit_suggestions:c,ai.pending_actions:c"
    )
    indexes = await scalar(
        engine,
        "SELECT string_agg(indexname, ',' ORDER BY indexname) FROM pg_indexes "
        "WHERE schemaname = 'ai' AND indexname LIKE 'ix_%' "
        "AND tablename IN ('conversations', 'chat_messages', 'pending_actions')",
    )
    assert indexes == (
        "ix_chat_messages_conversation_id_created_at,ix_conversations_user_id_created_at,"
        "ix_pending_actions_one_pending"
    )


def test_as08_upgrade_downgrade_upgrade(migrated_db: None) -> None:
    exists = "SELECT to_regclass('ai.conversations') IS NOT NULL"
    config = alembic_config()
    try:
        command.downgrade(config, "0002")
        assert query(exists) == [(False,)]
        assert query("SELECT to_regclass('ai.search_documents') IS NOT NULL") == [(True,)]
    finally:
        command.upgrade(config, "head")
    assert query(exists) == [(True,)]


async def insert(session: AsyncSession, sql: str, **params: object) -> None:
    await session.execute(text(sql), params)


@pytest.mark.parametrize(
    "sql",
    [
        # neither user_id nor guest_session_id
        "INSERT INTO ai.conversations (actor_role) VALUES ('CUSTOMER')",
        "INSERT INTO ai.conversations (actor_role, user_id) VALUES ('ROOT', gen_random_uuid())",
    ],
)
async def test_as08_conversation_checks(
    sessionmaker: async_sessionmaker[AsyncSession], sql
) -> None:
    async with sessionmaker() as session:
        with pytest.raises(IntegrityError):
            await insert(session, sql)


async def test_as08_one_pending_action_per_conversation_and_cascade(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    conversation_id = uuid.uuid4()
    pending = (
        "INSERT INTO ai.pending_actions (id, conversation_id, tool_name, args, status, expires_at) "
        "VALUES (gen_random_uuid(), :c, 'add_to_cart', '{}', :s, now() + interval '10 minutes')"
    )
    async with sessionmaker() as session:
        await insert(
            session,
            "INSERT INTO ai.conversations (id, actor_role, guest_session_id) "
            "VALUES (:c, 'GUEST', 'g')",
            c=conversation_id,
        )
        await insert(
            session,
            "INSERT INTO ai.chat_messages (conversation_id, role, content) "
            "VALUES (:c, 'USER', 'hi')",
            c=conversation_id,
        )
        await insert(session, pending, c=conversation_id, s="PENDING")
        await insert(session, pending, c=conversation_id, s="EXPIRED")  # closed ones may repeat
        await session.commit()
        with pytest.raises(IntegrityError, match="ix_pending_actions_one_pending"):
            await insert(session, pending, c=conversation_id, s="PENDING")
        await session.rollback()

        await insert(session, "DELETE FROM ai.conversations WHERE id = :c", c=conversation_id)
        await session.commit()
        left = await session.scalar(
            text(
                "SELECT (SELECT count(*) FROM ai.chat_messages WHERE conversation_id = :c) + "
                "(SELECT count(*) FROM ai.pending_actions WHERE conversation_id = :c)"
            ),
            {"c": conversation_id},
        )
    assert left == 0

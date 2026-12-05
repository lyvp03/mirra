"""RedisIdempotencyStore: get/save per (key, scope), as B6 2 and core name them."""

from __future__ import annotations

import uuid

import pytest

from ai_service.core.jobs import RedisIdempotencyStore

pytestmark = pytest.mark.integration


async def test_a_saved_response_is_found_in_its_scope_only(redis) -> None:
    store, key = RedisIdempotencyStore(redis), str(uuid.uuid4())
    scope, other = f"tryon:{uuid.uuid4()}", f"tryon:{uuid.uuid4()}"
    try:
        assert await store.get(key, scope) is None
        await store.save(key, scope, {"job_id": "j1", "cached": False}, 60)

        assert await store.get(key, scope) == {"job_id": "j1", "cached": False}
        assert await store.get(key, other) is None
        assert 0 < await redis.ttl(f"ai:idem:{scope}:{key}") <= 60
    finally:
        await redis.delete(f"ai:idem:{scope}:{key}")


async def test_a_later_save_replaces_a_response_whose_job_never_committed(redis) -> None:
    store, key, scope = RedisIdempotencyStore(redis), str(uuid.uuid4()), "tryon-video:u"
    try:
        await store.save(key, scope, {"job_id": "lost", "cached": False}, 60)
        await store.save(key, scope, {"job_id": "retry", "cached": False}, 60)

        assert (await store.get(key, scope))["job_id"] == "retry"
    finally:
        await redis.delete(f"ai:idem:{scope}:{key}")

"""Pruning of the LangGraph checkpoint tables (B7 3-6).

The library creates and fills these tables; it has no pruning of its own. Only rows older than a
thread's newest checkpoint are deleted, so a turn running at the same time is not touched.
Checkpoint ids and channel versions are strings that sort in creation order.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_NEWEST = """
    SELECT DISTINCT ON (thread_id, checkpoint_ns)
           thread_id, checkpoint_ns, checkpoint_id, checkpoint
    FROM ai.checkpoints
    ORDER BY thread_id, checkpoint_ns, checkpoint_id DESC
"""

_PRUNE_WRITES = f"""
DELETE FROM ai.checkpoint_writes w USING ({_NEWEST}) n
WHERE w.thread_id = n.thread_id AND w.checkpoint_ns = n.checkpoint_ns
  AND w.checkpoint_id < n.checkpoint_id
"""

_PRUNE_BLOBS = f"""
DELETE FROM ai.checkpoint_blobs b USING ({_NEWEST}) n
WHERE b.thread_id = n.thread_id AND b.checkpoint_ns = n.checkpoint_ns
  AND b.version < (n.checkpoint -> 'channel_versions' ->> b.channel)
"""

_PRUNE_CHECKPOINTS = f"""
DELETE FROM ai.checkpoints c USING ({_NEWEST}) n
WHERE c.thread_id = n.thread_id AND c.checkpoint_ns = n.checkpoint_ns
  AND c.checkpoint_id < n.checkpoint_id
"""


class CheckpointRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def keep_latest(self) -> int:
        """Delete every superseded checkpoint with its blobs and writes; returns how many
        checkpoints went."""
        await self._session.execute(text(_PRUNE_WRITES))
        await self._session.execute(text(_PRUNE_BLOBS))
        result = await self._session.execute(text(_PRUNE_CHECKPOINTS))
        return result.rowcount

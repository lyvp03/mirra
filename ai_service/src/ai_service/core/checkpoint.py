"""Connection pool for the LangGraph Postgres checkpointer (assistant plan D2).

AsyncPostgresSaver speaks psycopg 3, not asyncpg, so it gets its own small pool. It connects as
the same role (mirra_ai) with `search_path=ai`, so `setup()` creates the checkpoint tables in
schema `ai` (B4 3: library-managed, outside Alembic). The connection settings are the ones the
saver requires: autocommit, dict rows, no prepared statements.
"""

from __future__ import annotations

import asyncio
import sys

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

CHECKPOINT_SCHEMA = "ai"


def psycopg_conninfo(database_url: str) -> str:
    """postgresql+asyncpg://u:p@h/db -> postgresql://u:p@h/db?options=-csearch_path%3Dai"""
    url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}options=-csearch_path%3D{CHECKPOINT_SCHEMA}"


CheckpointPool = AsyncConnectionPool[AsyncConnection[DictRow]]


def ensure_compatible_loop() -> None:
    """psycopg async mode cannot use Windows' ProactorEventLoop; the pool would only retry in the
    background and time out after 30 s, so fail at once with the fix instead."""
    loop = asyncio.get_running_loop()
    if sys.platform == "win32" and isinstance(loop, asyncio.ProactorEventLoop):
        raise RuntimeError(
            "The LangGraph checkpointer (psycopg) needs a SelectorEventLoop on Windows. "
            "Dev: `uv run python -m ai_service.eval.dev_app`; otherwise run on Linux/Docker."
        )


def create_checkpoint_pool(database_url: str, *, max_size: int = 5) -> CheckpointPool:
    """Not opened here: callers `await pool.open()` once an event loop runs."""
    return AsyncConnectionPool(
        psycopg_conninfo(database_url),
        connection_class=AsyncConnection[DictRow],
        min_size=1,
        max_size=max_size,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )

"""Session handover between containers (ADR 0040).

Sessions live in one container's memory, but Modal may stop the container that opened a session
right after it answered and send the browser's WebSocket to a new one (seen 2026-12-25). So the
opener saves what another container needs to serve the session, and the container that gets the
WebSocket takes it from the store; at most one container does.
"""

from __future__ import annotations

from typing import Protocol, TypedDict, cast


class Handover(TypedDict):
    """What another container needs to serve an opened session. A plain dict at runtime, so a
    store pickles builtins only, nothing from tryon_gpu."""

    category: str
    max_seconds: int
    garment: bytes
    expires_at: int  # wall-clock unix seconds, the token's expiry


FIELDS: dict[str, type] = {"category": str, "max_seconds": int, "garment": bytes, "expires_at": int}


def check(value: object) -> Handover:
    """`value` as a record; TypeError when it is not one (say, another version wrote it)."""
    if not isinstance(value, dict) or any(type(value.get(k)) is not t for k, t in FIELDS.items()):
        raise TypeError(f"not a session handover record: {type(value).__name__}")
    return cast(Handover, value)


class SessionStore(Protocol):
    """Where an opened session waits for the container that gets its WebSocket."""

    async def save(self, session_id: str, record: Handover) -> None: ...

    async def take(self, session_id: str) -> Handover | None:
        """Remove and return the record in one step: at most one caller gets it."""
        ...


class MemoryStore:
    """A SessionStore in this process, for tests and local runs."""

    def __init__(self) -> None:
        self._records: dict[str, Handover] = {}

    async def save(self, session_id: str, record: Handover) -> None:
        self._records[session_id] = record

    async def take(self, session_id: str) -> Handover | None:
        return self._records.pop(session_id, None)

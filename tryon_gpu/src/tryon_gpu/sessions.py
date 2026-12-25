"""Sessions on one GPU: at most one open at a time (ADR 0040 item 3).

Used only from the event loop, so no lock. `clock` is monotonic seconds, injectable for tests.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

ENDED_KEPT_SECONDS = 3600.0  # ended sessions stay readable this long (usage lookups)


class Busy(Exception):
    """Another session holds the GPU."""


class NotFound(Exception):
    pass


class Unavailable(Exception):
    """The session ended or already has its WebSocket."""


@dataclass
class Session:
    id: str
    category: str
    max_seconds: int
    garment: bytes = field(repr=False)
    created_at: float
    connected: bool = False
    first_output_at: float | None = None
    ended_at: float | None = None
    end_reason: str | None = None

    @property
    def ended(self) -> bool:
        return self.ended_at is not None

    def used_seconds(self, now: float) -> int:
        """Whole seconds from the first returned frame, clamped to max_seconds (B5 5-4)."""
        if self.first_output_at is None:
            return 0
        end = self.ended_at if self.ended_at is not None else now
        return min(self.max_seconds, math.ceil(max(0.0, end - self.first_output_at)))


class SessionManager:
    def __init__(self, clock: Callable[[], float], connect_timeout: float) -> None:
        self._clock = clock
        self._connect_timeout = connect_timeout
        self._sessions: dict[str, Session] = {}
        self._active: str | None = None

    def now(self) -> float:
        return self._clock()

    def open(
        self, category: str, max_seconds: int, garment: bytes, session_id: str | None = None
    ) -> Session:
        """A new session; `session_id` keeps the id another container gave it (handover)."""
        self.expire()
        if self._active is not None:
            raise Busy
        self._prune()
        sid = uuid.uuid4().hex if session_id is None else session_id
        session = Session(
            id=sid,
            category=category,
            max_seconds=max_seconds,
            garment=garment,
            created_at=self.now(),
        )
        self._sessions[session.id] = session
        self._active = session.id
        return session

    def get(self, session_id: str) -> Session:
        self.expire()
        try:
            return self._sessions[session_id]
        except KeyError:
            raise NotFound(session_id) from None

    def connect(self, session_id: str) -> Session:
        session = self.get(session_id)
        if session.ended or session.connected:
            raise Unavailable(session_id)
        session.connected = True
        return session

    def mark_output(self, session: Session) -> None:
        if session.first_output_at is None:
            session.first_output_at = self.now()

    def time_up(self, session: Session) -> bool:
        return (
            session.first_output_at is not None
            and self.now() - session.first_output_at >= session.max_seconds
        )

    def seconds_left(self, session: Session) -> float | None:
        if session.first_output_at is None:
            return None
        return session.max_seconds - (self.now() - session.first_output_at)

    def end(self, session_id: str, reason: str) -> Session:
        """Idempotent: the first reason stays."""
        session = self._sessions.get(session_id)
        if session is None:
            raise NotFound(session_id)
        if not session.ended:
            session.ended_at = self.now()
            session.end_reason = reason
            session.garment = b""
        if self._active == session_id:
            self._active = None
        return session

    def expire(self) -> None:
        """Ends the open session when no WebSocket came within the connect timeout."""
        if self._active is None:
            return
        session = self._sessions[self._active]
        if not session.connected and self.now() - session.created_at >= self._connect_timeout:
            self.end(session.id, "no_connection")

    def _prune(self) -> None:
        now = self.now()
        for sid in [
            s.id
            for s in self._sessions.values()
            if s.ended_at is not None and now - s.ended_at > ENDED_KEPT_SECONDS
        ]:
            del self._sessions[sid]

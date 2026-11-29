"""TraceStore (B6 4-1, 4-5; B5 6-4): one Langfuse trace per chat turn (Langfuse Cloud, B3 4-3).

Shape of a turn, following Langfuse's tracing best practices (langfuse 5.2.0):
- trace id = the turn's `trace_id` (32 hex, generated before the graph, plan D8), so blocked turns
  and saved chat_messages rows share it;
- root observation `chat-turn` (type agent): input = the user's message only, output = the final
  answer; session = conversation id, user = user id (guests: a hash, never the session secret);
- the LangChain CallbackHandler hangs the graph's generations and tools under that root, which
  records model names and token usage;
- guardrail checks are `guardrail` observations; a replaced answer keeps the original text there
  (B7 6-5: the original only lives in the trace); a skipped classifier is a WARNING event.
`start_turn` replaces B6's `callback(session_id, user_id)`: trace input/output must sit on a root
observation, which a bare callback cannot set. `fetch_trace` (UC28) reads a turn back.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from abc import ABC, abstractmethod
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackHandler
from langfuse import (
    Langfuse,
    LangfuseOtelSpanAttributes,
    is_default_export_span,
    propagate_attributes,
)
from langfuse.langchain import CallbackHandler
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from ai_service.domain.chat import ChatActor
from ai_service.domain.observability import TraceDetail, TraceSpan

logger = logging.getLogger(__name__)

TRACE_NAME = "chat-turn"
Level = Literal["DEBUG", "DEFAULT", "WARNING", "ERROR"]

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+84|84|0)[35789](?:[\s.-]?\d){8}(?!\d)")  # Vietnamese mobiles


NOISY_SPANS = frozenset({"_route"})  # LangGraph conditional-edge functions
FETCH_TIMEOUT_S = 8.0
MAX_SPANS = 200
MAX_IO_CHARS = 4000
SPAN_FIELDS = "core,basic,io,model,usage,metrics"


def export_span(span: Any) -> bool:
    """Langfuse's default export filter minus framework noise (best practice: no noisy spans)."""
    return span.name not in NOISY_SPANS and is_default_export_span(span)


def mask_sensitive(*, data: Any, **kwargs: Any) -> Any:
    """Langfuse `mask` hook: emails and phone numbers never leave the service (best practice)."""
    if isinstance(data, str):
        return _PHONE.sub("[phone]", _EMAIL.sub("[email]", data))
    if isinstance(data, dict):
        return {key: mask_sensitive(data=value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return [mask_sensitive(data=value) for value in data]
    return data


def trace_user_id(actor: ChatActor) -> str:
    """Trace user id. A guest session id authenticates the guest, so only a hash goes out."""
    if actor.user_id is not None:
        return str(actor.user_id)
    digest = hashlib.sha256(str(actor.guest_session_id).encode()).hexdigest()
    return f"guest:{digest[:16]}"


class TurnTrace(ABC):
    trace_id: str
    callbacks: list[BaseCallbackHandler]  # pass to the graph run (RunnableConfig "callbacks")
    langchain_metadata: dict[str, Any]  # pass as RunnableConfig "metadata"

    @abstractmethod
    def guardrail(
        self, name: str, input: str, verdict: dict[str, Any], metadata: dict[str, Any] | None = None
    ) -> None: ...

    @abstractmethod
    def event(self, name: str, metadata: dict[str, Any], level: Level = "DEFAULT") -> None: ...

    @abstractmethod
    def end(
        self,
        output: str | None = None,
        *,
        level: Level = "DEFAULT",
        status_message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Close the turn. Idempotent: only the first call counts."""


class TraceStore(ABC):
    @abstractmethod
    def start_turn(
        self,
        *,
        trace_id: str,
        session_id: str,
        user_id: str,
        input: str,
        metadata: dict[str, str],
    ) -> TurnTrace: ...

    @abstractmethod
    def trace_url(self, trace_id: str) -> str | None: ...

    @abstractmethod
    async def fetch_trace(self, trace_id: str) -> TraceDetail | None:
        """The spans of a turn (UC28), or None when they cannot be read."""

    @abstractmethod
    def shutdown(self) -> None:
        """Send what is buffered (app shutdown)."""


# --------------------------------------------------------------------------- no-op (no keys, tests)


class _NullTurn(TurnTrace):
    def __init__(self, trace_id: str) -> None:
        self.trace_id = trace_id
        self.callbacks = []
        self.langchain_metadata = {}

    def guardrail(self, name, input, verdict, metadata=None) -> None:
        return None

    def event(self, name, metadata, level="DEFAULT") -> None:
        return None

    def end(self, output=None, *, level="DEFAULT", status_message=None, metadata=None) -> None:
        return None


class NullTraceStore(TraceStore):
    def start_turn(self, *, trace_id, session_id, user_id, input, metadata) -> TurnTrace:
        return _NullTurn(trace_id)

    def trace_url(self, trace_id: str) -> str | None:
        return None

    async def fetch_trace(self, trace_id: str) -> TraceDetail | None:
        return None

    def shutdown(self) -> None:
        return None


# --------------------------------------------------------------------------- Langfuse Cloud


class _LangfuseTurn(TurnTrace):
    def __init__(
        self, root: Any, public_key: str, trace_id: str, attributes: dict[str, Any]
    ) -> None:
        self.trace_id = trace_id
        self._root = root
        self._ended = False
        # Graph observations become children of the root observation.
        self.callbacks = [
            CallbackHandler(
                public_key=public_key,
                trace_context={"trace_id": trace_id, "parent_span_id": root.id},
            )
        ]
        self.langchain_metadata = {
            "langfuse_session_id": attributes["session_id"],
            "langfuse_user_id": attributes["user_id"],
            "langfuse_trace_name": TRACE_NAME,
            "langfuse_tags": attributes["tags"],
            **attributes["metadata"],
        }

    def guardrail(self, name, input, verdict, metadata=None) -> None:
        level: Level = "WARNING" if verdict.get("blocked") else "DEFAULT"
        self._root.start_observation(
            name=name,
            as_type="guardrail",
            input=input,
            output=verdict,
            metadata=metadata,
            level=level,
        ).end()

    def event(self, name, metadata, level="DEFAULT") -> None:
        self._root.create_event(name=name, metadata=metadata, level=level)

    def end(self, output=None, *, level="DEFAULT", status_message=None, metadata=None) -> None:
        if self._ended:
            return
        self._ended = True
        self._root.update(
            output=output, level=level, status_message=status_message, metadata=metadata
        )
        self._root.end()


class LangfuseTraceStore(TraceStore):
    def __init__(self, public_key: str, secret_key: str, base_url: str, environment: str) -> None:
        self._public_key = public_key
        # Its own tracer provider, never the global one: these spans carry chat text and
        # must only go to Langfuse, not into the OpenTelemetry traces (core.telemetry).
        provider = TracerProvider(
            resource=Resource.create({LangfuseOtelSpanAttributes.ENVIRONMENT: environment})
        )
        self._client = Langfuse(
            tracer_provider=provider,
            public_key=public_key,
            secret_key=secret_key,
            base_url=base_url,
            environment=environment,
            mask=mask_sensitive,
            should_export_span=export_span,
        )

    def start_turn(self, *, trace_id, session_id, user_id, input, metadata) -> TurnTrace:
        tags = [f"role:{metadata.get('role', '').lower()}"]
        # Entered and left synchronously around the root's creation: no context outlives an
        # await, which matters because the turn runs inside an async generator.
        with propagate_attributes(
            session_id=session_id,
            user_id=user_id,
            trace_name=TRACE_NAME,
            tags=tags,
            metadata=metadata,
        ):
            root = self._client.start_observation(
                trace_context={"trace_id": trace_id},
                name=TRACE_NAME,
                as_type="agent",
                input=input,
                metadata=metadata,
            )
        attributes = {
            "session_id": session_id,
            "user_id": user_id,
            "tags": tags,
            "metadata": metadata,
        }
        return _LangfuseTurn(root, self._public_key, trace_id, attributes)

    def trace_url(self, trace_id: str) -> str | None:
        return self._client.get_trace_url(trace_id=trace_id)

    async def fetch_trace(self, trace_id: str) -> TraceDetail | None:
        try:
            async with asyncio.timeout(FETCH_TIMEOUT_S):
                page = await self._client.async_api.observations.get_many(
                    trace_id=trace_id, fields=SPAN_FIELDS, limit=MAX_SPANS
                )
                if not page.data:  # unknown, or not ingested yet
                    return None
                # The first call asks Langfuse for the project id, with a blocking client.
                url = await asyncio.to_thread(self.trace_url, trace_id)
        except Exception:
            # The admin still sees messages and actions (B2 UC28).
            logger.warning("Cannot read trace %s from Langfuse", trace_id, exc_info=True)
            return None
        spans = sorted((_span(o) for o in page.data), key=lambda s: s.started_at)
        return TraceDetail(trace_id=trace_id, url=url, spans=spans)

    def shutdown(self) -> None:
        self._client.shutdown()


def _span(observation: Any) -> TraceSpan:
    usage = observation.usage_details or {}
    latency = observation.latency  # seconds
    return TraceSpan(
        id=observation.id,
        parent_id=observation.parent_observation_id,
        type=observation.type,
        name=observation.name,
        started_at=observation.start_time,
        latency_ms=None if latency is None else round(latency * 1000),
        model=observation.model,
        input_tokens=_tokens(usage, "input"),
        output_tokens=_tokens(usage, "output"),
        cost_usd=observation.total_cost,
        level=getattr(observation.level, "value", observation.level),  # an enum in the SDK
        status_message=observation.status_message,
        input=_clip(observation.input),
        output=_clip(observation.output),
    )


def _tokens(usage: dict[str, int], side: str) -> int | None:
    """Langfuse splits a side into parts ("input", "input_cache_read", ...): all of them count."""
    parts = [n for key, n in usage.items() if key == side or key.startswith(f"{side}_")]
    return sum(parts) if parts else None


def _clip(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_IO_CHARS:
        return value[:MAX_IO_CHARS] + "…"
    return value

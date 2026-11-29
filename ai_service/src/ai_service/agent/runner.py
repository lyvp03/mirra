"""AgentRunner (B6 4-1, B7 3-4): runs one turn and turns graph output into ChatEvents.

stream_mode=["messages", "updates"]:
- "messages": token chunks of the `agent` node -> `token`;
- "updates": an AIMessage with a tool call -> `tool.start`; the ToolMessage of the tool that ran ->
  `tool.end` (+ `card.<type>` from its artifact).
Graph failures become AppError with an in-stream code; the caller sends them as `error` events.

Guardrail (B7 6-3, 6-5): check_input runs before the graph; a block yields one internal
`_guardrail` event and the graph never runs (the message stays out of state). check_output runs
once the answer is complete; a violation yields `message.replace` (safe text, cards kept), replaces
the AIMessage in state and yields `_guardrail` with the flag. Events starting with "_" are for
ChatService only and never reach the browser.

Off topic (ADR 0008): a SAFE message the scope check calls off topic gets OFF_TOPIC_TEXT as a plain
`token` and the graph never runs; like a block it stays out of state. It is an ordinary answer
for ChatService (saved, no flag); only the trace marks it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError

from ai_service.adapters.trace_store import (
    NullTraceStore,
    TraceStore,
    TurnTrace,
    trace_user_id,
)
from ai_service.agent.graph import (
    ONE_TOOL_AT_A_TIME,
    AgentGraphFactory,
    LLMUnavailableError,
    history_window,
)
from ai_service.agent.guardrail import OFF_TOPIC_TEXT, SAFE_TEXT, Guardrail
from ai_service.agent.state import AgentContext
from ai_service.core.errors import AppError
from ai_service.domain.chat import ChatActor, ChatEvent, PageContext
from ai_service.domain.guardrail import GuardrailResult
from ai_service.domain.roles import Role

RECURSION_LIMIT = 20  # B7 3-5, then AGENT_STEP_LIMIT
GUARDRAIL_EVENT = "_guardrail"  # internal: {"stage": "input" | "output", "flag": ...}

Decision = Literal["approved", "rejected", "superseded"]


@dataclass(frozen=True)
class AgentInput:
    text: str
    trace_id: str


class AgentRunner:
    def __init__(
        self,
        factory: AgentGraphFactory,
        guardrail: Guardrail | None = None,
        trace_store: TraceStore | None = None,
    ) -> None:
        # Production always passes a Guardrail and a TraceStore (main.py); None only in tests.
        self._factory = factory
        self._guardrail = guardrail
        self._traces = trace_store or NullTraceStore()

    async def stream(
        self, thread_id: UUID, actor: ChatActor, input: AgentInput
    ) -> AsyncIterator[ChatEvent]:
        turn = self._traces.start_turn(
            trace_id=input.trace_id,
            session_id=str(thread_id),
            user_id=trace_user_id(actor),
            input=input.text,
            metadata={
                "prompt_version": self._factory.prompt_version(actor.role),
                "role": actor.role.value,
            },
        )
        try:
            if self._guardrail is not None:
                verdict = await self._check_input(turn, input.text)
                if verdict.blocked:
                    turn.end(
                        level="WARNING",
                        status_message=f"input blocked: {verdict.flag}",
                        metadata={"guardrail_flag": verdict.flag},
                    )
                    yield ChatEvent(GUARDRAIL_EVENT, {"stage": "input", "flag": verdict.flag})
                    return
                if verdict.off_topic:
                    turn.end(output=OFF_TOPIC_TEXT, metadata={"off_topic": True})
                    yield ChatEvent("token", {"text": OFF_TOPIC_TEXT})
                    return
            async for event in self._run_graph(thread_id, actor, input, turn):
                yield event
            flag = None
            if self._guardrail is not None:
                async for event in self._check_output(turn, thread_id, actor.role, input.text):
                    if event.type == GUARDRAIL_EVENT:
                        flag = event.data["flag"]
                    yield event
            answer = await self._final_answer(thread_id, actor.role)
            turn.end(output=answer, metadata={"guardrail_flag": flag} if flag else None)
        except AppError as exc:
            turn.end(level="ERROR", status_message=exc.code)
            raise
        except Exception as exc:
            turn.end(level="ERROR", status_message=type(exc).__name__)
            raise
        finally:
            turn.end(level="WARNING", status_message="stream closed early")  # no-op once ended

    async def _check_input(self, turn: TurnTrace, text: str) -> GuardrailResult:
        assert self._guardrail is not None
        verdict = await self._guardrail.check_input(text)
        turn.guardrail("check-input", text, _verdict(verdict))
        if verdict.classifier_skipped:
            turn.event("guardrail-classifier-skipped", {"reason": verdict.reason}, "WARNING")
        if verdict.scope_skipped:
            turn.event("guardrail-scope-skipped", {}, "WARNING")
        return verdict

    async def _run_graph(
        self, thread_id: UUID, actor: ChatActor, input: AgentInput, turn: TurnTrace
    ) -> AsyncIterator[ChatEvent]:
        graph = self._factory.build(actor.role)
        labels = self._factory.labels(actor.role)
        context = AgentContext(
            conversation_id=thread_id,
            role=actor.role,
            user_id=actor.user_id,
            guest_session_id=actor.guest_session_id,
            access_token=actor.access_token,
            trace_id=input.trace_id,
        )
        config: RunnableConfig = {
            **_config(thread_id),
            "callbacks": turn.callbacks,
            "metadata": turn.langchain_metadata,
        }
        try:
            async for mode, payload in graph.astream(
                {"messages": [HumanMessage(input.text)]},
                config,
                context=context,
                stream_mode=["messages", "updates"],
            ):
                for event in _events(mode, payload, labels):
                    yield event
        except GraphRecursionError as exc:
            raise AppError("AGENT_STEP_LIMIT", "recursion limit reached") from exc
        except LLMUnavailableError as exc:
            raise AppError("LLM_UNAVAILABLE", str(exc)) from exc

    async def _check_output(
        self, turn: TurnTrace, thread_id: UUID, role: Role, user_text: str
    ) -> AsyncIterator[ChatEvent]:
        assert self._guardrail is not None
        graph = self._factory.build(role)
        messages = (await graph.aget_state(_config(thread_id))).values.get("messages", [])
        answer = messages[-1] if messages else None
        if not isinstance(answer, AIMessage) or answer.tool_calls:
            return
        tool_data = [m.text for m in history_window(messages) if isinstance(m, ToolMessage)]
        # ADR 0007: amounts the user typed this turn are an allowed source too.
        verdict = self._guardrail.check_output(answer.text, [*tool_data, user_text])
        # B7 6-5: the original answer survives only in the trace.
        original = {"original_answer": answer.text} if verdict.blocked else None
        turn.guardrail("check-output", answer.text, _verdict(verdict), original)
        if not verdict.blocked:
            return
        # Same id: add_messages overwrites the answer in the checkpoint (B7 6-5 step 3).
        await graph.aupdate_state(
            _config(thread_id),
            {"messages": [AIMessage(content=SAFE_TEXT, id=answer.id)]},
            as_node="agent",
        )
        yield ChatEvent("message.replace", {"text": SAFE_TEXT})
        yield ChatEvent(GUARDRAIL_EVENT, {"stage": "output", "flag": verdict.flag})

    async def _final_answer(self, thread_id: UUID, role: Role) -> str | None:
        messages = (await self.state(thread_id, role)).get("messages", [])
        last = messages[-1] if messages else None
        return last.text if isinstance(last, AIMessage) and not last.tool_calls else None

    async def resume(
        self, thread_id: UUID, actor: ChatActor, decision: Decision
    ) -> AsyncIterator[ChatEvent]:
        raise NotImplementedError("Resuming a confirmation (UC16) comes in assistant plan P2")
        yield  # pragma: no cover - makes this an async generator like stream()

    async def set_page_context(self, thread_id: UUID, role: Role, page: PageContext | None) -> None:
        """Written once when the conversation is created (B7 2-3)."""
        await self._factory.build(role).aupdate_state(_config(thread_id), {"page_context": page})

    async def state(self, thread_id: UUID, role: Role) -> dict[str, Any]:
        snapshot = await self._factory.build(role).aget_state(_config(thread_id))
        return dict(snapshot.values)


def _config(thread_id: UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(thread_id)}, "recursion_limit": RECURSION_LIMIT}


def _events(mode: str, payload: Any, labels: dict[str, str]) -> Iterator[ChatEvent]:
    if mode == "messages":
        chunk, metadata = payload
        if metadata.get("langgraph_node") == "agent" and isinstance(chunk, AIMessageChunk):
            text = chunk.content if isinstance(chunk.content, str) else chunk.text
            if text:
                yield ChatEvent("token", {"text": text})
        return
    for update in payload.values():
        for message in (update or {}).get("messages", []):
            yield from _update_events(message, labels)


def _update_events(message: Any, labels: dict[str, str]) -> Iterator[ChatEvent]:
    if isinstance(message, AIMessage) and message.tool_calls:
        name = message.tool_calls[0]["name"]  # only the first one runs
        yield ChatEvent("tool.start", {"tool": name, "label": labels.get(name, name)})
    elif isinstance(message, ToolMessage) and message.content != ONE_TOOL_AT_A_TIME:
        name = message.name or ""
        ok = message.status != "error"
        yield ChatEvent("tool.end", {"tool": name, "label": labels.get(name, name), "ok": ok})
        if ok and isinstance(message.artifact, dict) and "type" in message.artifact:
            yield ChatEvent(f"card.{message.artifact['type']}", message.artifact)


def _verdict(result: GuardrailResult) -> dict[str, Any]:
    return {
        "blocked": result.blocked,
        "flag": result.flag,
        "reason": result.reason,
        "classifier_skipped": result.classifier_skipped,
        "off_topic": result.off_topic,
        "scope_skipped": result.scope_skipped,
    }

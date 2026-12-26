"""AgentRunner (B6 4-1, B7 3-4): runs one turn and turns graph output into ChatEvents.

stream_mode=["messages", "updates"]:
- "messages": token chunks of the `agent` node -> `token`;
- "updates": an AIMessage with a tool call -> `tool.start`; the ToolMessage of the tool that ran ->
  `tool.end` (+ `card.<type>` from its artifact).
Graph failures become AppError with an in-stream code; the caller sends them as `error` events.

Guardrail (B7 6-3, 6-5): check_input runs before the graph; a block yields one internal
`_guardrail` event and the graph never runs (the message stays out of state). check_output runs
once the run is over, on everything the assistant said in it (text before a tool call reaches the
same bubble); a violation yields `message.replace` (safe text, cards kept), replaces the wrong
AIMessages in state and yields `_guardrail` with the flag. Events starting with "_" are for
ChatService only and never reach the browser.

Write tools (B7 3-3, 3-4): when the graph stops at `interrupt`, the runner stores the
PendingAction and emits `action.pending` as the last event. `resume` continues with the
user's decision; the result of a confirmed write also emits `action.result`, whose `ok` says
whether core accepted the write (ADR 0021; shape in domain.chat.action_result).

Off topic (ADR 0008): a SAFE message the scope check calls off topic gets OFF_TOPIC_TEXT as a plain
`token` and the graph never runs; like a block it stays out of state. It is an ordinary answer
for ChatService (saved, no flag); only the trace marks it.

Mixed (ADR 0050): the graph gets the shop part of the message only, and code ends the answer with
a fixed sentence about the rest. That sentence, like the cut part, stays out of state.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.types import Command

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
from ai_service.agent.guardrail import OFF_TOPIC_TEXT, SAFE_TEXT, Guardrail, mixed_text
from ai_service.agent.state import AgentContext
from ai_service.core.cost import CostRecorder, CostRef, Feature
from ai_service.core.errors import AppError
from ai_service.core.settings_provider import SettingsProvider, StaticSettings
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import (
    ActionStatus,
    ChatActor,
    ChatEvent,
    PageContext,
    action_result,
)
from ai_service.domain.guardrail import GuardrailResult
from ai_service.domain.roles import Role
from ai_service.models.conversation import PendingAction
from ai_service.repositories.conversation import PendingActionRepository

RECURSION_LIMIT = 20  # B7 3-5, then AGENT_STEP_LIMIT
GUARDRAIL_EVENT = "_guardrail"  # internal: {"stage": "input" | "output", "flag": ...}
_INTERRUPT_EVENT = "_interrupt"  # internal: the payload of the confirm interrupt
ACTION_TTL = timedelta(minutes=10)  # chat.action_ttl_minutes
FAILED_PREFIX = "Không thực hiện được: "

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
        uow_factory: Callable[[], UnitOfWork] | None = None,
        action_ttl: timedelta = ACTION_TTL,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        costs: CostRecorder | None = None,
        settings: SettingsProvider | None = None,
    ) -> None:
        # Production passes a Guardrail, a TraceStore and a unit of work (main.py); None
        # only in tests that need none of them.
        self._factory = factory
        self._guardrail = guardrail
        self._traces = trace_store or NullTraceStore()
        self._uow_factory = uow_factory
        self._action_ttl = action_ttl
        self._clock = clock
        self._costs = costs
        self._settings = settings or StaticSettings()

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
        text, mixed = input.text, False
        with _closing(turn):
            if self._guardrail is not None:
                verdict = await self._check_input(turn, thread_id, input.text, actor.role)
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
                if verdict.shop_part:
                    text, mixed = verdict.shop_part, True
            graph_input = {"messages": [HumanMessage(text)]}
            events = self._execute(thread_id, actor, graph_input, input.trace_id, turn, mixed=mixed)
            async for event in events:
                yield event

    async def resume(
        self,
        thread_id: UUID,
        actor: ChatActor,
        decision: Decision,
        trace_id: str | None = None,
    ) -> AsyncIterator[ChatEvent]:
        """Continue a run waiting at `confirm`. "superseded" ends it without a model call."""
        trace_id = trace_id or uuid4().hex
        pending = await self.pending_action(thread_id, actor.role)
        turn = self._traces.start_turn(
            trace_id=trace_id,
            session_id=str(thread_id),
            user_id=trace_user_id(actor),
            input=f"decision: {decision}",
            metadata={
                "prompt_version": self._factory.prompt_version(actor.role),
                "role": actor.role.value,
            },
        )
        with _closing(turn):
            command = Command(resume={"decision": decision})
            confirmed = pending if decision == "approved" else None
            events = self._execute(thread_id, actor, command, trace_id, turn, confirmed)
            async for event in events:
                yield event

    async def pending_action(self, thread_id: UUID, role: Role) -> dict[str, Any] | None:
        """The interrupt payload the conversation is waiting on, if any."""
        snapshot = await self._factory.build(role).aget_state(_config(thread_id))
        return snapshot.interrupts[0].value if snapshot.interrupts else None

    async def _execute(
        self,
        thread_id: UUID,
        actor: ChatActor,
        graph_input: Any,
        trace_id: str,
        turn: TurnTrace,
        confirmed: dict[str, Any] | None = None,
        mixed: bool = False,
    ) -> AsyncIterator[ChatEvent]:
        """Run the graph, check the output, then record the action it stopped at, if any."""
        pending: dict[str, Any] | None = None
        said: list[AIMessage] = []  # the model's texts of this run
        events = self._run_graph(thread_id, actor, graph_input, trace_id, turn, confirmed, said)
        async for event in events:
            if event.type == _INTERRUPT_EVENT:
                pending = event.data
            else:
                yield event
        flag = None
        if self._guardrail is not None:
            async for event in self._check_output(turn, thread_id, actor.role, said):
                if event.type == GUARDRAIL_EVENT:
                    flag = event.data["flag"]
                yield event
        answer = await self._final_answer(thread_id, actor.role)
        metadata: dict[str, Any] = {"guardrail_flag": flag} if flag else {}
        if mixed:  # after the output check, whose replacement would take the sentence away
            spoken = _joined(said)
            rest = mixed_text(spoken)
            yield ChatEvent("token", {"text": f"\n\n{rest}" if spoken else rest})
            answer = f"{answer}\n\n{rest}" if answer else rest
            metadata["mixed"] = True
        if pending is not None:
            metadata["pending_action"] = pending["tool"]
        turn.end(output=answer, metadata=metadata or None)
        if pending is not None:
            yield await self._record(thread_id, pending)

    async def _record(self, thread_id: UUID, pending: dict[str, Any]) -> ChatEvent:
        default = int(self._action_ttl.total_seconds() // 60)
        minutes = await self._settings.get("chat.action_ttl_minutes", default)
        expires_at = self._clock() + timedelta(minutes=minutes)
        if self._uow_factory is not None:
            action = PendingAction(
                id=UUID(pending["action_id"]),
                conversation_id=thread_id,
                tool_name=pending["tool"],
                args=pending["args"],
                status=ActionStatus.PENDING,
                expires_at=expires_at,
            )
            async with self._uow_factory() as uow:
                expires_at = await PendingActionRepository(uow.session).upsert(action)
                await uow.commit()
        data = {key: pending[key] for key in ("action_id", "tool", "summary")}
        return ChatEvent("action.pending", {**data, "expires_at": expires_at.isoformat()})

    async def _check_input(
        self, turn: TurnTrace, thread_id: UUID, text: str, role: Role
    ) -> GuardrailResult:
        assert self._guardrail is not None
        verdict = await self._guardrail.check_input(
            text, CostRef(conversation_id=thread_id), role=role
        )
        turn.guardrail("check-input", text, _verdict(verdict))
        if verdict.classifier_skipped:
            turn.event("guardrail-classifier-skipped", {"reason": verdict.reason}, "WARNING")
        if verdict.scope_skipped:
            turn.event("guardrail-scope-skipped", {}, "WARNING")
        return verdict

    async def _run_graph(
        self,
        thread_id: UUID,
        actor: ChatActor,
        graph_input: Any,
        trace_id: str,
        turn: TurnTrace,
        confirmed: dict[str, Any] | None,
        said: list[AIMessage],
    ) -> AsyncIterator[ChatEvent]:
        graph = self._factory.build(actor.role)
        labels = self._factory.labels(actor.role)
        context = AgentContext(
            conversation_id=thread_id,
            role=actor.role,
            user_id=actor.user_id,
            guest_session_id=actor.guest_session_id,
            access_token=actor.access_token,
            trace_id=trace_id,
        )
        config: RunnableConfig = {
            **_config(thread_id),
            "callbacks": turn.callbacks,
            "metadata": turn.langchain_metadata,
        }
        usage = [0, 0]  # input, output tokens of every model call of this run
        try:
            async for mode, payload in graph.astream(
                graph_input, config, context=context, stream_mode=["messages", "updates"]
            ):
                if mode == "updates":
                    _add_usage(usage, payload)
                    said.extend(_spoken(payload))
                for event in _events(mode, payload, labels, confirmed):
                    yield event
        except GraphRecursionError as exc:
            raise AppError("AGENT_STEP_LIMIT", "recursion limit reached") from exc
        except LLMUnavailableError as exc:
            raise AppError("LLM_UNAVAILABLE", str(exc)) from exc
        finally:  # tokens are paid for even when the run fails later
            await self._record_usage(thread_id, usage)

    async def _record_usage(self, thread_id: UUID, usage: list[int]) -> None:
        if self._costs is not None and any(usage):
            await self._costs.record_tokens(
                Feature.CHAT,
                self._factory.model_id("chat"),
                usage[0],
                usage[1],
                CostRef(conversation_id=thread_id),
            )

    async def _check_output(
        self, turn: TurnTrace, thread_id: UUID, role: Role, said: list[AIMessage]
    ) -> AsyncIterator[ChatEvent]:
        assert self._guardrail is not None
        if not said:
            return
        graph = self._factory.build(role)
        messages = (await graph.aget_state(_config(thread_id))).values.get("messages", [])
        tool_data = [m.text for m in history_window(messages) if isinstance(m, ToolMessage)]
        # ADR 0007: amounts the user typed this turn are an allowed source too. A resumed turn
        # has no new message, so this is the request that led to the action.
        typed = next((m.text for m in reversed(messages) if isinstance(m, HumanMessage)), "")
        sources = [*tool_data, typed]
        checked = [(m, self._guardrail.check_output(m.text, sources)) for m in said]
        wrong = [(m, result) for m, result in checked if result.blocked]
        verdict = wrong[0][1] if wrong else checked[-1][1]
        # B7 6-5: the original text survives only in the trace.
        original = {"original_answer": _joined(m for m, _ in wrong)} if wrong else None
        turn.guardrail("check-output", _joined(said), _verdict(verdict), original)
        if not wrong:
            return
        last = messages[-1]
        # A run waiting at `confirm` is left alone: an update would drop its interrupt.
        if not (isinstance(last, AIMessage) and last.tool_calls):
            # Same ids: add_messages overwrites them in the checkpoint (B7 6-5 step 3). Tool
            # calls stay, their results follow them in the history.
            safe = [
                AIMessage(content=SAFE_TEXT, id=m.id, tool_calls=m.tool_calls) for m, _ in wrong
            ]
            await graph.aupdate_state(_config(thread_id), {"messages": safe}, as_node="agent")
        yield ChatEvent("message.replace", {"text": SAFE_TEXT})
        yield ChatEvent(GUARDRAIL_EVENT, {"stage": "output", "flag": verdict.flag})

    async def _final_answer(self, thread_id: UUID, role: Role) -> str | None:
        messages = (await self.state(thread_id, role)).get("messages", [])
        last = messages[-1] if messages else None
        return last.text if isinstance(last, AIMessage) and not last.tool_calls else None

    async def set_page_context(self, thread_id: UUID, role: Role, page: PageContext | None) -> None:
        """Written once when the conversation is created (B7 2-3)."""
        await self._factory.build(role).aupdate_state(_config(thread_id), {"page_context": page})

    async def state(self, thread_id: UUID, role: Role) -> dict[str, Any]:
        snapshot = await self._factory.build(role).aget_state(_config(thread_id))
        return dict(snapshot.values)


def _config(thread_id: UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(thread_id)}, "recursion_limit": RECURSION_LIMIT}


def _joined(messages: Iterable[AIMessage]) -> str:
    return "\n".join(m.text for m in messages)


def _spoken(payload: dict[str, Any]) -> Iterator[AIMessage]:
    for message in (payload.get("agent") or {}).get("messages", []):
        if isinstance(message, AIMessage) and message.text:
            yield message


def _add_usage(total: list[int], payload: dict[str, Any]) -> None:
    update = payload.get("agent") or {}
    for message in update.get("messages", []):
        if usage := getattr(message, "usage_metadata", None):
            total[0] += usage["input_tokens"]
            total[1] += usage["output_tokens"]


@contextmanager
def _closing(turn: TurnTrace) -> Iterator[None]:
    """End the trace of a turn however the turn ends."""
    try:
        yield
    except AppError as exc:
        turn.end(level="ERROR", status_message=exc.code)
        raise
    except Exception as exc:
        turn.end(level="ERROR", status_message=type(exc).__name__)
        raise
    finally:
        turn.end(level="WARNING", status_message="stream closed early")  # no-op once ended


def _events(
    mode: str, payload: Any, labels: dict[str, str], confirmed: dict[str, Any] | None = None
) -> Iterator[ChatEvent]:
    if mode == "messages":
        chunk, metadata = payload
        if metadata.get("langgraph_node") == "agent" and isinstance(chunk, AIMessageChunk):
            text = chunk.content if isinstance(chunk.content, str) else chunk.text
            if text:
                yield ChatEvent("token", {"text": text})
        return
    for node, update in payload.items():
        if node == "__interrupt__":
            yield ChatEvent(_INTERRUPT_EVENT, update[0].value)
        elif node != "confirm":  # `confirm` writes results for calls that never ran
            for message in (update or {}).get("messages", []):
                yield from _update_events(message, labels)
                if node == "run_write" and confirmed and message.content != ONE_TOOL_AT_A_TIME:
                    yield _action_result(confirmed, message)


def _action_result(pending: dict[str, Any], result: ToolMessage) -> ChatEvent:
    failed = result.status == "error"
    summary = pending["summary"]
    return action_result(
        pending["action_id"],
        ActionStatus.CONFIRMED,
        f"{FAILED_PREFIX}{summary}" if failed else summary,
        ok=not failed,
    )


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
        "scope_reason": result.scope_reason,
        "shop_part": result.shop_part,
    }

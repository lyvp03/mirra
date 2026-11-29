"""AgentGraphFactory (B6 4-1, B7 3-2): four nodes.

START -> agent -> END, or -> tools -> agent (read tools), or -> confirm (write tools) ->
run_write -> agent. `confirm` interrupts until the user decides; rejected goes back to `agent`,
superseded ends the run (B7 3-3). Only `run_write` may run a write tool.

Rules enforced here (B7):
- one tool per model turn: only the first tool_call runs, the others get a fixed ToolMessage (3-2);
- at most 5 tool calls per user message: then the model is called without tools (2-7);
- history sent to the model = last ~8000 tokens starting at a user message (2-4);
- core 4xx -> ToolMessage "Lỗi <code>: <detail>"; core 5xx -> read tools retry once (3-5);
- every tool_call gets a ToolMessage, whichever branch it takes (2-6).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid5

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
    trim_messages,
)
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import get_async_callback_manager_for_config
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime, get_runtime
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from ai_service.adapters.llm import LLMProvider
from ai_service.agent.prompt_builder import PromptBuilder
from ai_service.agent.state import AgentContext, AgentState
from ai_service.agent.tools.base import AgentTool, ToolRuntime
from ai_service.core.errors import AppError
from ai_service.domain.roles import Role

MAX_TOOL_CALLS_PER_TURN = 5
HISTORY_MAX_TOKENS = 8000
MAX_TOOL_CONTENT_CHARS = 3200  # about 800 tokens (B7 4-3)
ONE_TOOL_AT_A_TIME = "mỗi lần chỉ gọi một công cụ"  # fixed text, B7 3-2
REJECTED_TEXT = "Người dùng đã từ chối."  # B7 3-3
SUPERSEDED_TEXT = "Đã bỏ qua vì người dùng gửi yêu cầu khác."  # B7 3-3
UNKNOWN_RESULT_TEXT = "Không rõ kết quả: lượt trước bị gián đoạn. Hãy kiểm tra lại."


class LLMUnavailableError(Exception):
    """The chat model failed after its retry (B7 3-5)."""


class ToolRegistryLike(Protocol):  # structural type, so tests can pass a stub registry
    def tools_for(self, role: Role) -> Sequence[AgentTool]: ...


def tool_calls_this_turn(messages: Sequence[AnyMessage]) -> int:
    """ToolMessages since the last user message (B7 2-7: no extra state field)."""
    count = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, ToolMessage):
            count += 1
    return count


def action_id_for(conversation_id: UUID, tool_call_id: str) -> UUID:
    """The same call always has the same id, however often `confirm` re-runs (B7 3-3)."""
    return uuid5(conversation_id, tool_call_id)


def close_dangling_calls(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """Add a placeholder result after any tool_call that never got one (an interrupted run),
    because providers reject such a history. The stored state is left as it is."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    out: list[AnyMessage] = []
    for message in messages:
        out.append(message)
        if isinstance(message, AIMessage):
            out += [
                ToolMessage(UNKNOWN_RESULT_TEXT, tool_call_id=c["id"], name=c["name"])
                for c in message.tool_calls
                if c["id"] not in answered
            ]
    return out


def wrap_tool_data(tool: str, content: str) -> str:
    """Layer 2 (B7 6-4): tool output is data; `<` inside is escaped so it cannot close the tag."""
    return f'<tool_data tool="{tool}">{content.replace("<", "&lt;")}</tool_data>'


def history_window(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """The part of the history sent to the model (B7 2-4); layer 3 checks against its tool data."""
    return trim_messages(
        messages,
        max_tokens=HISTORY_MAX_TOKENS,
        strategy="last",
        start_on="human",
        token_counter=count_tokens_approximately,
    )


def _error(call: ToolCall, code: str, detail: str) -> ToolMessage:
    return ToolMessage(
        wrap_tool_data(call["name"], f"Lỗi {code}: {detail}"),
        tool_call_id=call["id"],
        name=call["name"],
        status="error",
    )


def _cap(text: str) -> str:
    if len(text) <= MAX_TOOL_CONTENT_CHARS:
        return text
    return text[: MAX_TOOL_CONTENT_CHARS - 1] + "…"


def _short(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in err['loc']) or 'args'}: {err['msg']}" for err in exc.errors()
    )


def _detail(exc: AppError) -> str:
    fields = "; ".join(f"{e.field}: {e.message}" for e in exc.errors)
    return exc.detail or fields or exc.code


async def run_tool(
    tool: AgentTool | None, call: ToolCall, context: AgentContext, *, confirmed: bool = False
) -> ToolMessage:
    """Run one tool call. A write tool runs only with `confirmed` (node `run_write`)."""
    if tool is None:
        return _error(call, "FORBIDDEN", "công cụ không khả dụng với vai trò này")
    try:
        args = tool.args_schema.model_validate(call["args"])
    except ValidationError as exc:
        return _error(call, "VALIDATION_ERROR", _short(exc))
    if tool.requires_confirmation and not confirmed:
        try:  # why no card was shown; if nothing objects, refuse all the same (BR17)
            await tool.preflight(args, ToolRuntime(context))
        except AppError as exc:
            return _error(call, exc.code, _detail(exc))
        return _error(call, "FORBIDDEN", "thao tác ghi cần người dùng xác nhận")
    attempts = 1 if tool.requires_confirmation else 2  # write tools never retry (B7 3-5)
    for attempt in range(1, attempts + 1):
        try:
            result = await tool.run(args, ToolRuntime(context))
        except AppError as exc:
            if exc.status >= 500 and attempt < attempts:
                continue
            return _error(call, exc.code, _detail(exc))
        artifact = result.card.model_dump(mode="json") if result.card else None
        return ToolMessage(
            wrap_tool_data(call["name"], _cap(result.content)),
            tool_call_id=call["id"],
            name=call["name"],
            artifact=artifact,
        )
    raise AssertionError("unreachable: the loop always returns")


def _skipped(calls: Sequence[ToolCall]) -> list[ToolMessage]:
    return [
        ToolMessage(ONE_TOOL_AT_A_TIME, tool_call_id=c["id"], name=c["name"], status="error")
        for c in calls
    ]


async def _traced_run_tool(
    tool: AgentTool | None,
    call: ToolCall,
    runtime: Runtime[AgentContext],
    config: RunnableConfig,
    *,
    confirmed: bool = False,
) -> ToolMessage:
    """Run the tool inside LangChain tool callbacks, so tracers record a `tool` observation with
    the call id (Langfuse best practice) instead of only the `tools` node span."""
    metadata = {**(config.get("metadata") or {}), "tool_call_id": call["id"]}
    manager = get_async_callback_manager_for_config({**config, "metadata": metadata})
    run = await manager.on_tool_start(
        {"name": call["name"], "description": tool.description if tool else ""},
        json.dumps(call["args"], ensure_ascii=False),
        inputs=call["args"],
        name=call["name"],
    )
    message = await run_tool(tool, call, runtime.context, confirmed=confirmed)
    await run.on_tool_end(message.content)
    return message


class AgentGraphFactory:
    def __init__(
        self,
        llm: LLMProvider,
        registry: ToolRegistryLike,
        prompts: PromptBuilder,
        checkpointer: BaseCheckpointSaver,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._llm = llm
        self._registry = registry
        self._prompts = prompts
        self._checkpointer = checkpointer
        self._clock = clock
        self._graphs: dict[Role, CompiledStateGraph] = {}

    def build(self, role: Role) -> CompiledStateGraph:
        """One compiled graph per role (its tool set), built once."""
        if role not in self._graphs:
            self._graphs[role] = self._compile(role)
        return self._graphs[role]

    def prompt_version(self, role: Role) -> str:
        """B7 5-7: recorded on every trace."""
        return self._prompts.version(role)

    def model_id(self, purpose: str) -> str:
        return self._llm.model_id(purpose)

    def labels(self, role: Role) -> dict[str, str]:
        return {tool.name: tool.label for tool in self._registry.tools_for(role)}

    def _compile(self, role: Role) -> CompiledStateGraph:
        tools = list(self._registry.tools_for(role))
        by_name = {tool.name: tool for tool in tools}
        graph = StateGraph(AgentState, context_schema=AgentContext)
        graph.add_node("agent", self._agent_node(role, tools))
        graph.add_node("tools", self._tools_node(by_name))
        graph.add_node("confirm", self._confirm_node(by_name), destinations=_AFTER_CONFIRM)
        graph.add_node("run_write", self._run_write_node(by_name))
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", _router(by_name), ["tools", "confirm", END])
        graph.add_edge("tools", "agent")
        graph.add_edge("run_write", "agent")
        return graph.compile(checkpointer=self._checkpointer)

    def _agent_node(self, role: Role, tools: list[AgentTool]) -> Callable[..., Any]:
        schemas = [tool.llm_schema() for tool in tools]

        async def agent(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
            messages = state["messages"]
            exhausted = tool_calls_this_turn(messages) >= MAX_TOOL_CALLS_PER_TURN
            system = SystemMessage(
                self._prompts.system_prompt(
                    role, state.get("page_context"), self._clock(), exhausted
                )
            )
            history = history_window(close_dangling_calls(messages))
            try:
                runnable = (
                    self._llm.chat_model("chat")
                    if exhausted or not schemas
                    else self._llm.bind_tools("chat", schemas)
                )
                response = await runnable.ainvoke([system, *history])
            except Exception as exc:
                raise LLMUnavailableError(f"{type(exc).__name__}: {exc}") from exc
            return {"messages": [response]}

        return agent

    def _tools_node(self, by_name: dict[str, AgentTool]) -> Callable[..., Any]:
        async def tools(
            state: AgentState, runtime: Runtime[AgentContext], config: RunnableConfig
        ) -> dict[str, Any]:
            last = state["messages"][-1]
            assert isinstance(last, AIMessage) and last.tool_calls
            first, *extra = last.tool_calls
            out = [await _traced_run_tool(by_name.get(first["name"]), first, runtime, config)]
            # Every tool_call must get its ToolMessage, or the next model call is rejected.
            return {"messages": out + _skipped(extra)}

        return tools

    def _confirm_node(self, by_name: dict[str, AgentTool]) -> Callable[..., Any]:
        async def confirm(state: AgentState, runtime: Runtime[AgentContext]) -> Command:
            # Re-runs from the start on resume: nothing here may write (B7 3-3).
            first, *extra = _pending_calls(state)
            tool = by_name[first["name"]]
            args = tool.args_schema.model_validate(first["args"])
            action_id = action_id_for(runtime.context.conversation_id, first["id"])
            decision = interrupt(
                {
                    "action_id": str(action_id),
                    "tool": first["name"],
                    "args": first["args"],
                    "summary": await tool.summary(args, ToolRuntime(runtime.context)),
                }
            )["decision"]
            if decision == "approved":
                return Command(goto="run_write")
            result = REJECTED_TEXT if decision == "rejected" else SUPERSEDED_TEXT
            answer = ToolMessage(result, tool_call_id=first["id"], name=first["name"])
            return Command(
                goto="agent" if decision == "rejected" else END,
                update={"messages": [answer, *_skipped(extra)]},
            )

        return confirm

    def _run_write_node(self, by_name: dict[str, AgentTool]) -> Callable[..., Any]:
        async def run_write(
            state: AgentState, runtime: Runtime[AgentContext], config: RunnableConfig
        ) -> dict[str, Any]:
            first, *extra = _pending_calls(state)
            result = await _traced_run_tool(
                by_name.get(first["name"]), first, runtime, config, confirmed=True
            )
            return {"messages": [result, *_skipped(extra)]}

        return run_write


_AFTER_CONFIRM = ("run_write", "agent", END)


def _pending_calls(state: AgentState) -> list[ToolCall]:
    last = state["messages"][-1]
    assert isinstance(last, AIMessage) and last.tool_calls
    return last.tool_calls


def _router(by_name: dict[str, AgentTool]) -> Callable[..., Any]:
    # No injected runtime parameter: `aupdate_state` (guardrail replace) also runs this
    # route, without a run context. It is only needed, and only there, for a write call.
    async def route(state: AgentState) -> str:
        last = state["messages"][-1]
        if not (isinstance(last, AIMessage) and last.tool_calls):
            return END
        call = last.tool_calls[0]  # only the first call runs (B7 3-2)
        tool = by_name.get(call["name"])
        if tool is None or not tool.requires_confirmation:
            return "tools"
        try:  # a call that cannot run gets an error instead of a confirmation card (B7 4-6)
            args = tool.args_schema.model_validate(call["args"])
            context = get_runtime(AgentContext).context
            await tool.preflight(args, ToolRuntime(context))
        except (ValidationError, AppError):
            return "tools"  # the tools node repeats the check and reports it to the model
        return "confirm"

    return route

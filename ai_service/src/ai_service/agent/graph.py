"""AgentGraphFactory (B6 4-1, B7 3-2): START -> agent -> (tools -> agent)* -> END.

P1 has the `agent` and `tools` nodes. `confirm` and `run_write` (write tools, UC16) join in P2;
until then no registered tool requires confirmation.

Rules enforced here (B7):
- one tool per model turn: only the first tool_call runs, the others get a fixed ToolMessage (3-2);
- at most 5 tool calls per user message: then the model is called without tools (2-7);
- history sent to the model = last ~8000 tokens starting at a user message (2-4);
- core 4xx -> ToolMessage "Lỗi <code>: <detail>"; core 5xx -> read tools retry once (3-5).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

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
from langgraph.runtime import Runtime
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


async def run_tool(tool: AgentTool | None, call: ToolCall, context: AgentContext) -> ToolMessage:
    if tool is None:
        return _error(call, "FORBIDDEN", "công cụ không khả dụng với vai trò này")
    try:
        args = tool.args_schema.model_validate(call["args"])
    except ValidationError as exc:
        return _error(call, "VALIDATION_ERROR", _short(exc))
    attempts = 1 if tool.requires_confirmation else 2  # write tools never retry (B7 3-5)
    for attempt in range(1, attempts + 1):
        try:
            result = await tool.run(args, ToolRuntime(context))
        except AppError as exc:
            if exc.status >= 500 and attempt < attempts:
                continue
            return _error(call, exc.code, exc.detail or exc.code)
        artifact = result.card.model_dump(mode="json") if result.card else None
        return ToolMessage(
            wrap_tool_data(call["name"], _cap(result.content)),
            tool_call_id=call["id"],
            name=call["name"],
            artifact=artifact,
        )
    raise AssertionError("unreachable: the loop always returns")


async def _traced_run_tool(
    tool: AgentTool | None, call: ToolCall, runtime: Runtime[AgentContext], config: RunnableConfig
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
    message = await run_tool(tool, call, runtime.context)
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

    def labels(self, role: Role) -> dict[str, str]:
        return {tool.name: tool.label for tool in self._registry.tools_for(role)}

    def _compile(self, role: Role) -> CompiledStateGraph:
        tools = list(self._registry.tools_for(role))
        graph = StateGraph(AgentState, context_schema=AgentContext)
        graph.add_node("agent", self._agent_node(role, tools))
        graph.add_node("tools", self._tools_node({tool.name: tool for tool in tools}))
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", _route, ["tools", END])
        graph.add_edge("tools", "agent")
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
            history = history_window(messages)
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
            out += [
                ToolMessage(
                    ONE_TOOL_AT_A_TIME, tool_call_id=c["id"], name=c["name"], status="error"
                )
                for c in extra
            ]
            return {"messages": out}

        return tools


def _route(state: AgentState) -> str:
    last = state["messages"][-1]
    return "tools" if isinstance(last, AIMessage) and last.tool_calls else END

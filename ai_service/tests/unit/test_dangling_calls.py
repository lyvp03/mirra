"""CF-09: an interrupted run must not leave a history the model provider rejects."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from ai_service.agent.graph import UNKNOWN_RESULT_TEXT, close_dangling_calls


def call(call_id: str) -> dict:
    return {"name": "add_to_cart", "args": {}, "id": call_id}


def test_cf09_a_call_without_a_result_gets_a_placeholder_right_after_it() -> None:
    history = [
        HumanMessage("thêm vào giỏ"),
        AIMessage(content="", tool_calls=[call("a"), call("b")]),
        ToolMessage("ok", tool_call_id="a"),
        HumanMessage("còn đó không?"),
    ]
    closed = close_dangling_calls(history)
    assert [type(m).__name__ for m in closed] == [
        "HumanMessage", "AIMessage", "ToolMessage", "ToolMessage", "HumanMessage",
    ]  # fmt: skip
    assert closed[2].tool_call_id == "b" and closed[2].content == UNKNOWN_RESULT_TEXT
    assert len(history) == 4  # the stored messages are not touched


def test_cf09_a_complete_history_is_unchanged() -> None:
    history = [
        HumanMessage("hi"),
        AIMessage(content="", tool_calls=[call("a")]),
        ToolMessage("ok", tool_call_id="a"),
        AIMessage("Xong"),
    ]
    assert close_dangling_calls(history) == history

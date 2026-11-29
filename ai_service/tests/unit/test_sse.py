"""AS-07: SSE framing of ChatEvents (B5 5-2, 6-1)."""

from __future__ import annotations

import json

from ai_service.api.chat import encode_event
from ai_service.domain.chat import ChatEvent


def test_as07_event_and_json_data_lines() -> None:
    raw = encode_event(ChatEvent("token", {"text": "Đầm đẹp"}))
    text = raw.decode("utf-8")
    assert text.endswith("\n\n")
    event_line, data_line = text.strip("\n").split("\n")
    assert event_line == "event: token"
    assert data_line.startswith("data: ")
    assert json.loads(data_line.removeprefix("data: ")) == {"text": "Đầm đẹp"}
    assert "Đầm đẹp" in text  # UTF-8, not \\u escapes


def test_as07_newlines_inside_data_never_break_the_frame() -> None:
    text = encode_event(ChatEvent("token", {"text": "dòng 1\ndòng 2"})).decode("utf-8")
    assert text.count("\n\n") == 1
    assert len(text.strip("\n").split("\n")) == 2

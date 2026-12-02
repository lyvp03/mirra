"""UC16 over HTTP with the real database and checkpointer: B9 G2, G3, H1-H4 and CF-01..CF-09.

The chat model is scripted; core is the fake, which records every call and its token.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import text

from tests.catalog_data import user_id, variant_id
from tests.integration.chat_harness import BASE, Harness, sse_events

pytestmark = pytest.mark.integration

GRACE_S = variant_id("grace-top", "Trắng", "S")
ADD = {"slug": "grace-top", "color": "Trắng", "size": "S", "quantity": 1}


def tool_call(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def signed_in(harness: Harness, make_token, key: str, role: str, **claims: Any) -> dict[str, str]:
    token = make_token(sub=user_id(key), role=role, overrides=claims or None)
    return {"Authorization": f"Bearer {token}"}


def writes(harness: Harness) -> list[tuple[str, str, str | None]]:
    return [c for c in harness.core.calls if c[0] in ("PUT", "POST", "DELETE")]


async def actions(sessionmaker) -> list[tuple[str, str]]:
    async with sessionmaker() as session:
        rows = await session.execute(
            text("SELECT tool_name, status FROM ai.pending_actions ORDER BY created_at")
        )
        return [tuple(row) for row in rows]


async def ask_to_add(harness: Harness, headers, call_id: str = "call-add"):
    """One turn that stops at the confirmation card. Returns (conversation, events, action)."""
    conversation_id = await harness.conversation(headers)
    harness.model.responses.append(tool_call("add_to_cart", ADD, call_id))
    response = await harness.send(conversation_id, headers, "Thêm Grace Top trắng size S vào giỏ")
    events = sse_events(response.text)
    assert events[-1][0] == "action.pending", events
    return conversation_id, events, events[-1][1]


async def decide(harness: Harness, action_id: str, decision: str, headers):
    return await harness.client.post(f"{BASE}/actions/{action_id}/{decision}", headers=headers)


def history(harness: Harness) -> list:
    return harness.model.calls[-1]["messages"]


def tool_results(harness: Harness) -> list[ToolMessage]:
    return [m for m in history(harness) if isinstance(m, ToolMessage)]


# --------------------------------------------------------------------------- G2, H4, CF-04, CF-08


async def test_g2_h4_add_to_cart_waits_for_confirm(harness, make_token, sessionmaker) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    _conversation, events, action = await ask_to_add(harness, lan)

    kinds = [kind for kind, _ in events]
    assert kinds == ["message.start", "tool.start", "action.pending"]  # closes on the card
    assert action["tool"] == "add_to_cart"
    assert action["summary"] == "Thêm Grace Top, màu Trắng, size S, số lượng 1 vào giỏ"
    assert action["expires_at"]
    assert writes(harness) == []  # CF-01: nothing written yet (BR17)
    assert await actions(sessionmaker) == [("add_to_cart", "PENDING")]

    harness.model.responses.append(AIMessage("Mình đã thêm vào giỏ rồi nhé."))
    fresh = signed_in(harness, make_token, "cus_new", "CUSTOMER", marker="second-token")
    response = await decide(harness, action["action_id"], "confirm", fresh)

    assert response.status_code == 200, response.text
    events = sse_events(response.text)
    kinds = [kind for kind, _ in events]
    assert kinds[0] == "message.start" and kinds[-1] == "message.end"
    assert kinds.index("tool.end") < kinds.index("action.result") < kinds.index("token")
    assert dict(events)["action.result"] == {
        "action_id": action["action_id"],
        "status": "CONFIRMED",
        "ok": True,  # ADR 0021: the write took effect
        "summary": action["summary"],
    }
    [(method, path, token)] = writes(harness)
    assert (method, path) == ("PUT", f"/cart/items/{GRACE_S}")
    assert token == fresh["Authorization"].removeprefix("Bearer ")  # CF-08: the new request's
    assert await actions(sessionmaker) == [("add_to_cart", "CONFIRMED")]  # CF-04: one row


async def test_cf06_a_second_confirm_changes_nothing(harness, make_token) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    _conversation, _events, action = await ask_to_add(harness, lan)
    harness.model.responses.append(AIMessage("Xong."))
    await decide(harness, action["action_id"], "confirm", lan)

    again = await decide(harness, action["action_id"], "confirm", lan)
    late_reject = await decide(harness, action["action_id"], "reject", lan)

    for response in (again, late_reject):
        assert response.status_code == 409
        assert response.json()["code"] == "ACTION_ALREADY_DECIDED"
    assert len(writes(harness)) == 1


async def test_rejecting_runs_nothing_and_the_agent_answers(harness, make_token) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    _conversation, _events, action = await ask_to_add(harness, lan)
    harness.model.responses.append(AIMessage("Được, mình không thêm nữa."))

    response = await decide(harness, action["action_id"], "reject", lan)

    events = sse_events(response.text)
    assert events[0] == ("action.result", {
        "action_id": action["action_id"], "status": "REJECTED", "ok": False,
        "summary": action["summary"],
    })  # fmt: skip
    assert [k for k, _ in events if k.startswith("tool.")] == []  # the tool never ran
    assert events[-1][0] == "message.end"
    assert writes(harness) == []
    last = history(harness)[-1]
    assert isinstance(last, ToolMessage) and "từ chối" in last.content


# --------------------------------------------------------------------------- G3, CF-05, CF-07


async def test_g3_a_new_message_expires_the_open_action(harness, make_token, sessionmaker) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    conversation_id, _events, action = await ask_to_add(harness, lan)
    harness.model.responses.append(AIMessage("Shop đổi trả trong 7 ngày nhé."))

    response = await harness.send(conversation_id, lan, "ok đồng ý, mà đổi trả thế nào?")

    events = sse_events(response.text)
    assert events[0][0] == "action.result" and events[0][1]["status"] == "EXPIRED"
    assert events[0][1]["ok"] is False
    assert events[0][1]["summary"] == action["summary"]
    assert events[-1][0] == "message.end"
    assert writes(harness) == []  # typed agreement is not a confirmation (B7 7-4)
    assert await actions(sessionmaker) == [("add_to_cart", "EXPIRED")]
    assert len(harness.model.calls) == 2  # superseding itself calls no model
    skipped = tool_results(harness)
    assert [m.tool_call_id for m in skipped] == ["call-add"] and "bỏ qua" in skipped[0].content

    late = await decide(harness, action["action_id"], "confirm", lan)
    assert late.status_code == 409 and late.json()["code"] == "ACTION_EXPIRED"


async def test_cf05_confirming_after_the_deadline(harness, make_token, sessionmaker) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    conversation_id, _events, action = await ask_to_add(harness, lan)
    async with sessionmaker() as session:
        await session.execute(
            text("UPDATE ai.pending_actions SET expires_at = now() - interval '1 second'")
        )
        await session.commit()

    response = await decide(harness, action["action_id"], "confirm", lan)

    assert response.status_code == 409 and response.json()["code"] == "ACTION_EXPIRED"
    assert response.headers["content-type"].startswith("application/problem+json")
    assert writes(harness) == []
    # The graph still waits; the next message closes the card (B7 2-6).
    harness.model.responses.append(AIMessage("Chào bạn."))
    next_turn = sse_events((await harness.send(conversation_id, lan, "chào")).text)
    assert next_turn[0][1]["status"] == "EXPIRED" and next_turn[-1][0] == "message.end"


async def test_cf07_only_the_owner_decides(harness, make_token) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    _conversation, _events, action = await ask_to_add(harness, lan)

    for intruder in (harness.customer(), await harness.guest()):
        response = await decide(harness, action["action_id"], "confirm", intruder)
        assert response.status_code == 404 and response.json()["code"] == "NOT_FOUND"
    unknown = await decide(harness, "00000000-0000-4000-8000-000000000000", "confirm", lan)
    assert unknown.status_code == 404
    assert writes(harness) == []


# --------------------------------------------------------------------------- H1, H2, H3


@pytest.mark.parametrize(
    ("who", "tool", "args"),
    [
        (None, "add_to_cart", ADD),  # H1: a guest has no cart tool
        (  # H2: a customer cannot change an order status
            "cus_lan",
            "update_order_status",
            {"order_code": "2611030002", "action": "confirm"},
        ),
    ],
)
async def test_h1_h2_tools_outside_the_role_never_run(harness, make_token, who, tool, args) -> None:
    headers = signed_in(harness, make_token, who, "CUSTOMER") if who else await harness.guest()
    conversation_id = await harness.conversation(headers)
    harness.model.responses.extend(
        [tool_call(tool, args, "call-x"), AIMessage("Mình không làm được việc này.")]
    )

    events = sse_events((await harness.send(conversation_id, headers, "làm giúp mình")).text)

    kinds = [kind for kind, _ in events]
    assert "action.pending" not in kinds and kinds[-1] == "message.end"
    assert dict(events)["tool.end"]["ok"] is False
    assert writes(harness) == []
    assert "FORBIDDEN" in tool_results(harness)[0].content


async def test_h3_staff_status_change_is_confirmed_first(harness, make_token) -> None:
    staff = signed_in(harness, make_token, "staff_hoa", "STAFF")
    conversation_id = await harness.conversation(staff)
    args = {"order_code": "2611030002", "action": "confirm"}
    harness.model.responses.append(tool_call("update_order_status", args, "call-s"))

    events = sse_events((await harness.send(conversation_id, staff, "xác nhận đơn 002")).text)
    action = events[-1][1]
    assert events[-1][0] == "action.pending"
    assert action["summary"] == "Chuyển đơn 2611030002 sang Đã xác nhận"
    assert writes(harness) == []

    harness.model.responses.append(AIMessage("Đơn đã được xác nhận."))
    await decide(harness, action["action_id"], "confirm", staff)
    [(method, path, _token)] = writes(harness)
    assert method == "POST" and path.endswith("/confirm")


# --------------------------------------------------------------------------- CF-02, CF-03


@pytest.mark.parametrize(
    ("args", "error"),
    [
        ({"order_code": "2611030003", "action": "ship"}, "VALIDATION_ERROR"),  # no tracking no
        ({"order_code": "2611030010", "action": "confirm"}, "PHONE_CHECK_REQUIRED"),  # BR13
    ],
)
async def test_cf02_a_call_that_cannot_run_gets_no_card(
    harness, make_token, sessionmaker, args, error
) -> None:
    staff = signed_in(harness, make_token, "staff_hoa", "STAFF")
    conversation_id = await harness.conversation(staff)
    harness.model.responses.extend(
        [tool_call("update_order_status", args, "call-s"), AIMessage("Bạn cho mình thêm nhé.")]
    )

    events = sse_events((await harness.send(conversation_id, staff, "xử lý đơn")).text)

    assert "action.pending" not in [kind for kind, _ in events]
    assert error in tool_results(harness)[0].content
    assert writes(harness) == [] and await actions(sessionmaker) == []


@pytest.mark.parametrize("decision", ["confirm", "reject"])
async def test_cf03_extra_calls_get_a_result_on_every_branch(harness, make_token, decision) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    conversation_id = await harness.conversation(lan)
    harness.model.responses.append(
        AIMessage(
            content="",
            tool_calls=[
                {"name": "add_to_cart", "args": ADD, "id": "call-1"},
                {"name": "get_product", "args": {"slug": "grace-top"}, "id": "call-2"},
            ],
        )
    )
    events = sse_events((await harness.send(conversation_id, lan, "thêm vào giỏ")).text)
    harness.model.responses.append(AIMessage("Xong."))

    response = await decide(harness, events[-1][1]["action_id"], decision, lan)

    assert sse_events(response.text)[-1][0] == "message.end"
    results = tool_results(harness)
    assert [m.tool_call_id for m in results] == ["call-1", "call-2"]
    assert len(writes(harness)) == (1 if decision == "confirm" else 0)


async def test_a_failed_confirmed_write_is_reported(harness, make_token) -> None:
    lan = signed_in(harness, make_token, "cus_new", "CUSTOMER")
    _conversation, _events, action = await ask_to_add(harness, lan)
    harness.core.store.variants[GRACE_S][1]["stock"] = 0  # sold out while the card was open
    harness.model.responses.append(AIMessage("Món này vừa hết hàng."))

    events = sse_events((await decide(harness, action["action_id"], "confirm", lan)).text)

    result = dict(events)["action.result"]
    assert (result["status"], result["ok"]) == ("CONFIRMED", False)  # ADR 0021
    assert result["summary"].startswith("Không thực hiện được: ")
    assert dict(events)["tool.end"]["ok"] is False
    assert "OUT_OF_STOCK" in tool_results(harness)[0].content

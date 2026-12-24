"""SC-03, SC-04 (plan `support-code`, ADR 0046): the support code and the Staff lookup over HTTP
with the real database."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ai_service.api.chat import get_chat_actor
from ai_service.api.support import get_support_service
from ai_service.core.errors import AppError
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.chat import ChatActor
from ai_service.domain.roles import Role
from ai_service.main import create_app
from ai_service.models.conversation import ChatMessage, Conversation, PendingAction
from ai_service.services.support import SupportService

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 24, 3, 0, tzinfo=UTC)
LAN, MAI, STAFF = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
LOOKUP = "/ai/v1/support/conversations"


def issue_url(conversation_id: uuid.UUID) -> str:
    return f"/ai/v1/chat/conversations/{conversation_id}/support-code"


class Desk:
    def __init__(self, sessionmaker, make_token) -> None:
        self.sessionmaker = sessionmaker
        self.make_token = make_token
        self.actor = ChatActor(role=Role.CUSTOMER, user_id=LAN)
        self.service = SupportService(self.uow)
        self.client: httpx.AsyncClient

    def uow(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self.sessionmaker)

    def headers(self, role: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.make_token(sub=str(uuid.uuid4()), role=role)}"}

    async def add(self, *rows) -> None:
        async with self.sessionmaker() as session:
            for row in rows:  # one by one: foreign keys need this order
                session.add(row)
                await session.flush()
            await session.commit()

    async def conversation(self, user=LAN, role="CUSTOMER", guest=None, code=None) -> uuid.UUID:
        id = uuid.uuid4()
        await self.add(
            Conversation(
                id=id,
                user_id=user,
                guest_session_id=guest,
                actor_role=role,
                support_code=code,
                created_at=NOW,
            )
        )
        return id

    async def stored_code(self, id: uuid.UUID) -> str | None:
        async with self.sessionmaker() as session:
            return await session.scalar(
                select(Conversation.support_code).where(Conversation.id == id)
            )

    async def issue(self, id: uuid.UUID, actor: ChatActor | None = None) -> httpx.Response:
        self.actor = actor or self.actor
        return await self.client.post(issue_url(id))

    async def lookup(self, code: str, role: str | None = "STAFF") -> httpx.Response:
        headers = self.headers(role) if role else {}
        return await self.client.get(f"{LOOKUP}/{code}", headers=headers)


@pytest.fixture
async def desk(settings, sessionmaker, make_token) -> AsyncIterator[Desk]:
    desk = Desk(sessionmaker, make_token)
    app = create_app(settings)
    app.dependency_overrides[get_support_service] = lambda: desk.service
    # The chat actor needs the whole chat stack (LLM, core); the code route only needs who it is.
    app.dependency_overrides[get_chat_actor] = lambda: desk.actor
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        desk.client = client
        yield desk


# --------------------------------------------------------------------------- SC-03 the code


async def test_sc03_the_owner_gets_one_code_every_time(desk: Desk) -> None:
    id = await desk.conversation()

    first = await desk.issue(id)
    second = await desk.issue(id)

    assert first.status_code == 200, first.text
    code = first.json()["code"]
    assert len(code) == 9 and code[4] == "-"
    assert second.json() == {"code": code}
    assert await desk.stored_code(id) == code.replace("-", "")  # stored without the dash


async def test_sc03_a_guest_gets_a_code_for_its_own_session_only(desk: Desk) -> None:
    id = await desk.conversation(user=None, role="GUEST", guest="session-a")
    owner = ChatActor(role=Role.GUEST, guest_session_id="session-a")
    other = ChatActor(role=Role.GUEST, guest_session_id="session-b")

    assert (await desk.issue(id, other)).json()["code"] == "NOT_FOUND"
    assert (await desk.issue(id, owner)).status_code == 200


@pytest.mark.parametrize(
    "actor",
    [
        ChatActor(role=Role.CUSTOMER, user_id=MAI),  # another customer
        ChatActor(role=Role.GUEST, guest_session_id="session-a"),  # a guest on an account's chat
    ],
)
async def test_sc03_someone_else_gets_not_found(desk: Desk, actor: ChatActor) -> None:
    id = await desk.conversation()

    response = await desk.issue(id, actor)

    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert await desk.stored_code(id) is None


async def test_sc03_an_unknown_conversation_is_not_found(desk: Desk) -> None:
    assert (await desk.issue(uuid.uuid4())).json()["code"] == "NOT_FOUND"


async def test_sc03_a_back_office_conversation_has_no_code(desk: Desk) -> None:
    id = await desk.conversation(user=STAFF, role="STAFF")

    response = await desk.issue(id, ChatActor(role=Role.STAFF, user_id=STAFF))

    assert (response.status_code, response.json()["code"]) == (403, "FORBIDDEN")


async def test_sc03_a_code_in_use_is_drawn_again(desk: Desk) -> None:
    await desk.conversation(user=MAI, code="ABCD2345")
    id = await desk.conversation()
    draws = iter(["ABCD2345", "WXYZ6789"])
    service = SupportService(desk.uow, make_code=lambda: next(draws))

    out = await service.issue_code(id, ChatActor(role=Role.CUSTOMER, user_id=LAN))

    assert out.code == "WXYZ-6789"


async def test_sc03_no_free_code_after_three_draws_is_an_error(desk: Desk) -> None:
    await desk.conversation(user=MAI, code="ABCD2345")
    id = await desk.conversation()
    service = SupportService(desk.uow, make_code=lambda: "ABCD2345")

    with pytest.raises(AppError) as caught:
        await service.issue_code(id, ChatActor(role=Role.CUSTOMER, user_id=LAN))

    assert caught.value.code == "INTERNAL_ERROR"
    assert await desk.stored_code(id) is None


@pytest.mark.parametrize("code", ["ABCDIIII", "abcd2345", "ABCD234"])
async def test_sc03_the_database_refuses_a_malformed_code(desk: Desk, code: str) -> None:
    """The CHECK constraint: a code the domain would never make cannot be stored either."""
    with pytest.raises(IntegrityError):
        await desk.conversation(code=code)


# --------------------------------------------------------------------------- SC-04 the lookup


async def seeded(desk: Desk) -> uuid.UUID:
    id = await desk.conversation(code="ABCD2345")
    product = {"slug": "lily-dress", "name": "Lily Dress", "price": 450_000, "in_stock": True}
    await desk.add(
        ChatMessage(
            conversation_id=id,
            role="USER",
            content="đơn 2611030002 giao sai màu",
            guardrail_flag=None,
            created_at=NOW,
        ),
        ChatMessage(
            conversation_id=id,
            role="ASSISTANT",
            content="Mirra xem giúp bạn nhé.",
            trace_id="trace-1",
            cards=[{"type": "products", "items": [product]}],
            created_at=NOW + timedelta(seconds=5),
        ),
        PendingAction(
            id=uuid.uuid4(),
            conversation_id=id,
            tool_name="add_to_cart",
            args={"slug": "lily-dress", "color": "Kem", "size": "M", "quantity": 1},
            status="REJECTED",
            expires_at=NOW + timedelta(minutes=10),
        ),
    )
    return id


@pytest.mark.parametrize("role", ["STAFF", "ADMIN"])
async def test_sc04_staff_read_the_conversation_and_its_facts(desk: Desk, role: str) -> None:
    await seeded(desk)

    response = await desk.lookup("ABCD-2345", role)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == "ABCD-2345"
    assert body["conversation"] == {
        "actor_role": "CUSTOMER",
        "user_id": str(LAN),
        "created_at": "2026-12-24T03:00:00Z",
        "last_message_at": "2026-12-24T03:00:05Z",
        "message_count": 2,
    }
    assert body["facts"] == {
        "products": [{"slug": "lily-dress", "name": "Lily Dress"}],
        "outfits": [],
        "cart_actions": [
            {
                "slug": "lily-dress",
                "name": "Lily Dress",
                "color": "Kem",
                "size": "M",
                "quantity": 1,
                "status": "REJECTED",
            }
        ],
        "order_codes": ["2611030002"],
    }
    assert [m["role"] for m in body["messages"]] == ["USER", "ASSISTANT"]


async def test_sc04_staff_never_see_traces_flags_or_costs(desk: Desk) -> None:
    await seeded(desk)

    body = (await desk.lookup("ABCD2345")).json()

    assert set(body) == {"code", "conversation", "facts", "messages"}
    for message in body["messages"]:
        assert set(message) == {"id", "role", "content", "cards", "created_at"}


@pytest.mark.parametrize("typed", ["abcd-2345", "abcd 2345", "ABCD2345"])
async def test_sc04_what_staff_type_is_normalised(desk: Desk, typed: str) -> None:
    await seeded(desk)
    assert (await desk.lookup(typed)).status_code == 200


async def test_sc04_a_guest_conversation_has_no_account(desk: Desk) -> None:
    await desk.conversation(user=None, role="GUEST", guest="session-a", code="WXYZ6789")

    body = (await desk.lookup("WXYZ-6789")).json()

    assert (body["conversation"]["actor_role"], body["conversation"]["user_id"]) == ("GUEST", None)
    assert body["messages"] == [] and body["conversation"]["last_message_at"] is None


@pytest.mark.parametrize(
    ("role", "status", "code"),
    [("CUSTOMER", 403, "FORBIDDEN"), (None, 401, "UNAUTHENTICATED")],
)
async def test_sc04_only_staff_and_admins_may_look_up(
    desk: Desk, role: str | None, status: int, code: str
) -> None:
    await seeded(desk)

    response = await desk.lookup("ABCD-2345", role)

    assert (response.status_code, response.json()["code"]) == (status, code)


@pytest.mark.parametrize(
    ("typed", "status", "code"),
    [
        ("ABCD-2346", 404, "NOT_FOUND"),  # well formed, unknown
        ("ABCD-234I", 422, "VALIDATION_ERROR"),  # I is not in the alphabet
        ("ABC", 422, "VALIDATION_ERROR"),
    ],
)
async def test_sc04_an_unknown_or_malformed_code(
    desk: Desk, typed: str, status: int, code: str
) -> None:
    await seeded(desk)

    response = await desk.lookup(typed)

    assert (response.status_code, response.json()["code"]) == (status, code)

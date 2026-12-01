"""AOC-01, AOC-02, AOC-08: the faqs table, staff editing FAQs (UC21), the events that follow and
the public list (ADR 0017)."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from types import SimpleNamespace

import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from tests.conftest import build_settings

from core_api.main import create_app

pytestmark = pytest.mark.integration

ADMIN = "/api/v1/admin/faqs"
PUBLIC = "/api/v1/faqs"
STREAM = "mirra:events:catalog"
QUESTION = {"question": "Đổi trả thế nào?", "answer": "Trong 7 ngày.", "kind": "FAQ"}


class Desk:
    def __init__(self, app, client, redis, sessionmaker, signer) -> None:
        self.app, self.client, self.redis = app, client, redis
        self.sessionmaker, self.signer = sessionmaker, signer

    def bearer(self, role: str = "STAFF") -> dict[str, str]:
        person = SimpleNamespace(id=uuid.uuid4(), role=role, email_verified_at=None)
        return {"Authorization": f"Bearer {self.signer.sign_access(person)}"}

    async def create(self, **changes) -> dict:
        response = await self.client.post(ADMIN, json=QUESTION | changes, headers=self.bearer())
        assert response.status_code == 201, response.text
        return response.json()

    async def events(self) -> list[tuple[str, dict]]:
        entries = await self.redis.xrange(STREAM)
        return [(f["type"], json.loads(f["data"])) for _, f in entries]

    async def sql(self, statement: str) -> list[tuple]:
        async with self.sessionmaker() as session:
            result = await session.execute(text(statement))
            rows = result.fetchall() if result.returns_rows else []
            await session.commit()
        return [tuple(row) for row in rows]


@pytest.fixture
async def desk(signer, sessionmaker, redis) -> AsyncIterator[Desk]:
    async def clear() -> None:
        async with sessionmaker() as session:
            await session.execute(text("DELETE FROM core.faqs"))
            await session.commit()
        await redis.delete(STREAM)

    await clear()
    app = create_app(build_settings(), signer=signer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield Desk(app, client, redis, sessionmaker, signer)
    await clear()


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


# --------------------------------------------------------------------------- AOC-01 table


@pytest.mark.parametrize(
    "values",
    ["'q', 'a', 'NEWS'", "NULL, 'a', 'FAQ'", "'q', NULL, 'FAQ'", f"'{'q' * 301}', 'a', 'FAQ'"],
)
async def test_aoc01_bad_rows_are_refused(desk: Desk, values: str) -> None:
    with pytest.raises(DBAPIError):
        await desk.sql(f"INSERT INTO core.faqs (question, answer, kind) VALUES ({values})")


async def test_aoc01_a_new_entry_is_active(desk: Desk) -> None:
    await desk.sql("INSERT INTO core.faqs (question, answer, kind) VALUES ('q', 'a', 'POLICY')")

    assert await desk.sql("SELECT active, updated_at IS NOT NULL FROM core.faqs") == [(True, True)]


# --------------------------------------------------------------------------- AOC-02 editing


@pytest.mark.parametrize("role", ["STAFF", "ADMIN"])
async def test_aoc02_staff_and_admins_manage_faqs(desk: Desk, role: str) -> None:
    headers = desk.bearer(role)

    made = await desk.client.post(ADMIN, json=QUESTION, headers=headers)
    entry = made.json()
    changed = await desk.client.patch(
        f"{ADMIN}/{entry['id']}", json={"answer": "Trong 7 ngày, còn tem."}, headers=headers
    )
    listed = await desk.client.get(ADMIN, headers=headers)
    removed = await desk.client.delete(f"{ADMIN}/{entry['id']}", headers=headers)

    assert made.status_code == 201 and entry["active"] is True
    assert set(entry) == {"id", "question", "answer", "kind", "active", "updated_at"}
    assert entry["updated_at"].endswith("Z")
    assert (changed.status_code, changed.json()["question"]) == (200, QUESTION["question"])
    assert changed.json()["answer"] == "Trong 7 ngày, còn tem."
    assert changed.json()["updated_at"] >= entry["updated_at"]
    assert [item["id"] for item in listed.json()["items"]] == [entry["id"]]
    assert removed.status_code == 204
    assert (await desk.client.get(ADMIN, headers=headers)).json() == {"items": []}
    assert [(kind, data["change"]) for kind, data in await desk.events()] == [
        ("faq.changed", "CREATED"),
        ("faq.changed", "UPDATED"),
        ("faq.changed", "DELETED"),
    ]
    [(_, first), *_] = await desk.events()
    assert first["faq_id"] == entry["id"] and first["version"] == 1 and first["event_id"]


async def test_aoc02_customers_and_guests_are_refused(desk: Desk) -> None:
    for headers, expected in (({}, 401), (desk.bearer("CUSTOMER"), 403)):
        for method, path in (
            ("GET", ADMIN),
            ("POST", ADMIN),
            ("PATCH", f"{ADMIN}/{uuid.uuid4()}"),
            ("DELETE", f"{ADMIN}/{uuid.uuid4()}"),
        ):
            response = await desk.client.request(method, path, json=QUESTION, headers=headers)
            assert response.status_code == expected, (method, path, response.text)
    assert await desk.events() == []


@pytest.mark.parametrize(
    "changes",
    [
        {"question": ""},
        {"question": "   "},
        {"question": "q" * 301},
        {"answer": ""},
        {"answer": "a" * 5001},
        {"answer": "a\x00b"},
        {"kind": "NEWS"},
        {"active": "perhaps"},
    ],
    ids=lambda c: f"{next(iter(c))}-{len(str(next(iter(c.values()))))}",
)
async def test_aoc02_bad_input_is_refused(desk: Desk, changes: dict) -> None:
    made = await desk.client.post(ADMIN, json=QUESTION | changes, headers=desk.bearer())

    assert code(made) == (422, "VALIDATION_ERROR")
    assert await desk.events() == []


async def test_aoc02_a_patch_changes_only_what_it_sends(desk: Desk) -> None:
    entry = await desk.create(kind="POLICY")

    hidden = await desk.client.patch(
        f"{ADMIN}/{entry['id']}", json={"active": False}, headers=desk.bearer()
    )
    emptied = await desk.client.patch(
        f"{ADMIN}/{entry['id']}", json={"question": None}, headers=desk.bearer()
    )

    body = hidden.json()
    assert (body["active"], body["kind"], body["answer"]) == (False, "POLICY", entry["answer"])
    assert code(emptied) == (422, "VALIDATION_ERROR")


async def test_aoc02_the_list_can_be_one_kind(desk: Desk) -> None:
    await desk.create()
    await desk.create(kind="POLICY", question="Chính sách bảo mật")

    response = await desk.client.get(ADMIN, params={"kind": "POLICY"}, headers=desk.bearer())

    assert [item["question"] for item in response.json()["items"]] == ["Chính sách bảo mật"]


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_aoc02_an_unknown_entry_is_not_found(desk: Desk, method: str) -> None:
    response = await desk.client.request(
        method, f"{ADMIN}/{uuid.uuid4()}", json={"active": False}, headers=desk.bearer()
    )

    assert code(response) == (404, "NOT_FOUND")
    assert await desk.events() == []


async def test_aoc02_a_lost_event_does_not_fail_the_edit(desk: Desk, monkeypatch) -> None:
    async def away(*_args, **_kwargs):
        raise RedisConnectionError("redis is away")

    monkeypatch.setattr(desk.app.state.faq_service._events, "publish", away)

    await desk.create()

    assert len(await desk.sql("SELECT id FROM core.faqs")) == 1


# --------------------------------------------------------------------------- AOC-08 public


async def test_aoc08_visitors_read_the_active_entries(desk: Desk) -> None:
    shown = await desk.create()
    hidden = await desk.create(question="Ẩn", active=False)
    policy = await desk.create(kind="POLICY", question="Chính sách giao hàng")

    everything = (await desk.client.get(PUBLIC)).json()
    policies = (await desk.client.get(PUBLIC, params={"kind": "POLICY"})).json()

    ids = [item["id"] for item in everything["items"]]
    assert sorted(ids) == sorted([shown["id"], policy["id"]]) and hidden["id"] not in ids
    assert set(everything["items"][0]) == {"id", "kind", "question", "answer", "updated_at"}
    assert [item["id"] for item in policies["items"]] == [policy["id"]]
    wrong = await desk.client.get(PUBLIC, params={"kind": "NEWS"})
    assert code(wrong) == (422, "VALIDATION_ERROR")

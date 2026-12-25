"""Session handover between containers (handover.py). Two apps sharing one MemoryStore stand for
two Modal containers. On 2026-12-25 Modal stopped the container that had just opened a session and
sent the browser's WebSocket to a new one, which did not know the session and refused it (4409).
"""

from __future__ import annotations

import asyncio
import io
import logging
import pickle
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from tryon_gpu.app import create_app
from tryon_gpu.backends.fake import FakeStream, FakeTryOn
from tryon_gpu.handover import Handover, MemoryStore, SessionStore, check
from tryon_gpu.sessions import Busy, SessionManager
from tryon_gpu.settings import Settings

KEY = "test-service-key"
AUTH = {"X-Service-Key": KEY}
RED = (220, 20, 20)


class Clock:
    def __init__(self, t: float) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def jpeg(colour: tuple[int, int, int] = (40, 120, 200), size: tuple[int, int] = (64, 48)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, format="JPEG")
    return out.getvalue()


GARMENT = jpeg(RED, (32, 32))


class RecordingTryOn(FakeTryOn):
    """Keeps the category, and so the prompt, of every stream it opened."""

    def __init__(self) -> None:
        super().__init__()
        self.categories: list[str] = []

    def open(self, garment: Image.Image, category: str) -> FakeStream:
        self.categories.append(category)
        return super().open(garment, category)


class Container:
    """One tryon_gpu container: its own app, clocks and fake model; the store may be shared."""

    def __init__(self, store: SessionStore | None) -> None:
        self.clock = Clock(1000.0)
        self.wall = Clock(1_800_000_000.0)
        self.backend = RecordingTryOn()
        settings = Settings(service_key=SecretStr(KEY))
        self.app = create_app(settings, self.backend, clock=self.clock, wall=self.wall, store=store)
        self.client = TestClient(self.app)

    def opened(self, max_seconds: int = 10, **fields: str) -> dict[str, Any]:
        files = {"garment": ("g.jpg", GARMENT, "image/jpeg")}
        data = {"category": "tops", "max_seconds": str(max_seconds), **fields}
        response = self.client.post("/v1/sessions", files=files, data=data, headers=AUTH)
        assert response.status_code == 201, response.text
        return response.json()

    def session(self, sid: str) -> dict[str, Any]:
        return self.client.get(f"/v1/sessions/{sid}", headers=AUTH).json()

    def end(self, sid: str) -> int:
        return self.client.post(f"/v1/sessions/{sid}/end", headers=AUTH).status_code


def ws_path(body: dict[str, Any]) -> str:
    return "/v1/stream?token=" + body["token"]


def expect_close(ws: Any, code: int) -> None:
    with pytest.raises(WebSocketDisconnect) as info:
        ws.receive_bytes()
    assert info.value.code == code


def expect_refused(container: Container, body: dict[str, Any]) -> None:
    """The WebSocket is refused (4409) and the container has not taken the session up. Checked
    first, so a container that wrongly serves it fails the test instead of waiting for frames."""
    with container.client.websocket_connect(ws_path(body)) as ws:
        response = container.client.get(f"/v1/sessions/{body['id']}", headers=AUTH)
        assert response.status_code == 404
        expect_close(ws, 4409)


def taken(store: SessionStore, sid: str) -> Handover | None:
    return asyncio.run(store.take(sid))


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def a(store: MemoryStore) -> Iterator[Container]:
    container = Container(store)
    with container.client:
        yield container


@pytest.fixture
def b(store: MemoryStore) -> Iterator[Container]:
    container = Container(store)
    with container.client:
        yield container


def test_websocket_on_another_container_is_served_there(
    a: Container, b: Container, store: MemoryStore
) -> None:
    body = a.opened(max_seconds=20)
    with b.client.websocket_connect(ws_path(body)) as ws:
        for _ in range(5):
            ws.send_bytes(jpeg())
        outputs = [ws.receive_bytes() for _ in range(5)]
        first = Image.open(io.BytesIO(outputs[0])).convert("RGB")
        assert first.getpixel((32, 1))[0] > 150  # dressed in the garment A received
        b.clock.t += 2.5
        ws.send_text('{"type": "end"}')
        assert ws.receive_json() == {
            "type": "ended",
            "reason": "ended_by_client",
            "used_seconds": 3,
        }
        expect_close(ws, 1000)
    assert b.session(body["id"]) == {
        "id": body["id"],
        "category": "tops",
        "max_seconds": 20,
        "used_seconds": 3,
        "connected": True,
        "ended": True,
        "end_reason": "ended_by_client",
    }
    assert b.backend.streams[0].closed
    assert a.backend.streams == []
    assert taken(store, body["id"]) is None


def test_an_adopted_set_keeps_the_names_of_its_garments(a: Container, b: Container) -> None:
    body = a.opened(category="set", top="halter-neck top", bottom="long trousers")
    with b.client.websocket_connect(ws_path(body)) as ws:
        ws.send_bytes(jpeg())
        ws.send_text('{"type": "end"}')
        assert ws.receive_json()["reason"] == "ended_by_client"
    assert b.backend.categories == ["set: halter-neck top + long trousers"]


def test_adopted_session_cut_at_max_seconds_and_ended_by_service(
    a: Container, b: Container
) -> None:
    body = a.opened(max_seconds=10)
    with b.client.websocket_connect(ws_path(body)) as ws:
        for _ in range(5):
            ws.send_bytes(jpeg())
        for _ in range(5):
            ws.receive_bytes()
        b.clock.t += 10
        assert ws.receive_json() == {"type": "ended", "reason": "time_up", "used_seconds": 10}
        expect_close(ws, 1000)
    ended = b.client.post(f"/v1/sessions/{body['id']}/end", headers=AUTH)  # as ai-service does
    assert ended.status_code == 200
    assert (ended.json()["end_reason"], ended.json()["used_seconds"]) == ("time_up", 10)


def test_opener_saves_plain_builtins_before_answering(a: Container, store: MemoryStore) -> None:
    body = a.opened(max_seconds=20)
    record = taken(store, body["id"])
    assert record == {
        "category": "tops",
        "max_seconds": 20,
        "garment": GARMENT,
        "expires_at": body["expires_at"],
    }
    assert type(record) is dict
    assert b"tryon_gpu" not in pickle.dumps(record)  # a Modal Dict loads it without tryon_gpu


def test_websocket_on_the_opener_drops_the_store_copy(a: Container, b: Container) -> None:
    body = a.opened()
    with a.client.websocket_connect(ws_path(body)) as ws:
        ws.send_bytes(jpeg())
        expect_refused(b, body)


def test_only_one_container_adopts_a_session(
    a: Container, b: Container, store: MemoryStore
) -> None:
    body = a.opened()
    c = Container(store)
    with c.client, b.client.websocket_connect(ws_path(body)) as ws:
        ws.send_bytes(jpeg())
        expect_refused(c, body)


def test_end_on_another_container_drops_the_store_copy(a: Container, b: Container) -> None:
    body = a.opened()
    assert b.end(body["id"]) == 404  # ai-service: nothing to stop
    expect_refused(b, body)


def test_end_on_the_opener_drops_the_store_copy(a: Container, b: Container) -> None:
    body = a.opened()
    assert a.end(body["id"]) == 200
    expect_refused(b, body)


def test_record_past_its_expiry_is_not_adopted(
    a: Container, b: Container, store: MemoryStore
) -> None:
    body = a.opened()
    record = taken(store, body["id"])
    assert record is not None
    record["expires_at"] = int(b.wall())  # stale, while the token itself is still valid
    asyncio.run(store.save(body["id"], record))
    expect_refused(b, body)


def test_busy_container_refuses_the_adopted_websocket(a: Container, b: Container) -> None:
    own = b.opened()
    body = a.opened()
    expect_refused(b, body)
    with b.client.websocket_connect(ws_path(own)) as ws:  # B's own session is untouched
        for _ in range(5):
            ws.send_bytes(jpeg())
        assert len([ws.receive_bytes() for _ in range(5)]) == 5


def test_without_a_store_only_the_opener_serves_the_session() -> None:
    a, b = Container(None), Container(None)
    with a.client, b.client:
        body = a.opened()
        expect_refused(b, body)  # what the shop saw on 2026-12-25


class BrokenStore:
    async def save(self, session_id: str, record: Handover) -> None:
        raise ConnectionError("store down")

    async def take(self, session_id: str) -> Handover | None:
        raise ConnectionError("store down")


class SlowStore:
    """Slower than STORE_SECONDS as the test sets it; without that limit the test fails, slowly."""

    async def save(self, session_id: str, record: Handover) -> None:
        await asyncio.sleep(2)

    async def take(self, session_id: str) -> Handover | None:
        await asyncio.sleep(2)
        return None


@pytest.mark.parametrize("failing", [BrokenStore, SlowStore])
def test_failing_store_leaves_the_session_on_its_container(
    failing: type[SessionStore], caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tryon_gpu.app.STORE_SECONDS", 0.05)
    caplog.set_level(logging.WARNING, logger="tryon_gpu")
    a = Container(failing())
    with a.client:
        body = a.opened()
        with a.client.websocket_connect(ws_path(body)) as ws:
            for _ in range(5):
                ws.send_bytes(jpeg())
            assert len([ws.receive_bytes() for _ in range(5)]) == 5
            ws.send_text('{"type": "end"}')
            assert ws.receive_json()["reason"] == "ended_by_client"
            expect_close(ws, 1000)
        assert a.end(body["id"]) == 200
    warnings = [r for r in caplog.records if r.name == "tryon_gpu"]
    assert [r.getMessage() for r in warnings] == [
        f"session {body['id']}: store save failed",
        f"session {body['id']}: store take failed",  # the WebSocket
        f"session {body['id']}: store take failed",  # the end
    ]
    assert all(r.exc_info is not None for r in warnings)


def test_memory_store_take_returns_the_record_once() -> None:
    store = MemoryStore()
    record = Handover(category="tops", max_seconds=10, garment=b"g", expires_at=1)

    async def scenario() -> list[Handover | None]:
        await store.save("s1", record)
        return [await store.take("s1"), await store.take("s1"), await store.take("s2")]

    assert asyncio.run(scenario()) == [record, None, None]


RECORD = {"category": "tops", "max_seconds": 10, "garment": b"g", "expires_at": 1}


def test_check_accepts_a_record() -> None:
    assert check(dict(RECORD)) == RECORD


@pytest.mark.parametrize(
    "value",
    [
        None,
        "tops",
        {"category": "tops"},
        {**RECORD, "garment": "g"},
        {**RECORD, "max_seconds": True},
    ],
)
def test_check_refuses_what_is_not_a_record(value: object) -> None:
    with pytest.raises(TypeError):
        check(value)


def test_manager_opens_under_the_given_id() -> None:
    manager = SessionManager(Clock(100.0), connect_timeout=30.0)
    session = manager.open("tops", 10, b"g", session_id="from-another-container")
    assert session.id == "from-another-container"
    assert manager.connect("from-another-container") is session
    with pytest.raises(Busy):
        manager.open("tops", 10, b"g", session_id="another")

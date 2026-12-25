import io
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from tryon_gpu import tokens
from tryon_gpu.app import create_app
from tryon_gpu.backends.base import StreamingTryOn, TryOnStream
from tryon_gpu.backends.fake import FakeTryOn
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


class Env:
    def __init__(self, backend: StreamingTryOn | None = None, real_clock: bool = False,
                 **overrides: object) -> None:
        self.clock = Clock(1000.0)
        self.wall = Clock(1_800_000_000.0)
        self.backend = backend or FakeTryOn()
        self.settings = Settings(service_key=SecretStr(KEY), **overrides)
        clock = time.monotonic if real_clock else self.clock
        self.app = create_app(self.settings, self.backend, clock=clock, wall=self.wall)
        self.client = TestClient(self.app)

    def open(self, category: str = "tops", max_seconds: int = 10, **kwargs: object):
        files = {"garment": ("g.jpg", jpeg(RED, (32, 32)), "image/jpeg")}
        data = {"category": category, "max_seconds": str(max_seconds), **kwargs.get("names", {})}
        return self.client.post("/v1/sessions", files=files, data=data,
                                headers=kwargs.get("headers", AUTH))

    def opened(self, **kwargs: object) -> dict:
        response = self.open(**kwargs)
        assert response.status_code == 201, response.text
        return response.json()

    def ws_path(self, body: dict) -> str:
        return "/v1/stream?token=" + body["token"]

    def session(self, sid: str) -> dict:
        return self.client.get(f"/v1/sessions/{sid}", headers=AUTH).json()

    def wait_ended(self, sid: str) -> dict:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            body = self.session(sid)
            if body["ended"]:
                return body
            time.sleep(0.02)
        raise AssertionError("session did not end")


@pytest.fixture
def env() -> Iterator[Env]:
    environment = Env()
    with environment.client:
        yield environment


def expect_close(ws, code: int) -> None:
    with pytest.raises(WebSocketDisconnect) as info:
        ws.receive_bytes()
    assert info.value.code == code


def test_refuses_to_start_without_key() -> None:
    with pytest.raises(RuntimeError, match="empty"):
        create_app(Settings(service_key=SecretStr("")), FakeTryOn())


def test_health_needs_no_key(env: Env) -> None:
    response = env.client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "backend": "fake", "loaded": False}


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": "wrong"}])
def test_service_key_required(env: Env, headers: dict) -> None:
    assert env.client.post("/v1/warm", headers=headers).status_code == 401
    assert env.open(headers=headers).status_code == 401
    assert env.client.get("/v1/sessions/x", headers=headers).status_code == 401
    assert env.client.post("/v1/sessions/x/end", headers=headers).status_code == 401


def test_warm_loads_in_background(env: Env) -> None:
    response = env.client.post("/v1/warm", headers=AUTH)
    assert response.status_code == 202
    deadline = time.monotonic() + 5
    while not env.backend.loaded and time.monotonic() < deadline:
        time.sleep(0.01)
    assert env.client.get("/health").json()["loaded"] is True


def test_open_session(env: Env) -> None:
    body = env.opened()
    assert set(body) == {"id", "token", "expires_at", "ws_url"}
    assert body["expires_at"] == 1_800_000_000 + 10 + 120
    assert body["ws_url"] == f"ws://testserver/v1/stream?token={body['token']}"
    secret = tokens.derive_secret(KEY)
    assert tokens.verify(secret, body["token"], env.wall()) == body["id"]
    assert env.backend.loaded  # opening waits for the model
    assert env.session(body["id"]) == {
        "id": body["id"], "category": "tops", "max_seconds": 10, "used_seconds": 0,
        "connected": False, "ended": False, "end_reason": None,
    }


NAMES = {"top": "off-the-shoulder top", "bottom": "shorts"}


def test_a_set_gets_the_prompt_that_names_its_garments(env: Env) -> None:
    body = env.opened(category="set", names=NAMES)
    assert env.session(body["id"])["category"] == "set: off-the-shoulder top + shorts"


@pytest.mark.parametrize(
    ("category", "names"),
    [
        ("set", {}),  # an ai-service from before the names
        ("set", {"top": "off-the-shoulder top"}),  # the shop's text told only one of the two
        ("set", {"top": "cape", "bottom": "shorts"}),  # a newer ai-service than this server
        ("tops", NAMES),
    ],
)
def test_without_a_prompt_for_the_names_the_general_one_serves(
    env: Env, category: str, names: dict
) -> None:
    body = env.opened(category=category, names=names)
    assert env.session(body["id"])["category"] == category


def test_ws_url_behind_https_proxy(env: Env) -> None:
    files = {"garment": ("g.jpg", jpeg(), "image/jpeg")}
    response = env.client.post(
        "/v1/sessions", files=files, data={"category": "tops", "max_seconds": "5"},
        headers={**AUTH, "X-Forwarded-Proto": "https", "X-Forwarded-Host": "gpu.modal.run"})
    assert response.json()["ws_url"].startswith("wss://gpu.modal.run/v1/stream?token=")


@pytest.mark.parametrize(("category", "max_seconds", "code"), [
    ("hats", 10, "INVALID_CATEGORY"),
    ("tops", 0, "INVALID_MAX_SECONDS"),
    ("tops", 61, "INVALID_MAX_SECONDS"),
])
def test_open_rejects_bad_fields(env: Env, category: str, max_seconds: int, code: str) -> None:
    response = env.open(category=category, max_seconds=max_seconds)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == code


def test_open_rejects_bad_image(env: Env) -> None:
    files = {"garment": ("g.jpg", b"not an image", "image/jpeg")}
    response = env.client.post("/v1/sessions", files=files,
                               data={"category": "tops", "max_seconds": "5"}, headers=AUTH)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_IMAGE"


def test_open_rejects_large_image() -> None:
    environment = Env(max_garment_bytes=100)
    response = environment.open()
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "IMAGE_TOO_LARGE"


def test_second_session_busy(env: Env) -> None:
    env.opened()
    response = env.open()
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "BUSY"


def test_unconnected_session_expires_and_frees_gpu(env: Env) -> None:
    first = env.opened()
    env.clock.t += 30
    env.opened()
    assert env.session(first["id"])["end_reason"] == "no_connection"


def test_end_session_idempotent(env: Env) -> None:
    body = env.opened()
    first = env.client.post(f"/v1/sessions/{body['id']}/end", headers=AUTH)
    second = env.client.post(f"/v1/sessions/{body['id']}/end", headers=AUTH)
    assert first.status_code == second.status_code == 200
    assert second.json()["end_reason"] == "ended_by_service"
    assert env.open().status_code == 201


def test_unknown_session_404(env: Env) -> None:
    assert env.client.get("/v1/sessions/nope", headers=AUTH).status_code == 404
    assert env.client.post("/v1/sessions/nope/end", headers=AUTH).status_code == 404


@pytest.mark.parametrize("token", ["", "garbage", "abc.1.sig"])
def test_ws_bad_token(env: Env, token: str) -> None:
    with env.client.websocket_connect(f"/v1/stream?token={token}") as ws:
        expect_close(ws, 4401)


def test_ws_expired_token(env: Env) -> None:
    body = env.opened()
    env.wall.t += 10 + 120
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        expect_close(ws, 4401)


def test_ws_token_of_ended_session(env: Env) -> None:
    body = env.opened()
    env.client.post(f"/v1/sessions/{body['id']}/end", headers=AUTH)
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        expect_close(ws, 4409)


def test_stream_answers_in_chunks_and_charges_from_first_output(env: Env) -> None:
    body = env.opened(max_seconds=20)
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        for _ in range(5):
            ws.send_bytes(jpeg())
        outputs = [ws.receive_bytes() for _ in range(5)]
        first = Image.open(io.BytesIO(outputs[0])).convert("RGB")
        assert first.getpixel((32, 1))[0] > 150  # the fake stamps the garment's colour
        assert first.getpixel((32, 40))[2] > 150  # and keeps the camera frame below
        env.clock.t += 2.5
        for _ in range(8):
            ws.send_bytes(jpeg())
        assert len([ws.receive_bytes() for _ in range(8)]) == 8
        ws.send_text('{"type": "end"}')
        ended = ws.receive_json()
        assert ended == {"type": "ended", "reason": "ended_by_client", "used_seconds": 3}
        expect_close(ws, 1000)
    assert env.session(body["id"])["used_seconds"] == 3
    assert env.backend.streams[0].closed
    assert env.open().status_code == 201


def test_stream_cut_at_max_seconds(env: Env) -> None:
    body = env.opened(max_seconds=10)
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        for _ in range(5):
            ws.send_bytes(jpeg())
        for _ in range(5):
            ws.receive_bytes()
        env.clock.t += 10
        assert ws.receive_json() == {"type": "ended", "reason": "time_up", "used_seconds": 10}
        expect_close(ws, 1000)
    assert env.session(body["id"])["end_reason"] == "time_up"


def test_stream_cut_when_idle() -> None:
    # A real clock: the idle mark is set when the server reads a frame, which a test cannot time.
    environment = Env(real_clock=True, idle_seconds=0.3)
    with environment.client:
        body = environment.opened()
        with environment.client.websocket_connect(environment.ws_path(body)) as ws:
            ws.send_bytes(jpeg())
            started = time.monotonic()
            assert ws.receive_json() == {"type": "ended", "reason": "idle", "used_seconds": 0}
            assert time.monotonic() - started < 3
            expect_close(ws, 4408)


def test_stream_ended_by_service(env: Env) -> None:
    body = env.opened()
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        ws.send_bytes(jpeg())
        env.client.post(f"/v1/sessions/{body['id']}/end", headers=AUTH)
        assert ws.receive_json()["reason"] == "ended_by_service"
        expect_close(ws, 1000)


def test_second_websocket_refused(env: Env) -> None:
    body = env.opened()
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        ws.send_bytes(jpeg())
        with env.client.websocket_connect(env.ws_path(body)) as second:
            expect_close(second, 4409)


def test_frame_too_large() -> None:
    environment = Env(max_frame_bytes=1000)
    with environment.client:
        body = environment.opened()
        with environment.client.websocket_connect(environment.ws_path(body)) as ws:
            ws.send_bytes(b"x" * 1001)
            assert ws.receive_json()["reason"] == "frame_too_large"
            expect_close(ws, 1009)


def test_client_disconnect_ends_session(env: Env) -> None:
    body = env.opened()
    with env.client.websocket_connect(env.ws_path(body)) as ws:
        ws.send_bytes(jpeg())
    assert env.wait_ended(body["id"])["end_reason"] == "disconnected"
    assert env.backend.streams[0].closed
    assert env.open().status_code == 201


class BrokenTryOn(FakeTryOn):
    def open(self, garment: Image.Image, category: str) -> TryOnStream:
        raise RuntimeError("CUDA out of memory")


def test_backend_failure_ends_session_with_error() -> None:
    environment = Env(backend=BrokenTryOn())
    with environment.client:
        body = environment.opened()
        with environment.client.websocket_connect(environment.ws_path(body)) as ws:
            assert ws.receive_json()["reason"] == "error"
            expect_close(ws, 1011)
        assert environment.open().status_code == 201

"""tryon_gpu HTTP + WebSocket API (ADR 0040 item 2).

ai-service, holding the service key, warms the GPU, opens a session and reads its used seconds; the
browser streams JPEG frames over `WS /v1/stream?token=` and gets the dressed frames back as JPEG.
With a session store (handover.py), the container that gets the WebSocket may be another one than
the container that opened the session.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import io
import json
import logging
import time
from collections.abc import Callable
from typing import Annotated, Any

import anyio
import anyio.to_thread
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from PIL import Image, UnidentifiedImageError

from tryon_gpu import tokens
from tryon_gpu.backends import StreamingTryOn, TryOnStream, create_backend
from tryon_gpu.backends.base import CATEGORIES
from tryon_gpu.handover import Handover, SessionStore, check
from tryon_gpu.prompts import PROMPTS, set_category
from tryon_gpu.sessions import Busy, NotFound, Session, SessionManager, Unavailable
from tryon_gpu.settings import Settings

log = logging.getLogger("tryon_gpu")

# WebSocket close codes
CLOSE_NORMAL = 1000
CLOSE_TOO_BIG = 1009
CLOSE_ERROR = 1011
CLOSE_BAD_TOKEN = 4401
CLOSE_IDLE = 4408
CLOSE_UNAVAILABLE = 4409

CLOSE_CODES = {"idle": CLOSE_IDLE, "frame_too_large": CLOSE_TOO_BIG, "error": CLOSE_ERROR}
QUEUE_FRAMES = 16  # about 0.7 s of camera input; older frames are dropped first
POLL_SECONDS = 0.25  # how often a waiting stream rechecks its limits
STORE_SECONDS = 5.0  # longest wait on the session store; past it the session stays local


def _error(code: int, error: str, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"code": error, "message": message})


def _session_view(session: Session, now: float) -> dict[str, Any]:
    return {
        "id": session.id,
        "category": session.category,
        "max_seconds": session.max_seconds,
        "used_seconds": session.used_seconds(now),
        "connected": session.connected,
        "ended": session.ended,
        "end_reason": session.end_reason,
    }


def _ws_base(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    scheme = "wss" if proto in ("https", "wss") else "ws"
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc))
    return f"{scheme}://{host}"


def _named(category: str, top: str, bottom: str) -> str:
    """The category whose prompt names the two garments of a set; `category` itself when there
    is no such prompt, so a caller with newer names still gets its session."""
    if category != "set" or not (top and bottom):
        return category
    named = set_category(top, bottom)
    if named not in PROMPTS:
        log.warning("no prompt names a set of %r and %r", top, bottom)
        return category
    return named


def _decode_garment(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image.convert("RGB")


class _End:
    """Queue marker: the reader stopped, for `reason`."""

    def __init__(self, reason: str) -> None:
        self.reason = reason


class StreamRun:
    """One WebSocket: a reader filling a short frame queue, a worker feeding it to the model."""

    def __init__(
        self,
        ws: WebSocket,
        manager: SessionManager,
        session: Session,
        stream: TryOnStream,
        settings: Settings,
    ) -> None:
        self._ws = ws
        self._manager = manager
        self._session = session
        self._stream = stream
        self._settings = settings
        self._queue: asyncio.Queue[bytes | _End] = asyncio.Queue(maxsize=QUEUE_FRAMES)
        self._last_input = manager.now()

    def _put(self, item: bytes | _End) -> None:
        if self._queue.full():
            self._queue.get_nowait()
        self._queue.put_nowait(item)

    async def _read(self) -> None:
        reason = "disconnected"
        try:
            while True:
                message = await self._ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                data = message.get("bytes")
                if data is not None:
                    if len(data) > self._settings.max_frame_bytes:
                        reason = "frame_too_large"
                        break
                    self._last_input = self._manager.now()
                    self._put(data)
                elif _is_end_message(message.get("text")):
                    reason = "ended_by_client"
                    break
        except WebSocketDisconnect:
            pass
        self._put(_End(reason))

    def _limit_reached(self) -> str | None:
        if self._session.ended:
            return self._session.end_reason or "ended"
        if self._manager.time_up(self._session):
            return "time_up"
        if self._manager.now() - self._last_input >= self._settings.idle_seconds:
            return "idle"
        return None

    async def run(self) -> str:
        reader = asyncio.create_task(self._read())
        try:
            while True:
                reason = self._limit_reached()
                if reason is not None:
                    return reason
                try:
                    item = await asyncio.wait_for(self._queue.get(), POLL_SECONDS)
                except TimeoutError:
                    continue
                if isinstance(item, _End):
                    return item.reason
                await self._process(item)
        finally:
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reader

    async def _process(self, frame: bytes) -> None:
        outputs = await asyncio.to_thread(self._stream.push, frame)
        for jpeg in outputs:
            if self._manager.time_up(self._session) or self._session.ended:
                return
            self._manager.mark_output(self._session)
            await self._ws.send_bytes(jpeg)


def _is_end_message(text: str | None) -> bool:
    if not text:
        return False
    try:
        payload = json.loads(text)
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("type") == "end"


def _log_load_failure(task: asyncio.Task[None]) -> None:
    if not task.cancelled() and task.exception() is not None:
        log.error("model load failed", exc_info=task.exception())


class TryOnService:
    """The state behind the routes: one backend, its sessions, the token secret."""

    def __init__(
        self,
        settings: Settings,
        backend: StreamingTryOn,
        clock: Callable[[], float],
        wall: Callable[[], float],
        store: SessionStore | None = None,
    ) -> None:
        key = settings.service_key.get_secret_value()
        if not key:
            raise RuntimeError("TRYON_GPU_SERVICE_KEY is empty; refusing to start")
        self.settings = settings
        self.backend = backend
        self.manager = SessionManager(clock, settings.connect_timeout_seconds)
        self._key = key.encode()
        self._secret = tokens.derive_secret(key)
        self._wall = wall
        self._store = store  # None: sessions are served only by the container that opened them
        self._load_task: asyncio.Task[None] | None = None

    def key_ok(self, presented: str | None) -> bool:
        return presented is not None and hmac.compare_digest(presented.encode(), self._key)

    def start_load(self) -> asyncio.Task[None]:
        """The model load in flight or done; a failed one is started again."""
        task = self._load_task
        if task is None or (task.done() and (task.cancelled() or task.exception() is not None)):
            task = asyncio.create_task(asyncio.to_thread(self.backend.load))
            task.add_done_callback(_log_load_failure)
            self._load_task = task
        return task

    async def ensure_loaded(self) -> None:
        if not self.backend.loaded:
            await asyncio.shield(self.start_load())

    def validate(self, category: str, max_seconds: int, garment: bytes) -> None:
        limit = self.settings.max_seconds_limit
        if category not in CATEGORIES:
            raise _error(422, "INVALID_CATEGORY", f"category must be one of {CATEGORIES}")
        if not 1 <= max_seconds <= limit:
            raise _error(422, "INVALID_MAX_SECONDS", f"max_seconds must be 1..{limit}")
        if len(garment) > self.settings.max_garment_bytes:
            raise _error(413, "IMAGE_TOO_LARGE", "garment image too large")
        try:
            _decode_garment(garment)
        except (UnidentifiedImageError, OSError) as exc:
            raise _error(422, "INVALID_IMAGE", "garment is not a readable image") from exc

    async def open(
        self, category: str, max_seconds: int, garment: bytes
    ) -> tuple[Session, str, int]:
        try:
            session = self.manager.open(category, max_seconds, garment)
        except Busy as exc:
            raise _error(409, "BUSY", "the GPU is serving another session") from exc
        expires_at = int(self._wall()) + max_seconds + self.settings.token_grace_seconds
        # Saved before the answer: Modal may send the WebSocket to another container.
        record = Handover(
            category=category, max_seconds=max_seconds, garment=garment, expires_at=expires_at
        )
        await self._save(session.id, record)
        return session, tokens.issue(self._secret, session.id, expires_at), expires_at

    def view(self, session_id: str, end_reason: str | None = None) -> dict[str, Any]:
        try:
            if end_reason is None:
                session = self.manager.get(session_id)
            else:
                session = self.manager.end(session_id, end_reason)
        except NotFound as exc:
            raise _error(404, "NOT_FOUND", "unknown session") from exc
        return _session_view(session, self.manager.now())

    async def end(self, session_id: str) -> dict[str, Any]:
        """Ends the session; its store copy goes first, so no container can adopt it later."""
        await self._take(session_id)
        return self.view(session_id, end_reason="ended_by_service")

    async def connect(self, token: str) -> Session | int:
        """The session the token opens, or the close code refusing it.

        A session this container does not know is adopted from the store when another container
        opened it. One it knows has its store copy dropped, so no other container adopts it too.
        """
        try:
            session_id = tokens.verify(self._secret, token, self._wall())
        except tokens.InvalidToken:
            return CLOSE_BAD_TOKEN
        try:
            claimed: Session | int = self.manager.connect(session_id)
        except NotFound:
            return await self._adopt(session_id)
        except Unavailable:
            claimed = CLOSE_UNAVAILABLE
        await self._take(session_id)
        return claimed

    async def _adopt(self, session_id: str) -> Session | int:
        """Opens here, under its own id, a session another container opened and saved."""
        record = await self._take(session_id)
        if record is None or self._wall() >= record["expires_at"]:
            return CLOSE_UNAVAILABLE
        try:
            self.manager.open(
                record["category"], record["max_seconds"], record["garment"], session_id=session_id
            )
        except Busy:
            return CLOSE_UNAVAILABLE
        log.info("session %s adopted from another container", session_id)
        return self.manager.connect(session_id)

    async def _save(self, session_id: str, record: Handover) -> None:
        """Best effort: without the copy, only this container can serve the session."""
        if self._store is None:
            return
        try:
            async with asyncio.timeout(STORE_SECONDS):
                await self._store.save(session_id, record)
        except Exception:
            log.warning("session %s: store save failed", session_id, exc_info=True)

    async def _take(self, session_id: str) -> Handover | None:
        """The store copy, removed; None when there is none or the store fails."""
        if self._store is None:
            return None
        try:
            async with asyncio.timeout(STORE_SECONDS):
                record = await self._store.take(session_id)
            return None if record is None else check(record)
        except Exception:
            log.warning("session %s: store take failed", session_id, exc_info=True)
            return None

    async def serve(self, ws: WebSocket, session: Session) -> None:
        reason = "error"
        model_stream: TryOnStream | None = None
        try:
            garment = _decode_garment(session.garment)
            model_stream = await asyncio.to_thread(self.backend.open, garment, session.category)
            run = StreamRun(ws, self.manager, session, model_stream, self.settings)
            reason = await run.run()
        except asyncio.CancelledError:
            reason = "disconnected"  # the server dropped the connection (shutdown, client gone)
            raise
        except Exception:
            log.exception("stream %s failed", session.id)
        finally:
            try:
                if model_stream is not None:
                    # Released even when cancelled, before the GPU slot is offered again.
                    with anyio.CancelScope(shield=True):
                        await anyio.to_thread.run_sync(model_stream.close)
            finally:
                reason = self.manager.end(session.id, reason).end_reason or reason
        if reason != "disconnected":
            with contextlib.suppress(Exception):
                await ws.send_json(
                    {
                        "type": "ended",
                        "reason": reason,
                        "used_seconds": session.used_seconds(self.manager.now()),
                    }
                )
                await ws.close(CLOSE_CODES.get(reason, CLOSE_NORMAL))


def _service(request: Request) -> TryOnService:
    return request.app.state.service


Service = Annotated[TryOnService, Depends(_service)]


def _require_key(service: Service, x_service_key: Annotated[str | None, Header()] = None) -> None:
    if not service.key_ok(x_service_key):
        raise _error(status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", "invalid service key")


router = APIRouter()
authed = APIRouter(dependencies=[Depends(_require_key)])


@router.get("/health")
async def health(service: Service) -> dict[str, Any]:
    return {"status": "ok", "backend": service.backend.name, "loaded": service.backend.loaded}


@authed.post("/v1/warm", status_code=status.HTTP_202_ACCEPTED)
async def warm(service: Service) -> dict[str, Any]:
    if not service.backend.loaded:
        service.start_load()
    return {"loaded": service.backend.loaded}


@authed.post("/v1/sessions", status_code=status.HTTP_201_CREATED)
async def open_session(
    request: Request,
    service: Service,
    garment: Annotated[UploadFile, File()],
    category: Annotated[str, Form()],
    max_seconds: Annotated[int, Form()],
    top: Annotated[str, Form()] = "",
    bottom: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    data = await garment.read(service.settings.max_garment_bytes + 1)
    service.validate(category, max_seconds, data)
    await service.ensure_loaded()
    session, token, expires_at = await service.open(
        _named(category, top, bottom), max_seconds, data
    )
    return {
        "id": session.id,
        "token": token,
        "expires_at": expires_at,
        "ws_url": f"{_ws_base(request)}/v1/stream?token={token}",
    }


@authed.get("/v1/sessions/{session_id}")
async def get_session(session_id: str, service: Service) -> dict[str, Any]:
    return service.view(session_id)


@authed.post("/v1/sessions/{session_id}/end")
async def end_session(session_id: str, service: Service) -> dict[str, Any]:
    return await service.end(session_id)


@router.websocket("/v1/stream")
async def stream(ws: WebSocket, token: str = "") -> None:
    service: TryOnService = ws.app.state.service
    # Claim the session before the handshake completes, so nothing can end it in between.
    claimed = await service.connect(token)
    await ws.accept()
    if isinstance(claimed, int):
        await ws.close(claimed)
        return
    await service.serve(ws, claimed)


def create_app(
    settings: Settings | None = None,
    backend: StreamingTryOn | None = None,
    clock: Callable[[], float] = time.monotonic,
    wall: Callable[[], float] = time.time,
    store: SessionStore | None = None,
) -> FastAPI:
    settings = settings or Settings()
    service = TryOnService(settings, backend or create_backend(settings), clock, wall, store)
    app = FastAPI(title="tryon_gpu", version="0.1.0")
    app.state.service = service
    app.include_router(router)
    app.include_router(authed)
    return app

"""Dev-only routes for the agent test page (never part of the runtime app; import-linter keeps
runtime code away from `eval`).

- GET  /dev/chat                          the test page (static HTML)
- POST /dev/token {"role"}                a dev JWT for CUSTOMER / STAFF / ADMIN, signed with the
                                          .dev-keys pair that JWKS_URL points at
- GET  /dev/conversations/{id}/traces     the Langfuse trace of each saved turn, with its URL
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select

from ai_service.eval.fake_store import FakeStore
from ai_service.models.conversation import ChatMessage

REPO_ROOT = Path(__file__).resolve().parents[4]
DEV_KEYS_DIR = REPO_ROOT / ".dev-keys"
PAGE = Path(__file__).resolve().parent / "static" / "dev_chat.html"
# One fixture user per role: its conversations stay together across page reloads, and the fake
# core has a cart and orders for it.
DEV_USERS = {"CUSTOMER": "cus_lan", "STAFF": "staff_hoa", "ADMIN": "admin_minh"}


class TokenIn(BaseModel):
    role: Literal["CUSTOMER", "STAFF", "ADMIN"]


def build_dev_router(keys_dir: Path = DEV_KEYS_DIR) -> APIRouter:
    router = APIRouter(prefix="/dev", tags=["dev"])

    @router.get("/chat", include_in_schema=False)
    async def chat_page() -> FileResponse:
        return FileResponse(PAGE, media_type="text/html")

    @router.post("/token")
    async def dev_token(body: TokenIn) -> dict[str, str]:
        dev_keys = _dev_keys_module()
        key = dev_keys.load_private_key(keys_dir / "private.pem")
        kid = (keys_dir / "kid.txt").read_text(encoding="utf-8").strip()
        user_id = FakeStore().user_by_key(DEV_USERS[body.role])["id"]
        return {
            "token": dev_keys.sign_token(key, kid, sub=user_id, role=body.role),
            "user_id": user_id,
        }

    @router.get("/conversations/{conversation_id}/traces")
    async def traces(conversation_id: uuid.UUID, request: Request) -> list[dict[str, Any]]:
        async with request.app.state.sessionmaker() as session:
            rows = await session.execute(
                select(
                    ChatMessage.id,
                    ChatMessage.role,
                    ChatMessage.trace_id,
                    ChatMessage.guardrail_flag,
                )
                .where(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.trace_id.is_not(None),
                )
                .order_by(ChatMessage.created_at)
            )
            found = [tuple(row) for row in rows]
        stack = request.app.state.chat_stack
        store = stack.trace_store if stack is not None else None
        result = []
        for message_id, role, trace_id, flag in found:
            # get_trace_url looks the project up over HTTP: keep it off the event loop.
            url = await asyncio.to_thread(store.trace_url, trace_id) if store else None
            result.append(
                {
                    "message_id": str(message_id),
                    "role": role,
                    "trace_id": trace_id,
                    "flag": flag,
                    "url": url,
                }
            )
        return result

    return router


def _dev_keys_module() -> Any:
    scripts = str(REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import dev_keys

    return dev_keys

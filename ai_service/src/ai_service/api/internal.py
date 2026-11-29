"""/internal/v1 routes (B5 2-5, 4-3): called by core with its service key.

Outside /ai on purpose: the reverse proxy only routes /api and /ai, so these are not public.
"""

from __future__ import annotations

import secrets
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request

from ai_service.core.errors import AppError
from ai_service.schemas.observability import AiUsage
from ai_service.services.usage import UsageService


async def require_service_key(
    request: Request, x_service_key: Annotated[str, Header()] = ""
) -> None:
    expected = request.app.state.settings.internal_service_key.get_secret_value()
    # Without a configured key nothing is accepted.
    if not expected or not secrets.compare_digest(x_service_key.encode(), expected.encode()):
        raise AppError("UNAUTHENTICATED", "Invalid service key")


async def get_usage_service(request: Request) -> UsageService:
    return request.app.state.usage_service


router = APIRouter(tags=["internal"], dependencies=[Depends(require_service_key)])


@router.get("/usage/summary")
async def usage_summary(
    service: Annotated[UsageService, Depends(get_usage_service)],
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
) -> AiUsage:
    return await service.summary(start, end)

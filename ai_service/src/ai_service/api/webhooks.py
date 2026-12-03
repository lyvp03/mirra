"""/ai/v1/webhooks (B5 4-1, 2-5): called by the try-on provider, authenticated by its signature,
which `TryOnProvider.parse_callback` checks. The query string travels too: a provider that does
not sign its webhooks is checked by the secret we put into the callback URL (ADR 0023)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from ai_service.api.tryon import ServiceDep

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

MAX_CALLBACK_BYTES = 20 * 1024 * 1024  # a callback may carry the result image


@router.post("/tryon", status_code=status.HTTP_204_NO_CONTENT)
async def tryon_callback(request: Request, service: ServiceDep) -> Response:
    body = await request.body()
    await service.handle_callback(
        body[:MAX_CALLBACK_BYTES], dict(request.headers), dict(request.query_params)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)

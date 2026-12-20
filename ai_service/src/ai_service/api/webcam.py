"""/ai/v1/webcam routes (B5 4-1, 5-4, UC33)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, UploadFile, status

from ai_service.api.tryon import UserDep, read_upload
from ai_service.core.errors import AppError
from ai_service.schemas.tryon import TryOnJobOut
from ai_service.schemas.webcam import (
    AvailabilityOut,
    EndSessionIn,
    OpenSessionIn,
    WebcamSessionOut,
)
from ai_service.services.webcam import WebcamService

router = APIRouter(prefix="/webcam", tags=["webcam"])


async def get_webcam_service(request: Request) -> WebcamService:
    service = getattr(request.app.state, "webcam_service", None)
    if service is None:
        raise AppError("FEATURE_DISABLED", "No realtime try-on provider is configured")
    return service


ServiceDep = Annotated[WebcamService, Depends(get_webcam_service)]


@router.get("/availability")
async def availability(user: UserDep, service: ServiceDep) -> AvailabilityOut:
    return await service.availability(user)


@router.post("/warm", status_code=status.HTTP_204_NO_CONTENT)
async def warm(user: UserDep, service: ServiceDep) -> None:
    """The webcam box opened (ADR 0040, an addition to B5 5-4): warm a cold provider."""
    await service.warm(user)


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def open_session(body: OpenSessionIn, user: UserDep, service: ServiceDep) -> WebcamSessionOut:
    return await service.open_session(user, body.variant_ids)


@router.post("/sessions/{session_id}/end")
async def end_session(
    session_id: UUID, body: EndSessionIn, user: UserDep, service: ServiceDep
) -> WebcamSessionOut:
    return await service.end_session(user, session_id, body.used_seconds)


@router.post("/sessions/{session_id}/snapshots", status_code=status.HTTP_201_CREATED)
async def save_snapshot(
    session_id: UUID, user: UserDep, service: ServiceDep, file: Annotated[UploadFile, File()]
) -> TryOnJobOut:
    return await service.save_snapshot(user, session_id, await read_upload(file))

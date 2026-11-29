"""/ai/v1/tryon routes (B5 4-1, 5-3)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from ai_service.api.params import PageNumber
from ai_service.api.sse import event_stream
from ai_service.core.errors import AppError
from ai_service.core.security import CurrentUser, get_current_user
from ai_service.domain.images import MAX_BYTES
from ai_service.schemas.tryon import (
    ConsentIn,
    ConsentOut,
    CreateJobCmd,
    PhotoOut,
    QuotaOut,
    TryOnHistoryPage,
    TryOnJobOut,
)
from ai_service.services.tryon import TryOnService

router = APIRouter(prefix="/tryon", tags=["tryon"])


async def get_tryon_service(request: Request) -> TryOnService:
    service = getattr(request.app.state, "tryon_service", None)
    if service is None:
        raise AppError("FEATURE_DISABLED", "Try-on needs MinIO and core-api to be configured")
    return service


UserDep = Annotated[CurrentUser, Depends(get_current_user)]
ServiceDep = Annotated[TryOnService, Depends(get_tryon_service)]


async def read_upload(file: UploadFile) -> bytes:
    """The file's bytes, refusing anything over 5 MB without reading all of it."""
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise AppError("FILE_TOO_LARGE", "Ảnh lớn hơn 5 MB.")
    return data


@router.get("/consent")
async def consent_status(user: UserDep, service: ServiceDep) -> ConsentOut:
    return await service.consent_status(user)


@router.post("/consent", status_code=status.HTTP_204_NO_CONTENT)
async def accept_consent(body: ConsentIn, user: UserDep, service: ServiceDep) -> Response:
    await service.accept_consent(user, body.terms_version)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/photos")
async def list_photos(user: UserDep, service: ServiceDep) -> list[PhotoOut]:
    return await service.list_photos(user)


@router.post("/photos", status_code=status.HTTP_201_CREATED)
async def upload_photo(
    user: UserDep, service: ServiceDep, file: Annotated[UploadFile, File()]
) -> PhotoOut:
    return await service.upload_photo(user, await read_upload(file))


@router.delete("/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_photo(photo_id: UUID, user: UserDep, service: ServiceDep) -> Response:
    await service.delete_photo(user, photo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/quota")
async def quota(user: UserDep, service: ServiceDep) -> QuotaOut:
    return await service.quota(user)


@router.post(
    "/jobs",
    status_code=status.HTTP_202_ACCEPTED,
    responses={status.HTTP_200_OK: {"model": TryOnJobOut, "description": "Existing result"}},
)
async def create_job(
    body: CreateJobCmd,
    response: Response,
    user: UserDep,
    service: ServiceDep,
    idempotency_key: Annotated[UUID, Header()],  # one per click (B5 1-5)
) -> TryOnJobOut:
    result = await service.create_job(user, body, str(idempotency_key))
    if result.cached:
        response.status_code = status.HTTP_200_OK
    return result.job


@router.post("/jobs/{job_id}/video", status_code=status.HTTP_202_ACCEPTED)
async def create_video(
    job_id: UUID,
    user: UserDep,
    service: ServiceDep,
    idempotency_key: Annotated[UUID, Header()],
) -> TryOnJobOut:
    return await service.create_video(user, job_id, str(idempotency_key))


@router.get("/jobs/{job_id}")
async def get_job(job_id: UUID, user: UserDep, service: ServiceDep) -> TryOnJobOut:
    return await service.get_job(user, job_id)


@router.get("/jobs/{job_id}/stream")
async def stream_job(job_id: UUID, user: UserDep, service: ServiceDep) -> StreamingResponse:
    return await event_stream(service.stream(user, job_id))


@router.get("/history")
async def history(user: UserDep, service: ServiceDep, page: PageNumber = 1) -> TryOnHistoryPage:
    return await service.history(user, page)

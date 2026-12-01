"""`/internal/v1` for ai_service and ai-worker (B5 4-2). Caddy does not route it; every route
needs the service key, and a user's token grants nothing here."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from core_api.api.deps import get_catalog_service, get_settings_service, require_service_key
from core_api.core.errors import AppError, FieldError
from core_api.domain.catalog import MAX_IDS
from core_api.schemas.internal import (
    AllSettings,
    DocumentIds,
    IndexDocument,
    SourceType,
    VariantList,
)
from core_api.services.catalog import CatalogService
from core_api.services.settings import SettingsService

router = APIRouter(
    prefix="/internal/v1", tags=["internal"], dependencies=[Depends(require_service_key)]
)
Catalog = Annotated[CatalogService, Depends(get_catalog_service)]


@router.get("/settings")
async def settings(
    service: Annotated[SettingsService, Depends(get_settings_service)],
) -> AllSettings:
    return AllSettings(settings=await service.values())


@router.get("/variants")
async def variants(
    catalog: Catalog, ids: Annotated[str, Query(max_length=MAX_IDS * 40)] = ""
) -> VariantList:
    parts = [part.strip() for part in ids.split(",") if part.strip()]
    try:
        if len(parts) > MAX_IDS:
            raise ValueError(f"at most {MAX_IDS} ids")
        wanted = [UUID(part) for part in parts]
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", errors=[FieldError("ids", str(exc))]) from exc
    return VariantList(items=await catalog.get_variants(wanted))


@router.get("/index-documents/{source_type}")
async def document_ids(catalog: Catalog, source_type: SourceType) -> DocumentIds:
    return DocumentIds(ids=await catalog.list_index_document_ids(source_type))


@router.get("/index-documents/{source_type}/{id}")
async def document(catalog: Catalog, source_type: SourceType, id: UUID) -> IndexDocument:
    return await catalog.get_index_document(source_type, id)

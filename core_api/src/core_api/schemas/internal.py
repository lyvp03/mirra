"""Answers of the internal API (B5 4-2; ADR 0004, 0017). ai_service refuses members it does
not know: a change here changes it in the same piece of work (core_api/CLAUDE.md)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core_api.domain.catalog import Slot
from core_api.domain.events import FaqKind


class SourceType(StrEnum):
    PRODUCT = "PRODUCT"
    FAQ = "FAQ"


class AllSettings(BaseModel):
    settings: dict[str, Any]


class VariantInfo(BaseModel):
    variant_id: UUID
    product_id: UUID
    product_name: str
    slot: Slot
    color: str
    size: str
    effective_price: int
    in_stock: bool
    published: bool
    try_on_enabled: bool
    tryon_image_url: str | None  # ADR 0003; None for accessories


class VariantList(BaseModel):
    items: list[VariantInfo]


class DocumentIds(BaseModel):
    ids: list[UUID]


class ProductDocument(BaseModel):
    source_type: Literal["PRODUCT"] = "PRODUCT"
    id: UUID
    visible: bool
    name: str
    name_vi: str | None
    category: str  # its name
    material: str | None
    description: str
    colors: list[str]


class FaqDocument(BaseModel):
    source_type: Literal["FAQ"] = "FAQ"
    id: UUID
    visible: bool
    kind: FaqKind
    question: str
    answer: str


IndexDocument = ProductDocument | FaqDocument

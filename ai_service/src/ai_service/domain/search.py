"""Semantic search types (B6 4-4) and the text ai embeds for each indexed document.

`build_content` defines the embedding text (docs/plans/knowledge.md section 6, ADR 0004):
core returns plain fields, ai owns the text, so changing it never needs a core release.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID


class SourceType(StrEnum):
    """Upper case, the same as the B4 CHECK on ai.search_documents.source_type."""

    PRODUCT = "PRODUCT"
    FAQ = "FAQ"


@dataclass(frozen=True)
class SearchHit:
    source_type: SourceType
    source_id: UUID
    content: str
    score: float  # cosine similarity: 1 = same direction


@dataclass(frozen=True)
class SearchFilters:
    # Category, price and stock are filtered by core on fresh data (plan D3).
    source_type: SourceType = SourceType.PRODUCT
    # Rank only these documents: the ones core kept (ADR 0036). None: all of them.
    source_ids: frozenset[UUID] | None = None


class ProductSearch(Protocol):
    """What agent tools need from SearchIndexService (assistant plan D6).

    Tools depend on this Protocol, not on the service, so the agent never imports the services
    layer; the composition root passes the real SearchIndexService.
    """

    async def search(self, query: str, filters: SearchFilters, k: int) -> list[SearchHit]: ...


def build_content(source_type: SourceType, doc: Mapping[str, Any]) -> str:
    if source_type is SourceType.FAQ:
        return f"[{doc['kind']}] {doc['question']}\n{doc['answer']}"
    return _product_content(doc)


# The labelled lines of a product's text, between its names and its description.
_CATEGORY, _MATERIAL, _COLOURS = "Danh mục: ", "Chất liệu: ", "Màu: "


def _product_content(doc: Mapping[str, Any]) -> str:
    name = f"{doc['name']} / {doc['name_vi']}" if doc.get("name_vi") else doc["name"]
    lines = [name, f"{_CATEGORY}{doc['category']}"]
    if doc.get("material"):
        lines.append(f"{_MATERIAL}{doc['material']}")
    if doc.get("colors"):
        lines.append(f"{_COLOURS}{', '.join(doc['colors'])}")
    if doc.get("description"):
        lines.append(doc["description"])
    return "\n".join(lines)


def product_lead(content: str) -> str:
    """What a product's text (`build_content`) says the product is: its names and the first
    sentence of its description. The sentences after that name what to wear it with."""
    names, *rest = content.split("\n")
    labels = (_CATEGORY, _MATERIAL, _COLOURS)
    described = next((line for line in rest if not line.startswith(labels)), "")
    first = re.split(r"[.!?](?:\s|$)", described, maxsplit=1)[0]
    return f"{names}. {first}"

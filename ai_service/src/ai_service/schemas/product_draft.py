"""Product draft DTOs (B5 4-1, UC18)."""

from __future__ import annotations

from pydantic import BaseModel


class CategorySuggestion(BaseModel):
    slug: str
    name: str


class ProductDraft(BaseModel):
    """Prefills the product form; nothing is saved (B3 3-6)."""

    name: str
    description: str
    material: str | None = None
    suggested_category: CategorySuggestion | None = None
    colors: list[str]
    tags: list[str]
    ai_generated: bool = True

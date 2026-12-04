"""Product draft DTOs (B5 4-1, UC18)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CategorySuggestion(BaseModel):
    slug: str = Field(description="Category slug, as GET /categories lists it")
    name: str


class ProductDraft(BaseModel):
    """The answer of POST /ai/v1/product-drafts: prefills the product form (A04), nothing is
    saved (B3 3-6). The staff member reviews every field before creating the product."""

    name: str = Field(description="English trade name, e.g. 'Lily Mini Dress' (ADR 0019)")
    name_vi: str | None = Field(
        None,
        description="Vietnamese descriptive name for search and the secondary label, e.g. "
        "'Đầm Mini Trắng Dáng Chữ A' (ADR 0003, 0028 D12); null when the model gave none",
    )
    description: str = Field(description="Vietnamese description, 2-4 sentences")
    material: str | None = Field(None, description="Only when the note stated it")
    suggested_category: CategorySuggestion | None = None
    colors: list[str] = Field(description="Vietnamese colour names seen, main colour first (≤ 5)")
    tags: list[str] = Field(description="Vietnamese search words (≤ 8); core stores none (D11)")
    ai_generated: bool = Field(True, description="Always true: the form's 'Do AI tạo' mark")

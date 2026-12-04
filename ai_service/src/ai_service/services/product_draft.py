"""ProductDraftService (B6 4-4, UC18): a product draft from photos, for staff to review.

The model answers with structured output; categories come from core's public API; nothing is saved.
"""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, create_model

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.llm import LLMProvider
from ai_service.core.cost import CostGuard, CostRecorder, Feature
from ai_service.core.errors import AppError
from ai_service.core.security import CurrentUser
from ai_service.domain.images import ImageRejected, ImageValidator
from ai_service.domain.roles import Role
from ai_service.schemas.product_draft import CategorySuggestion, ProductDraft

logger = logging.getLogger(__name__)

PROMPT_FILE = Path(__file__).resolve().parents[1] / "agent" / "prompts" / "product_draft.md"
PURPOSE = "draft"
MAX_IMAGES = 4  # B5 4-1
MAX_NOTE_CHARS = 1000
MAX_NAME_CHARS = 200  # core.products.name, material (B4)
MAX_DESCRIPTION_CHARS = 2000
MAX_COLORS = 5
MAX_TAGS = 8
MAX_WORD_CHARS = 50
FAILED_MESSAGE = "Chưa tạo được bản nháp. Bạn hãy thử lại hoặc tự điền biểu mẫu."


class ProductDraftService:
    def __init__(
        self,
        llm: LLMProvider,
        core: CoreApiClient,
        costs: CostRecorder,
        guard: CostGuard,
        validator: ImageValidator,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._llm = llm
        self._core = core
        self._costs = costs
        self._guard = guard
        self._validator = validator
        self._clock = clock
        self._prompt = PROMPT_FILE.read_text(encoding="utf-8")

    async def generate(self, images: list[bytes], note: str, actor: CurrentUser) -> ProductDraft:
        if actor.role not in (Role.STAFF, Role.ADMIN):
            raise AppError("FORBIDDEN", "Product drafts are for staff")
        if not 1 <= len(images) <= MAX_IMAGES:
            raise AppError("VALIDATION_ERROR", f"Cần từ 1 đến {MAX_IMAGES} ảnh.")
        if len(note) > MAX_NOTE_CHARS:
            raise AppError("VALIDATION_ERROR", f"Ghi chú dài tối đa {MAX_NOTE_CHARS} ký tự.")
        await self._guard.ensure_available(Feature.PRODUCT_DRAFT, self._clock())
        pictures = [await self._prepare(image) for image in images]
        body = await self._core.request("GET", "/categories", None)
        categories = {c["slug"]: c["name"] for c in body["items"]}
        answer = await self._ask(pictures, note, categories)
        return _draft(answer, categories)

    async def _prepare(self, image: bytes) -> bytes:
        try:
            self._validator.content_type(image)
            return await asyncio.to_thread(self._validator.for_model, image)
        except ImageRejected as exc:
            raise AppError(exc.code, exc.detail) from exc

    async def _ask(
        self, pictures: Sequence[bytes], note: str, categories: dict[str, str]
    ) -> BaseModel:
        listing = "\n".join(f"{slug}: {name}" for slug, name in categories.items())
        text = f"<categories>\n{listing}\n</categories>\n<note>\n{note.strip()}\n</note>"
        content: list[str | dict[str, Any]] = [{"type": "text", "text": text}]
        content += [
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(p).decode()}"},
            }
            for p in pictures
        ]
        try:
            model = self._llm.chat_model(PURPOSE).with_structured_output(
                _output_schema(list(categories)), include_raw=True
            )
            result = await model.ainvoke(
                [SystemMessage(self._prompt), HumanMessage(content=content)]
            )
        except Exception as exc:
            logger.exception("The product draft model call failed")
            raise AppError("DRAFT_FAILED", FAILED_MESSAGE) from exc
        assert isinstance(result, dict)  # include_raw=True
        # Recorded before the output is judged: a useless answer costs money too.
        if usage := result["raw"].usage_metadata:
            await self._costs.record_tokens(
                Feature.PRODUCT_DRAFT,
                self._llm.model_id(PURPOSE),
                usage["input_tokens"],
                usage["output_tokens"],
            )
        if result["parsed"] is None:
            logger.warning("Unusable product draft: %s", result["parsing_error"])
            raise AppError("DRAFT_FAILED", FAILED_MESSAGE)
        return result["parsed"]


def _output_schema(slugs: list[str]) -> type[BaseModel]:
    category: Any = Literal.__getitem__(tuple(slugs)) | None if slugs else None
    return create_model(
        "ProductDraftOutput",
        __doc__="A draft of one product.",
        name=(str, Field(description="English commercial name")),
        name_vi=(str | None, Field(description="Vietnamese descriptive name")),
        description=(str, Field(description="Vietnamese description")),
        material=(str | None, Field(description="Only if the note states it")),
        category=(category, Field(description="Category slug")),
        colors=(list[str], Field(description="Vietnamese color names")),
        tags=(list[str], Field(description="Vietnamese search words")),
    )


def _draft(answer: Any, categories: dict[str, str]) -> ProductDraft:
    """Fit the answer to the product form."""
    name = answer.name.strip()[:MAX_NAME_CHARS]
    description = answer.description.strip()[:MAX_DESCRIPTION_CHARS]
    if not name or not description:
        raise AppError("DRAFT_FAILED", FAILED_MESSAGE)
    slug = answer.category
    return ProductDraft(
        name=name,
        name_vi=(answer.name_vi or "").strip()[:MAX_NAME_CHARS] or None,
        description=description,
        material=(answer.material or "").strip()[:MAX_NAME_CHARS] or None,
        suggested_category=CategorySuggestion(slug=slug, name=categories[slug]) if slug else None,
        colors=_words(answer.colors, MAX_COLORS),
        tags=_words(answer.tags, MAX_TAGS),
    )


def _words(values: list[str], limit: int) -> list[str]:
    cleaned = (v.strip()[:MAX_WORD_CHARS] for v in values)
    return list(dict.fromkeys(v for v in cleaned if v))[:limit]

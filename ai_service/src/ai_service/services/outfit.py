"""OutfitService (B6 4-1, UC31): suggest up to 3 sets around one item, and redraw saved ones.

BR20 is enforced by code (`SetRule`); the model only picks among candidates that already pass and
writes one sentence about each (docs/plans/outfit.md).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode
from uuid import UUID, uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.llm import LLMProvider
from ai_service.core.cost import CostRecorder, CostRef, Feature
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.cards import OutfitCard, OutfitItem, OutfitSet
from ai_service.domain.chat import ChatActor
from ai_service.domain.guardrail import normalise_amounts
from ai_service.domain.outfit import (
    BOTTOM,
    PARTNER_SLOT,
    TOP,
    OutfitRequest,
    OutfitResult,
    SetRule,
    SetRuleViolation,
    VariantInfo,
)
from ai_service.domain.search import ProductSearch, SearchFilters, SourceType
from ai_service.models.outfit_suggestion import OutfitSuggestion
from ai_service.repositories.conversation import ConversationRepository
from ai_service.repositories.outfit_suggestion import OutfitSuggestionRepository

logger = logging.getLogger(__name__)

PROMPT_FILE = Path(__file__).resolve().parents[1] / "agent" / "prompts" / "outfit.md"
MAX_SETS = 3  # B1 6-2
MAX_CANDIDATES = 30  # B5 3-2: at most 30 ids per request
ENOUGH_CANDIDATES = 8
MAX_REASON_CHARS = 200
MODEL_TIMEOUT_S = 10.0
DEFAULT_REASON = "Hai món phối hợp được với nhau, đang còn hàng và thử đồ được."
SLOT_VI = {TOP: "áo", BOTTOM: "quần hoặc chân váy"}


class OutfitSuggestionOut(BaseModel):
    id: UUID
    conversation_id: UUID
    anchor_variant_id: UUID | None
    sets: list[OutfitSet]


@dataclass(frozen=True)
class _Candidate:
    info: VariantInfo
    product: dict[str, Any]  # public product body: slug, material, description


def vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + "đ"


class OutfitService:
    def __init__(
        self,
        search: ProductSearch,
        core: CoreApiClient,
        llm: LLMProvider,
        uow_factory: Callable[[], UnitOfWork],
        *,
        costs: CostRecorder | None = None,
        rule: SetRule | None = None,
        timeout_s: float = MODEL_TIMEOUT_S,
    ) -> None:
        self._search = search
        self._core = core
        self._llm = llm
        self._uow_factory = uow_factory
        self._costs = costs
        self._rule = rule or SetRule()
        self._timeout_s = timeout_s
        self._prompt = PROMPT_FILE.read_text(encoding="utf-8").strip()

    # ------------------------------------------------------------------ suggest

    async def propose(self, request: OutfitRequest, access_token: str | None) -> OutfitResult:
        anchor = await self._usable_item(request.slug, request.color, access_token)
        if isinstance(anchor, str):
            return OutfitResult(anchor)
        if request.partner_slug is not None:
            return await self._exact_set(request, anchor, request.partner_slug, access_token)
        candidates = await self._candidates(request, anchor, access_token)
        if not candidates:
            return OutfitResult(self._unmet(request, anchor.info))
        candidates = await self._new_first(request.conversation_id, anchor.info, candidates)
        picks = await self._pick(request, anchor, candidates)
        return await self._save(request, anchor, picks)

    async def _exact_set(
        self, request: OutfitRequest, anchor: _Candidate, slug: str, token: str | None
    ) -> OutfitResult:
        """The one set the customer settled on, never another in its place (ADR 0048)."""
        partner = await self._usable_item(slug, request.partner_color, token)
        if isinstance(partner, str):
            return OutfitResult(partner)
        if partner.info.slot != PARTNER_SLOT[anchor.info.slot]:
            return OutfitResult(
                f"{anchor.info.product_name} và {partner.info.product_name} không ghép thành set "
                "được (set gồm 1 áo và 1 quần hoặc chân váy)."
            )
        total = anchor.info.effective_price + partner.info.effective_price
        if request.budget_max is not None and total > request.budget_max:
            return OutfitResult(
                f"Set {anchor.info.product_name} và {partner.info.product_name} tổng {vnd(total)}, "
                f"vượt ngân sách {vnd(request.budget_max)}. "
                "Đề nghị khách nới ngân sách hoặc đổi món."
            )
        return await self._save(request, anchor, await self._pick(request, anchor, [partner]))

    async def _usable_item(
        self, slug: str, color: str | None, token: str | None
    ) -> _Candidate | str:
        """The item as one half of a set, or the reason it cannot be. No color: any in stock."""
        product = await self._core.request("GET", f"/products/{slug}", token)
        variants = [
            v
            for v in product["variants"]
            if color is None or v["color"].casefold() == color.casefold()
        ]
        if not variants:
            return f"{product['name']} không có màu {color}."
        chosen = next((v for v in variants if v["in_stock"]), variants[0])
        [info] = await self._variants([chosen["id"]])
        if info.slot == "ONE_PIECE":  # UC31 1b
            return f"{info.product_name} là đầm liền nên không phối set. Gợi ý thử riêng món này."
        if info.slot not in PARTNER_SLOT:
            return (
                f"{info.product_name} không ghép được vào set (set gồm 1 áo và 1 quần hoặc "
                "chân váy)."
            )
        if not info.can_try_on:
            return f"{info.product_name} chưa hỗ trợ thử đồ nên không ghép set."
        if not info.in_stock:
            return f"{info.product_name} màu {info.color} đã hết hàng."
        return _Candidate(info, product)

    async def _candidates(
        self, request: OutfitRequest, anchor: _Candidate, token: str | None
    ) -> list[_Candidate]:
        slot = PARTNER_SLOT[anchor.info.slot]
        description = anchor.product.get("name_vi") or anchor.info.product_name
        query = f"{SLOT_VI[slot]} {request.occasion or ''} phối cùng {description}"
        hits = await self._search.search(query, SearchFilters(SourceType.PRODUCT), MAX_CANDIDATES)
        ids = [str(h.source_id) for h in hits]
        listed = await self._listed({"ids": ",".join(ids)}, token)
        rank = {product_id: n for n, product_id in enumerate(ids)}
        listed.sort(key=lambda p: rank.get(p["id"], len(rank)))  # core answers in its own order
        found = await self._partners(listed, slot)
        if len(found) < ENOUGH_CANDIDATES:  # the search may be full of other slots
            seen = {c.info.product_id for c in found}
            found += [
                c for c in await self._by_category(slot, token) if c.info.product_id not in seen
            ]
        budget = request.budget_max
        return [
            c
            for c in found
            if budget is None or anchor.info.effective_price + c.info.effective_price <= budget
        ]

    async def _listed(self, filters: dict[str, str], token: str | None) -> list[dict[str, Any]]:
        if filters.get("ids") == "":
            return []
        params = {**filters, "in_stock": "true", "page_size": str(MAX_CANDIDATES)}
        path = f"/products?{urlencode(params, quote_via=quote, safe=',')}"
        return list((await self._core.request("GET", path, token))["items"])

    async def _by_category(self, slot: str, token: str | None) -> list[_Candidate]:
        categories = (await self._core.request("GET", "/categories", token))["items"]
        found: list[_Candidate] = []
        for category in (c["slug"] for c in categories if c["slot"] == slot):
            found += await self._partners(await self._listed({"category": category}, token), slot)
        return found

    async def _partners(self, products: list[dict[str, Any]], slot: str) -> list[_Candidate]:
        """One in-stock variant per product, kept when it can complete the set."""
        chosen: dict[str, dict[str, Any]] = {}
        for product in products[:MAX_CANDIDATES]:
            variant = next((v for v in product["variants"] if v["in_stock"]), None)
            if variant:
                chosen[variant["id"]] = product
        infos = {str(info.variant_id): info for info in await self._variants(list(chosen))}
        return [
            _Candidate(info, product)  # in the order of `products`
            for variant_id, product in chosen.items()
            if (info := infos.get(variant_id))
            and info.slot == slot
            and info.can_try_on
            and info.in_stock
        ]

    async def _variants(self, ids: list[str]) -> list[VariantInfo]:
        if not ids:
            return []
        body = await self._core.internal("/internal/v1/variants", {"ids": ",".join(ids)})
        return [VariantInfo.from_core(item) for item in body["items"]]

    def _unmet(self, request: OutfitRequest, anchor: VariantInfo) -> str:
        partner = SLOT_VI[PARTNER_SLOT[anchor.slot]]
        if request.budget_max is None:
            return f"Chưa có {partner} còn hàng và thử đồ được để phối với {anchor.product_name}."
        return (
            f"Không có {partner} nào để set cùng {anchor.product_name} "
            f"({vnd(anchor.effective_price)}) không quá {vnd(request.budget_max)}. "
            "Đề nghị khách nới ngân sách hoặc đổi món."
        )

    async def _new_first(
        self, conversation_id: UUID, anchor: VariantInfo, candidates: list[_Candidate]
    ) -> list[_Candidate]:
        """Partners already proposed for this anchor come last (swapping an item, UC31 5)."""
        async with self._uow_factory() as uow:
            earlier = await OutfitSuggestionRepository(uow.session).list_for_anchor(
                conversation_id, anchor.variant_id
            )
            shown = {i["variant_id"] for s in earlier for o in s.sets for i in o["items"]}
        fresh = [c for c in candidates if str(c.info.variant_id) not in shown]
        # With enough new ones the old are dropped, so the model cannot just repeat itself.
        if len(fresh) >= MAX_SETS:
            return fresh
        return fresh + [c for c in candidates if str(c.info.variant_id) in shown]

    # ------------------------------------------------------------------ the model's choice

    async def _pick(
        self, request: OutfitRequest, anchor: _Candidate, candidates: list[_Candidate]
    ) -> list[tuple[_Candidate, str]]:
        shortlist = candidates[:ENOUGH_CANDIDATES]
        try:
            answer = await self._ask(request, anchor, shortlist)
            picks = _valid_picks(answer, shortlist)
        except Exception as exc:  # the sets are valid without the model: fall back to the search
            logger.warning("Outfit model skipped: %s: %s", type(exc).__name__, exc)
            picks = []
        return picks or [(c, DEFAULT_REASON) for c in shortlist[:MAX_SETS]]

    async def _ask(
        self, request: OutfitRequest, anchor: _Candidate, shortlist: list[_Candidate]
    ) -> str:
        items = "\n".join(f"{n}. {_describe(c)}" for n, c in enumerate(shortlist, start=1))
        question = (
            f"<items>\nChosen: {_describe(anchor)}\n{items}\n</items>\n"
            f"Occasion: {request.occasion or 'not given'}"
        )
        model = self._llm.chat_model("outfit")
        response = await asyncio.wait_for(
            model.ainvoke([SystemMessage(self._prompt), HumanMessage(question)]),
            timeout=self._timeout_s,
        )
        usage = response.usage_metadata
        if self._costs is not None and usage:
            await self._costs.record_tokens(
                Feature.CHAT,
                self._llm.model_id("outfit"),
                usage["input_tokens"],
                usage["output_tokens"],
                CostRef(conversation_id=request.conversation_id),
            )
        return response.text

    # ------------------------------------------------------------------ save and redraw

    async def _save(
        self,
        request: OutfitRequest,
        anchor: _Candidate,
        picks: list[tuple[_Candidate, str]],
    ) -> OutfitResult:
        sets: list[OutfitSet] = []
        for candidate, reason in picks:
            pair = sorted([anchor, candidate], key=lambda c: c.info.slot != TOP)  # top first
            try:
                self._rule.validate([c.info for c in pair])
            except SetRuleViolation as exc:
                logger.warning("Dropped an invalid set: %s", exc.detail)
                continue
            items = [_item(c) for c in pair]
            sets.append(OutfitSet(index=len(sets), reason=reason, items=items))
        if not sets:
            return OutfitResult(self._unmet(request, anchor.info))
        outfit_id = uuid4()
        async with self._uow_factory() as uow:
            await OutfitSuggestionRepository(uow.session).add(
                OutfitSuggestion(
                    id=outfit_id,
                    conversation_id=request.conversation_id,
                    anchor_variant_id=anchor.info.variant_id,
                    sets=[s.model_dump(mode="json") for s in sets],
                )
            )
            await uow.commit()
        card = OutfitCard(outfit_id=outfit_id, sets=sets)
        return OutfitResult("\n".join(_summary(s) for s in sets), card)

    async def get(self, id: UUID, actor: ChatActor) -> OutfitSuggestionOut:
        """The saved sets with price and stock read again (B5 4-1)."""
        async with self._uow_factory() as uow:
            saved = await OutfitSuggestionRepository(uow.session).get(id)
            conversation = saved and await ConversationRepository(uow.session).get(
                saved.conversation_id
            )
            if not conversation or not actor.owns(
                user_id=conversation.user_id, guest_session_id=conversation.guest_session_id
            ):
                raise AppError("NOT_FOUND", "Outfit not found")  # never reveal existence
            assert saved is not None
            conversation_id, anchor = saved.conversation_id, saved.anchor_variant_id
            sets = [OutfitSet.model_validate(s) for s in saved.sets]
        ids = list(dict.fromkeys(str(i.variant_id) for s in sets for i in s.items))
        current = {info.variant_id: info for info in await self._variants(ids)}
        for outfit in sets:
            outfit.items = [_refresh(item, current.get(item.variant_id)) for item in outfit.items]
        return OutfitSuggestionOut(
            id=id, conversation_id=conversation_id, anchor_variant_id=anchor, sets=sets
        )


def _describe(candidate: _Candidate) -> str:
    info, product = candidate.info, candidate.product
    name = product.get("name_vi") or info.product_name
    material = f", {product['material']}" if product.get("material") else ""
    description = (product.get("description") or "")[:120].replace("<", "&lt;")
    return f"{info.product_name} ({name}), màu {info.color}{material}. {description}"


def _valid_picks(answer: str, shortlist: list[_Candidate]) -> list[tuple[_Candidate, str]]:
    """Only numbers from the list, each once; unusable reasons are replaced."""
    match = re.search(r"\{.*\}", answer, re.DOTALL)
    if match is None:
        raise ValueError("outfit answer is not JSON")
    picks: dict[int, str] = {}
    for entry in json.loads(match.group(0)).get("sets", []):
        number = entry.get("candidate")
        if type(number) is int and 1 <= number <= len(shortlist) and number not in picks:
            picks[number] = _clean_reason(entry.get("reason"))
    return [(shortlist[n - 1], reason) for n, reason in list(picks.items())[:MAX_SETS]]


def _clean_reason(reason: Any) -> str:
    if not isinstance(reason, str) or not reason.strip():
        return DEFAULT_REASON
    reason = reason.strip()
    # Prices belong on the card, read from core: a price written by the model is never shown.
    if len(reason) > MAX_REASON_CHARS or normalise_amounts(reason):
        return DEFAULT_REASON
    return reason


def _item(candidate: _Candidate) -> OutfitItem:
    info = candidate.info
    return OutfitItem(
        variant_id=info.variant_id,
        product_slug=candidate.product["slug"],
        name=info.product_name,
        color=info.color,
        price=info.effective_price,
        image_url=info.tryon_image_url or "",
        in_stock=info.in_stock,
        try_on_enabled=info.try_on_enabled,
    )


def _refresh(item: OutfitItem, info: VariantInfo | None) -> OutfitItem:
    if info is None:  # the variant is gone from core
        return item.model_copy(update={"in_stock": False, "try_on_enabled": False})
    return item.model_copy(
        update={
            "price": info.effective_price,
            "in_stock": info.in_stock and info.published,
            "try_on_enabled": info.can_try_on,
        }
    )


def _summary(outfit: OutfitSet) -> str:
    items = " + ".join(
        f"{i.name} (slug: {i.product_slug}, màu {i.color}) {vnd(i.price)}" for i in outfit.items
    )
    total = sum(i.price for i in outfit.items)
    return f"Set {outfit.index + 1}: {items}; tổng {vnd(total)}."

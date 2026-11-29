"""FakeCoreApiClient.internal(): index-documents endpoints of ADR 0004, served from the fixtures."""

from __future__ import annotations

import pytest

from ai_service.core.errors import AppError
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.catalog_data import FAQ_COUNT, PRODUCT_COUNT, faq_id, product_id

BASE = "/internal/v1/index-documents"
DRESS_ID = product_id("lily-mini-dress")
BLAZER_ID = product_id("ingrid-blazer")
RETURNS_FAQ_ID = faq_id(active=True, kind="POLICY")
INACTIVE_FAQ_ID = faq_id(active=False, kind="FAQ")
MISSING_ID = "99999999-0000-4000-8000-000000000000"


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


async def test_product_index_document(core: FakeCoreApiClient) -> None:
    doc = await core.internal(f"{BASE}/PRODUCT/{DRESS_ID}", {})
    assert doc["source_type"] == "PRODUCT"
    assert doc["id"] == DRESS_ID
    assert doc["visible"] is True
    assert doc["name"] == "Lily Mini Dress"
    assert doc["category"] == "Đầm & váy liền"  # the name, it goes into the embedding text
    assert doc["colors"] == ["Kem"]  # distinct variant colors, first-seen order
    assert set(doc) == {
        "source_type", "id", "visible", "name", "name_vi", "category", "material", "description",
        "colors",
    }  # fmt: skip
    assert "price" not in doc  # B4: no price or stock in the index


async def test_hidden_product_is_returned_with_visible_false(core: FakeCoreApiClient) -> None:
    doc = await core.internal(f"{BASE}/PRODUCT/{BLAZER_ID}", {})
    assert doc["visible"] is False


async def test_faq_index_document(core: FakeCoreApiClient) -> None:
    doc = await core.internal(f"{BASE}/FAQ/{RETURNS_FAQ_ID}", {})
    assert doc["source_type"] == "FAQ"
    assert doc["kind"] == "POLICY"
    assert doc["visible"] is True
    assert doc["question"] and doc["answer"]
    inactive = await core.internal(f"{BASE}/FAQ/{INACTIVE_FAQ_ID}", {})
    assert inactive["visible"] is False


@pytest.mark.parametrize("source_type", ["PRODUCT", "FAQ"])
async def test_unknown_id_is_not_found(core: FakeCoreApiClient, source_type: str) -> None:
    with pytest.raises(AppError) as exc:
        await core.internal(f"{BASE}/{source_type}/{MISSING_ID}", {})
    assert exc.value.code == "NOT_FOUND"


async def test_list_ids_includes_hidden_documents(core: FakeCoreApiClient) -> None:
    products = await core.internal(f"{BASE}/PRODUCT", {})
    faqs = await core.internal(f"{BASE}/FAQ", {})
    assert len(products["ids"]) == PRODUCT_COUNT and BLAZER_ID in products["ids"]
    assert len(faqs["ids"]) == FAQ_COUNT and INACTIVE_FAQ_ID in faqs["ids"]


@pytest.mark.parametrize("path", [f"{BASE}/product/{DRESS_ID}", f"{BASE}/OTHER", "/variants"])
async def test_other_internal_paths_are_not_implemented(core: FakeCoreApiClient, path) -> None:
    with pytest.raises(NotImplementedError, match="internal"):
        await core.internal(path, {})

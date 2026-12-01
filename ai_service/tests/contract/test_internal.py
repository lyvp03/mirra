"""CON-04..CON-06: the internal API (B5 4-2; ADR 0004, ADR 0017). Who may call it is core's own
test."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.domain.outfit import VariantInfo
from ai_service.domain.search import SourceType, build_content
from tests.catalog_data import faq_id, product_id, variant_id
from tests.contract import comparable
from tests.contract.comparable import (
    FAQ_IDS,
    PRODUCT_IDS,
    VARIANT_IDS,
    product_of,
    refusal,
)

pytestmark = pytest.mark.contract

VARIANTS = "/internal/v1/variants"
DOCUMENTS = "/internal/v1/index-documents"
BATCH = 30  # ids per call

HIDDEN = product_id("ingrid-blazer")
TOP_S = variant_id("grace-top", "Trắng", "S")
BAG = variant_id("birdie-bag", "Hồng", "Freesize")
SOLD_OUT = variant_id("fleur-top", "Kem", "L")


async def variants(core: CoreApiClient, ids: list[str]) -> list[dict[str, Any]]:
    body = await core.internal(VARIANTS, {"ids": ",".join(ids)})
    assert set(body) == {"items"}
    return [comparable.variant(item) for item in body["items"]]


# --------------------------------------------------------------------------- CON-04


def typed(value: Any) -> Any:
    """With the type of every value: `True == 1` would otherwise pass."""
    if isinstance(value, dict):
        return {key: typed(item) for key, item in value.items()}
    if isinstance(value, list):
        return [typed(item) for item in value]
    return type(value).__name__, value


async def test_con04_all_settings_with_their_types_and_defaults(core, reference) -> None:
    answer = await core.internal("/internal/v1/settings", {})
    expected = await reference.internal("/internal/v1/settings", {})

    assert set(answer) == {"settings"}
    assert sorted(answer["settings"]) == sorted(expected["settings"])
    assert typed(answer["settings"]) == typed(expected["settings"])


# --------------------------------------------------------------------------- CON-05


async def test_con05_every_variant_of_the_fixtures(core, reference) -> None:
    for start in range(0, len(VARIANT_IDS), BATCH):
        ids = VARIANT_IDS[start : start + BATCH]
        found = await variants(core, ids)

        assert found == await variants(reference, ids)
        assert [item["variant_id"] for item in found] == ids


async def test_con05_the_adapter_reads_them(core) -> None:
    body = await core.internal(VARIANTS, {"ids": f"{TOP_S},{BAG}"})
    top, bag = (VariantInfo.from_core(item) for item in body["items"])

    assert top.can_try_on and top.slot == "TOP"
    assert not bag.can_try_on and bag.tryon_image_url is None


async def test_con05_request_order_each_once_and_unknown_ones_left_out(core) -> None:
    found = await variants(core, [BAG, str(uuid4()), TOP_S, BAG])

    assert [item["variant_id"] for item in found] == [BAG, TOP_S]


async def test_con05_what_cannot_be_bought_is_marked(core) -> None:
    blazer = next(i for i in VARIANT_IDS if product_of(i) == HIDDEN)
    blouse = next(i for i in VARIANT_IDS if product_of(i) == product_id("ophelia-blouse"))

    hidden, no_try_on, sold_out = await variants(core, [blazer, blouse, SOLD_OUT])

    assert hidden["published"] is False
    assert no_try_on["try_on_enabled"] is False and no_try_on["published"] is True
    assert sold_out["in_stock"] is False


@pytest.mark.parametrize(
    "ids",
    ["not-a-uuid", f"{TOP_S},123", ",".join(str(uuid4()) for _ in range(BATCH + 1))],
    ids=["not-a-uuid", "one-bad-among-good", "31-ids"],
)
async def test_con05_bad_ids_are_refused(core, ids: str) -> None:
    assert await refusal(core, VARIANTS, {"ids": ids}) == "VALIDATION_ERROR"


# --------------------------------------------------------------------------- CON-06


@pytest.mark.parametrize(
    ("source_type", "fixture_ids"),
    [("PRODUCT", PRODUCT_IDS), ("FAQ", FAQ_IDS)],
    ids=["product", "faq"],
)
async def test_con06_listed_ids_include_the_invisible_ones(core, source_type, fixture_ids) -> None:
    body = await core.internal(f"{DOCUMENTS}/{source_type}", {})

    assert set(body) == {"ids"}
    assert set(fixture_ids) <= set(body["ids"])
    assert len(set(body["ids"])) == len(body["ids"])


@pytest.mark.parametrize(
    ("source_type", "fixture_ids"),
    [("PRODUCT", PRODUCT_IDS), ("FAQ", FAQ_IDS)],
    ids=["product", "faq"],
)
async def test_con06_documents(core, reference, source_type, fixture_ids) -> None:
    for doc_id in fixture_ids:
        path = f"{DOCUMENTS}/{source_type}/{doc_id}"
        answer = await core.internal(path, {})
        expected = await reference.internal(path, {})

        assert comparable.index_document(answer) == comparable.index_document(expected)
        assert build_content(SourceType(source_type), answer)  # what ai embeds


async def test_con06_hidden_and_inactive_documents_say_so(core) -> None:
    blazer = await core.internal(f"{DOCUMENTS}/PRODUCT/{HIDDEN}", {})
    switched_off = await core.internal(f"{DOCUMENTS}/FAQ/{faq_id(active=False, kind='FAQ')}", {})

    assert blazer["visible"] is False and switched_off["visible"] is False


@pytest.mark.parametrize("source_type", ["PRODUCT", "FAQ"])
async def test_con06_a_deleted_document_is_not_found(core, source_type: str) -> None:
    assert await refusal(core, f"{DOCUMENTS}/{source_type}/{uuid4()}", {}) == "NOT_FOUND"

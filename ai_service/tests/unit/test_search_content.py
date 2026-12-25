"""KN-01, KN-02: the text ai embeds for a product / FAQ (docs/plans/knowledge.md section 6), and
KN-33: the part of it that says what the product is."""

from __future__ import annotations

import pytest

from ai_service.domain.search import SourceType, build_content, product_lead

PRODUCT = {
    "source_type": "PRODUCT",
    "id": "0b9a3c1e-1f2a-4c5d-8e7f-000000000001",
    "visible": True,
    "name": "Lily Mini Dress",
    "name_vi": "Đầm mini Lily",
    "category": "dam",
    "material": "cotton",
    "description": "Đầm dáng ngắn, cổ vuông.",
    "colors": ["Đen", "Trắng"],
}


def test_kn01_product_content_with_all_fields() -> None:
    assert build_content(SourceType.PRODUCT, PRODUCT) == (
        "Lily Mini Dress / Đầm mini Lily\n"
        "Danh mục: dam\n"
        "Chất liệu: cotton\n"
        "Màu: Đen, Trắng\n"
        "Đầm dáng ngắn, cổ vuông."
    )


def test_kn01_product_content_omits_missing_optional_fields() -> None:
    doc = {**PRODUCT, "name_vi": None, "material": None, "colors": [], "description": ""}
    assert build_content(SourceType.PRODUCT, doc) == "Lily Mini Dress\nDanh mục: dam"


def test_kn02_faq_content() -> None:
    doc = {
        "source_type": "FAQ",
        "id": "1f0a7d2e-0000-4000-8000-00000000f001",
        "visible": True,
        "kind": "POLICY",
        "question": "Chính sách đổi trả?",
        "answer": "Đổi trong 7 ngày.",
    }
    assert build_content(SourceType.FAQ, doc) == "[POLICY] Chính sách đổi trả?\nĐổi trong 7 ngày."


@pytest.mark.parametrize(
    ("changes", "lead"),
    [
        ({}, "Lily Mini Dress / Đầm mini Lily. Đầm dáng ngắn, cổ vuông"),
        (
            # The later sentences are about other garments.
            {"description": "Đầm lụa hai dây. Phối cùng áo khoác tay dài."},
            "Lily Mini Dress / Đầm mini Lily. Đầm lụa hai dây",
        ),
        (
            {"description": "Đầm lụa hai dây\nPhối cùng áo khoác tay dài."},
            "Lily Mini Dress / Đầm mini Lily. Đầm lụa hai dây",
        ),
        (
            {"name_vi": None, "material": None, "colors": [], "description": ""},
            "Lily Mini Dress. ",
        ),
    ],
)
def test_kn33_product_lead_is_the_names_and_the_first_sentence(changes: dict, lead: str) -> None:
    assert product_lead(build_content(SourceType.PRODUCT, {**PRODUCT, **changes})) == lead


def test_kn33_product_lead_of_a_product_that_is_not_indexed() -> None:
    assert product_lead("") == ". "

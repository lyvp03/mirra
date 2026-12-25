"""GK-01..GK-04: what a garment is, read from the shop's Vietnamese text, so the webcam can name
both garments of a set (domain.webcam, ADR 0040 notes of 2026-12-25)."""

from __future__ import annotations

import importlib.util
import json
import unicodedata
import zipfile
from types import ModuleType

import pytest

from ai_service.domain.outfit import BOTTOM, TOP
from ai_service.domain.search import SourceType, build_content, product_lead
from ai_service.domain.webcam import GARMENT_KINDS, garment_kind
from tests.conftest import REPO_ROOT

SEED_ZIP = REPO_ROOT / "ai_service" / "data" / "seed" / "mirra-data.zip"

# Every top and every pair of bottoms the shop sells, checked against its picture on 2026-12-25.
SHOP = {
    "long-sleeved top": """fleur-top maisie-top margaux-shirt ophelia-blouse riley-polo
        rosalind-blouse""",
    "short-sleeved top": """amelie-shirt amelie-top bonnie-top cherie-top eloise-top
        georgie-cardigan hazel-polo jess-tee kiki-polo lulu-tee mimi-tee molly-top sloane-polo
        willow-top""",
    "sleeveless top": """audrey-vest blair-vest claire-top dolly-top elise-top genevieve-vest
        grace-top helena-vest margot-vest nadia-top odette-vest penny-top perla-top seraphina-top
        tori-top""",
    "bare-shouldered top": """anouk-top azalea-top bianca-top clementine-top colette-top daisy-top
        honey-top isadora-top luna-top marisol-top nora-top peony-top quinn-top rosie-top
        valentina-top""",
    "halter-neck top": """aurelia-top estelle-top harper-top juliette-top layla-top livia-top
        sunny-top tilly-top vera-vest viola-top vivienne-top""",
    "off-the-shoulder top": "bella-top sabine-vest",
    "off-the-shoulder long-sleeved top": "camille-top",
    "shorts": """amelie-shorts blair-shorts camille-shorts chloe-shorts maisie-shorts sunny-shorts
        tilly-shorts""",
    "long trousers": """aurelia-pants beatrice-pants diane-pants frankie-jeans hailey-pants
        harper-pants nora-pants quinn-pants seraphina-pants stevie-jeans valentina-pants""",
    "mini skirt": """bella-skirt daisy-skirt genevieve-skirt honey-skirt ines-skirt millie-skirt
        molly-skirt odette-skirt penny-skirt peony-skirt poppy-skirt serena-skirt sloane-skirt
        wren-skirt""",
    "midi skirt": "delphine-skirt joan-skirt juliette-skirt monica-skirt tessa-skirt willow-skirt",
    "maxi skirt": "eloise-skirt florence-skirt marisol-skirt scarlett-skirt stella-skirt",
}


def shop_texts() -> dict[str, tuple[str, str]]:
    """Per slug of the shop's catalogue, the slot and the text the search index holds."""
    with zipfile.ZipFile(SEED_ZIP) as archive:
        products = json.loads(archive.read("mirra-data/catalog.json"))["products"]
        categories = json.loads(archive.read("mirra-data/categories.json"))["categories"]
    by_slug = {category["slug"]: category for category in categories}
    texts = {}
    for product in products:
        category = by_slug[product["category_slug"]]
        colours = list(dict.fromkeys(variant["color"] for variant in product["variants"]))
        document = {**product, "category": category["name"], "colors": colours}
        texts[product["slug"]] = (
            category["slot"],
            build_content(SourceType.PRODUCT, document),
        )
    return texts


def test_gk01_every_top_and_bottoms_of_the_shop_is_named() -> None:
    kinds: dict[str | None, set[str]] = {}
    for slug, (slot, content) in shop_texts().items():
        if slot in GARMENT_KINDS:
            kinds.setdefault(garment_kind(slot, product_lead(content)), set()).add(slug)
    assert kinds == {kind: set(slugs.split()) for kind, slugs in SHOP.items()}


@pytest.mark.parametrize(
    ("slot", "text", "kind"),
    [
        (TOP, "Áo Lệch Vai Tay Dài", "long-sleeved top"),  # one bare shoulder, no bare arms
        (TOP, "Áo Trễ Vai Dài Tay", "off-the-shoulder long-sleeved top"),
        (TOP, "Áo Thun Tay Dài", "long-sleeved top"),
        (TOP, "Áo Corset Hai Dây Cúp Ngực", "bare-shouldered top"),  # a strap or none: the same
        (TOP, "Áo Kiểu Cổ Nơ", None),
        (BOTTOM, "Quần Giả Váy Ngắn", "mini skirt"),
        (BOTTOM, "Chân Váy Lụa", "skirt"),
        (BOTTOM, "Chân Váy Phong Cách Minimalist", "skirt"),  # not "mini"
        (BOTTOM, "Quần Lửng Kaki", None),  # neither shorts nor long trousers
        (BOTTOM, "", None),  # a product the search index does not hold
        ("ONE_PIECE", "Đầm Trễ Vai", None),
    ],
)
def test_gk02_names_the_shop_does_not_have_yet(slot: str, text: str, kind: str | None) -> None:
    assert garment_kind(slot, text) == kind


def test_gk03_either_way_of_storing_vietnamese_accents_reads_the_same() -> None:
    assert garment_kind(TOP, unicodedata.normalize("NFD", "ÁO TRỄ VAI")) == "off-the-shoulder top"


def tryon_gpu_prompts() -> ModuleType:
    path = REPO_ROOT / "tryon_gpu" / "src" / "tryon_gpu" / "prompts.py"
    spec = importlib.util.spec_from_file_location("tryon_gpu_prompts", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_gk04_the_gpu_has_a_prompt_for_every_name() -> None:
    """A name only one side knows would quietly bring back the general prompt of a set."""
    prompts = tryon_gpu_prompts()
    assert set(GARMENT_KINDS[TOP]) == set(prompts.TOPS)
    assert set(GARMENT_KINDS[BOTTOM]) == set(prompts.BOTTOMS)

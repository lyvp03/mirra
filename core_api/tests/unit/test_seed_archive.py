"""CAT-03: the seed archive is read and checked as a whole before anything is written."""

from __future__ import annotations

import json

import pytest
from tests.seed_archives import REAL_SEED, Data, webp, write_archive

from core_api.adapters.seed_archive import SeedArchive, SeedError
from core_api.domain.seed import newest_first, seed_id
from core_api.workers.app import main


def read(tmp_path, change=None):
    return SeedArchive(write_archive(tmp_path / "seed.zip", change)).read()


def test_cat03_a_catalog_is_read(tmp_path) -> None:
    catalog = read(tmp_path)

    assert [c.slug for c in catalog.categories] == ["ao-thun-croptop", "chan-vay"]  # sort_order
    top, skirt = catalog.products
    assert (top.price, top.sale_price) == (400_000, 300_000)  # ADR 0003 decision 8
    assert (skirt.price, skirt.sale_price, skirt.size_chart) == (350_000, None, None)
    chart = catalog.size_charts[0]
    assert chart.measurements == {
        "measures": ["bust"],
        "rows": [{"size": "S", "bust": "82-85", "weight_kg": "40-47"}],
    }


def test_cat03_each_distinct_photo_is_stored_once(tmp_path) -> None:
    catalog = read(tmp_path)
    top, skirt = catalog.products

    # The primary photo of a colour comes first; the shared photo has one key.
    assert [(i.color, i.object_key) for i in top.images] == [
        ("Kem", "daisy-top/kem-1.webp"),
        ("Kem", "daisy-top/kem-2.webp"),
        ("Đen", "daisy-top/den-1.webp"),
    ]
    assert [i.object_key for i in skirt.images] == ["daisy-top/kem-1.webp"]
    assert sorted(catalog.photos) == [
        "daisy-top/den-1.webp",
        "daisy-top/kem-1.webp",
        "daisy-top/kem-2.webp",
    ]


def test_cat03_newest_mixes_the_categories(tmp_path) -> None:
    def more_tops(data: Data) -> None:
        extra = dict(data["products"][0], slug="rosie-top", images=[], variants=[])
        extra["variants"] = [dict(data["products"][0]["variants"][0], sku="ROSIE")]
        extra["images"] = [data["products"][0]["images"][1]]
        data["products"].insert(1, extra)

    catalog = read(tmp_path, more_tops)

    ordered = [p.slug for p in newest_first(catalog)]
    assert ordered == ["daisy-top", "daisy-skirt", "rosie-top"]


def product(data: Data) -> Data:
    return data["products"][0]


BROKEN = {
    "free": lambda d: product(d).update(price_vnd=0),
    "price as text": lambda d: product(d).update(price_vnd="300000"),
    "compare-at below price": lambda d: product(d).update(compare_at_price_vnd=200_000),
    "unknown category": lambda d: product(d).update(category_slug="mu"),
    "unknown size chart": lambda d: product(d).update(size_chart_key="mu"),
    "repeated slug": lambda d: d["products"][1].update(slug="daisy-top"),
    "bad slug": lambda d: product(d).update(slug="Daisy Top"),
    "repeated sku": lambda d: d["products"][1]["variants"][0].update(sku="TOP-0-S"),
    "colour and size twice": lambda d: product(d)["variants"][1].update(size="S"),
    "colour code": lambda d: product(d)["variants"][0].update(color_hex="#FFFFFF"),
    "long size": lambda d: product(d)["variants"][0].update(size="X" * 11),
    "negative stock": lambda d: product(d)["variants"][0].update(stock=-1),
    "no variant": lambda d: product(d).update(variants=[]),
    "no image": lambda d: product(d).update(images=[]),
    "missing file": lambda d: d["files"].pop("images/daisy-top/den-1.webp"),
    "not a webp": lambda d: d["files"].update({"images/daisy-top/den-1.webp": b"GIF89a"}),
    "huge photo": lambda d: d["files"].update(
        {"images/daisy-top/den-1.webp": webp("x" * 6_000_000)}
    ),
    "colour without variant": lambda d: product(d)["images"][0].update(color="Xanh"),
    "path outside": lambda d: product(d)["images"][0].update(file="../secret.webp"),
    "unknown slot": lambda d: d["categories"][0].update(slot="HAT"),
    "one photo twice": lambda d: product(d)["images"].append(product(d)["images"][0]),
    "two copies of a photo": lambda d: d["files"].update(
        {"images/daisy-top/kem-2.webp": webp("set")}
    ),
    "nul in a text": lambda d: product(d).update(description="a\x00b"),
    "nul in a measure": lambda d: d["size_charts"][0]["rows"][0].update(bust="\x00"),
    "category without weight": lambda d: d["categories"][0].update(slug="mu"),
}


@pytest.mark.parametrize("change", BROKEN.values(), ids=BROKEN.keys())
def test_cat03_a_broken_archive_is_refused(tmp_path, change) -> None:
    with pytest.raises(SeedError):
        read(tmp_path, change)


def test_cat03_a_missing_or_foreign_file_is_refused(tmp_path) -> None:
    with pytest.raises(SeedError):
        SeedArchive(tmp_path / "none.zip").read()
    (tmp_path / "text.zip").write_text("not a zip", encoding="utf-8")
    with pytest.raises(SeedError):
        SeedArchive(tmp_path / "text.zip").read()


def test_cat03_the_real_archive_has_the_counts_of_the_plan() -> None:
    catalog = SeedArchive(REAL_SEED).read()
    products = catalog.products

    assert (len(catalog.categories), len(catalog.size_charts), len(products)) == (10, 3, 193)
    assert sum(len(p.variants) for p in products) == 1008
    assert (sum(len(p.images) for p in products), len(catalog.photos)) == (339, 264)
    assert sum(p.sale_price is not None for p in products) == 50
    assert sum(v.stock for p in products for v in p.variants) == 15_007


def test_cat03_ids_match_the_fake_core() -> None:
    # The namespace of scripts/build_fixtures.py; this id is in ai_service's fixtures.
    assert str(seed_id("product", "fleur-top")) == "c3fe129f-ffe4-5b63-a725-91bd7dec8862"


def test_cat03_the_seed_command_stops_at_a_bad_archive(tmp_path, caplog) -> None:
    assert main(["seed", "--zip", str(tmp_path / "none.zip")]) == 2


def test_aoc03_faqs_are_read_with_the_shipping_rules_of_b5(tmp_path) -> None:
    catalog = read(tmp_path)

    policy, question = catalog.faqs
    assert (policy.key, policy.kind, policy.question) == (
        "giao-hang",
        "POLICY",
        "Chính sách giao hàng",
    )
    assert (question.key, question.kind) == ("faq-ship", "FAQ")
    for text in (policy.answer, question.answer):
        assert "18.000đ" in text and "799.000đ" in text and "500.000đ" not in text
    assert policy.answer.endswith("Giao 2-4 ngày.")


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["faq"]["faqs"][0].update(answer="Phí 35.000đ."),
        lambda d: d["faq"]["faqs"][0].update(answer=d["faq"]["faqs"][0]["answer"] * 2),
        lambda d: d["faq"]["faqs"][0].update(question=""),
        lambda d: d["faq"]["faqs"][0].update(question="q" * 301),
        lambda d: d["faq"]["faqs"][0].update(id="giao-hang"),
    ],
    ids=["sentence gone", "sentence twice", "no question", "long question", "repeated key"],
)
def test_aoc03_a_changed_faq_file_stops_the_seed(tmp_path, change) -> None:
    with pytest.raises(SeedError):
        read(tmp_path, change)


def test_aoc03_the_real_faqs_equal_the_fake_cores(tmp_path) -> None:
    catalog = SeedArchive(REAL_SEED).read()
    fixtures = REAL_SEED.parents[2] / "src" / "ai_service" / "eval" / "fixtures" / "faqs.json"
    fake = json.loads(fixtures.read_text(encoding="utf-8"))["faqs"]

    assert len(catalog.faqs) == 20
    assert [(str(seed_id("faq", f.key)), f.kind, f.question, f.answer) for f in catalog.faqs] == [
        (f["id"], f["kind"], f["question"], f["answer"]) for f in fake
    ]

"""SeedArchive: reads mirra-data.zip in memory, extracts nothing, and refuses the whole file
if any part of it could not be stored (plan C2 section 2).
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from core_api.domain.catalog import DEFAULT_WEIGHT_GRAM, Slot
from core_api.domain.events import FaqKind
from core_api.domain.seed import (
    SeedCatalog,
    SeedCategory,
    SeedFaq,
    SeedImage,
    SeedProduct,
    SeedSizeChart,
    SeedVariant,
    correct_shipping,
)

ROOT = "mirra-data/"
MAX_MEMBER_BYTES = 5 * 1024 * 1024  # B5 1-2 limit for a photo; the JSON files are far smaller


class SeedError(ValueError):
    pass


def _text(max_length: int) -> Any:
    return Annotated[str, StringConstraints(min_length=1, max_length=max_length)]


Slug = Annotated[str, StringConstraints(max_length=120, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
Amount = Annotated[int, Field(strict=True, gt=0, lt=2_000_000_000)]
ImageFile = Annotated[
    str, StringConstraints(max_length=255, pattern=r"^images/[a-z0-9-]+/[a-z0-9-]+\.webp$")
]


class _Category(BaseModel):
    slug: Slug
    name: _text(100)
    slot: Slot
    sort_order: int


class _SizeChart(BaseModel):
    key: _text(50)
    name: _text(100)
    measures: list[str]
    rows: list[dict[str, str]]


class _Variant(BaseModel):
    sku: _text(50)
    color: _text(50)
    color_hex: Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")] | None
    size: _text(10)
    stock: Annotated[int, Field(strict=True, ge=0, lt=1_000_000)]


class _Image(BaseModel):
    file: ImageFile
    color: _text(50) | None
    is_primary: bool = False


class _Product(BaseModel):
    slug: Slug
    name: _text(200)
    name_vi: _text(200) | None
    category_slug: Slug
    size_chart_key: str | None
    description: _text(10_000)
    material: _text(200) | None
    price_vnd: Amount
    compare_at_price_vnd: Amount | None
    variants: Annotated[list[_Variant], Field(min_length=1)]
    images: Annotated[list[_Image], Field(min_length=1)]


class _Policy(BaseModel):
    slug: _text(50)
    title: _text(300)
    content: _text(5000)


class _Question(BaseModel):
    id: _text(50)
    question: _text(300)
    answer: _text(5000)


class _Faq(BaseModel):
    policy_docs: list[_Policy]
    faqs: list[_Question]


class _Categories(BaseModel):
    categories: list[_Category]


class _SizeCharts(BaseModel):
    size_charts: list[_SizeChart]


class _Catalog(BaseModel):
    products: list[_Product]


class SeedArchive:
    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> SeedCatalog:
        try:
            with zipfile.ZipFile(self._path) as archive:
                return _read(archive)
        except (OSError, zipfile.BadZipFile) as exc:
            raise SeedError(f"Cannot read {self._path}: {exc}") from exc


def _read(archive: zipfile.ZipFile) -> SeedCatalog:
    categories = _json(archive, "categories.json", _Categories).categories
    charts = _json(archive, "size_charts.json", _SizeCharts).size_charts
    products = _json(archive, "catalog.json", _Catalog).products
    _check_references(categories, charts, products)
    keys, photos = _photos(archive, (i.file for p in products for i in p.images))
    for product in products:
        _unique(f"photo of {product.slug}", (keys[i.file] for i in product.images))
    faqs = _faqs(_json(archive, "faq.json", _Faq))
    return SeedCatalog(
        categories=tuple(
            SeedCategory(c.slug, c.name, c.slot)
            for c in sorted(categories, key=lambda c: c.sort_order)
        ),
        size_charts=tuple(
            SeedSizeChart(c.key, c.name, {"measures": c.measures, "rows": c.rows}) for c in charts
        ),
        products=tuple(_product(p, keys) for p in products),
        photos=photos,
        faqs=faqs,
    )


def _faqs(raw: _Faq) -> tuple[SeedFaq, ...]:
    faqs = [SeedFaq(p.slug, FaqKind.POLICY, p.title, p.content) for p in raw.policy_docs]
    faqs += [SeedFaq(q.id, FaqKind.FAQ, q.question, q.answer) for q in raw.faqs]
    _unique("FAQ", (faq.key for faq in faqs))
    try:
        return tuple(correct_shipping(faqs))
    except ValueError as exc:
        raise SeedError(f"faq.json: {exc}") from exc


def _member(archive: zipfile.ZipFile, name: str) -> bytes:
    try:
        info = archive.getinfo(ROOT + name)
    except KeyError as exc:
        raise SeedError(f"{name} is not in the archive") from exc
    # The size the archive states may be false: read no more than the limit either way.
    with archive.open(info) as member:
        content = member.read(MAX_MEMBER_BYTES + 1)
    if len(content) > MAX_MEMBER_BYTES:
        raise SeedError(f"{name} is larger than {MAX_MEMBER_BYTES} bytes")
    return content


def _json[M: BaseModel](archive: zipfile.ZipFile, name: str, model: type[M]) -> M:
    try:
        data = json.loads(_member(archive, name))
        if _has_nul(data):
            raise SeedError(f"{name} holds a NUL character, which the database cannot store")
        return model.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise SeedError(f"{name}: {where}: {first['msg']}") from exc
    except SeedError:
        raise
    except (ValueError, UnicodeDecodeError) as exc:
        raise SeedError(f"{name} is not JSON: {exc}") from exc


def _has_nul(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_has_nul(part) for pair in value.items() for part in pair)
    return isinstance(value, list) and any(_has_nul(part) for part in value)


def _unique(what: str, values: Iterable[object]) -> None:
    repeated = [value for value, count in Counter(values).items() if count > 1]
    if repeated:
        raise SeedError(f"Repeated {what}: {repeated[0]}")


def _check_references(
    categories: list[_Category], charts: list[_SizeChart], products: list[_Product]
) -> None:
    _unique("category", (c.slug for c in categories))
    _unique("size chart", (c.key for c in charts))
    _unique("size chart name", (c.name for c in charts))
    _unique("product", (p.slug for p in products))
    _unique("SKU", (v.sku for p in products for v in p.variants))
    for category in categories:
        if category.slug not in DEFAULT_WEIGHT_GRAM:
            raise SeedError(f"No default weight for category {category.slug}")
    slugs = {c.slug for c in categories}
    keys = {c.key for c in charts}
    for product in products:
        _check_product(product, slugs, keys)


def _check_product(product: _Product, categories: set[str], charts: set[str]) -> None:
    name = product.slug
    if product.category_slug not in categories:
        raise SeedError(f"{name}: unknown category {product.category_slug}")
    if product.size_chart_key is not None and product.size_chart_key not in charts:
        raise SeedError(f"{name}: unknown size chart {product.size_chart_key}")
    compare_at = product.compare_at_price_vnd
    if compare_at is not None and compare_at <= product.price_vnd:
        raise SeedError(f"{name}: the compare-at price is not above the price")
    _unique(f"colour and size of {name}", ((v.color, v.size) for v in product.variants))
    colours = {v.color for v in product.variants}
    for image in product.images:
        if image.color is not None and image.color not in colours:
            raise SeedError(f"{name}: a photo of colour {image.color}, which it does not have")


def _photos(
    archive: zipfile.ZipFile, files: Iterable[str]
) -> tuple[dict[str, str], dict[str, bytes]]:
    """(file -> object key, object key -> content). Products showing one photo (a matching set,
    B4 product_images) get one key: the content decides, because source names repeat."""
    by_content: dict[str, str] = {}
    keys: dict[str, str] = {}
    photos: dict[str, bytes] = {}
    for file in dict.fromkeys(files):  # catalog order: the first path names the photo
        content = _member(archive, file)
        if content[:4] != b"RIFF" or content[8:12] != b"WEBP":
            raise SeedError(f"{file} is not a WebP image")
        digest = hashlib.sha256(content).hexdigest()
        key = by_content.setdefault(digest, file.removeprefix("images/"))
        keys[file] = key
        photos[key] = content
    return keys, photos


def _product(raw: _Product, keys: dict[str, str]) -> SeedProduct:
    on_sale = raw.compare_at_price_vnd is not None
    colours = list(dict.fromkeys(i.color for i in raw.images))
    # Per colour, the main photo first; the order of the archive otherwise.
    images = sorted(raw.images, key=lambda i: (colours.index(i.color), not i.is_primary))
    return SeedProduct(
        slug=raw.slug,
        name=raw.name,
        name_vi=raw.name_vi,
        category=raw.category_slug,
        size_chart=raw.size_chart_key,
        description=raw.description,
        material=raw.material,
        price=raw.compare_at_price_vnd or raw.price_vnd,  # ADR 0003 decision 8
        sale_price=raw.price_vnd if on_sale else None,
        variants=tuple(
            SeedVariant(v.sku, v.color, v.color_hex, v.size, v.stock) for v in raw.variants
        ),
        images=tuple(SeedImage(i.color, keys[i.file]) for i in images),
    )

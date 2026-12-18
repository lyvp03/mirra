"""Catalog rules (B1 6-2, B4 products and its tables, B5 3-2, ADR 0016) and the rules of
managing products (plan C8 sections 1 and 4, ADR 0028): publishing, the try-on reference of a
colour, photo checks, slugs and SKUs.

Photos are checked and re-encoded in memory with Pillow: no file, no network.
"""

from __future__ import annotations

import io
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from PIL import Image as Pillow
from PIL import ImageOps, UnidentifiedImageError

MAX_IDS = 30  # B5 3-2
PRODUCTS_BUCKET = "products"  # read by anyone (B5 1-2)
MAX_IMAGES_PER_COLOUR = 10  # D9

DEFAULT_WEIGHT_GRAM: Mapping[str, int] = {  # B4 8-3, by category; prefills a variant (D10)
    "ao-so-mi-ao-kieu": 200,
    "ao-thun-croptop": 180,
    "ao-len-cardigan": 350,
    "quan": 400,
    "chan-vay": 300,
    "dam-vay-lien": 350,
    "jumpsuit": 450,
    "ao-khoac": 600,
    "giay-dep": 700,
    "tui-xach": 500,
}


class Slot(StrEnum):
    """Where a category is worn; ACCESSORY has no try-on and joins no set (B4)."""

    TOP = "TOP"
    BOTTOM = "BOTTOM"
    ONE_PIECE = "ONE_PIECE"
    OTHER = "OTHER"
    ACCESSORY = "ACCESSORY"


class ImageKind(StrEnum):
    MODEL = "MODEL"
    FLAT_LAY = "FLAT_LAY"


class ProductStatus(StrEnum):
    HIDDEN = "HIDDEN"
    PUBLISHED = "PUBLISHED"


class ProductSort(StrEnum):
    CHEAPEST = "price"
    DEAREST = "-price"
    NEWEST = "-created_at"


@dataclass(frozen=True)
class ProductFilter:
    """What `GET /products` was asked for. Prices are effective prices (plan C2 rule 2)."""

    q: str = ""
    categories: tuple[str, ...] = ()  # any of them (ADR 0016)
    color: str | None = None  # color, size and in_stock hold for the same variant
    size: str | None = None
    price_min: int | None = None
    price_max: int | None = None
    in_stock: bool = False
    on_sale: bool = False
    try_on: bool = False
    ids: tuple[UUID, ...] | None = None  # None: not asked for; empty: nothing matches
    sort: ProductSort = ProductSort.NEWEST
    page_size: int = 20


_LETTER_SIZES = ("XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL")


def size_order(size: str) -> tuple[int, int, str]:
    """Sort key: letter sizes small to large, then numbers, then anything else by name."""
    name = size.strip().upper()
    if name in _LETTER_SIZES:
        return (0, _LETTER_SIZES.index(name), name)
    if name.isdigit():
        return (1, int(name), name)
    return (2, 0, name)


def low_stock(stock: int, threshold: int) -> int | None:
    """The number to show as "only n left" (ADR 0016): only when it is small."""
    return stock if 0 < stock <= threshold else None


class Variant(Protocol):  # a row of `product_variants` (B4)
    sku: str
    color: str


class Image(Protocol):  # a row of `product_images` (B4)
    color: str | None
    position: int
    object_key: str


def colour_order(variants: Iterable[Variant]) -> list[str]:
    """Colours in the order of their first SKU: the first colour's main photo leads."""
    return list(dict.fromkeys(v.color for v in sorted(variants, key=lambda v: v.sku)))


def ordered_images[I: Image](images: Iterable[I], colours: list[str]) -> list[I]:
    """By colour, then position; photos for every colour come last. The first is the
    product's thumbnail."""
    rank = {color: position for position, color in enumerate(colours)}
    return sorted(images, key=lambda i: (rank.get(i.color, len(rank)), i.position, i.object_key))


def shop_images[P: Photo](images: Iterable[P], colours: list[str]) -> list[P]:
    """What customers see, in the order of `ordered_images`: the MODEL photos. A FLAT_LAY is the
    garment cut out for the try-on providers (ADR 0003) and is shown only when the product has
    no other photo."""
    ordered = ordered_images(images, colours)
    return [i for i in ordered if i.kind != ImageKind.FLAT_LAY] or ordered


# --------------------------------------------------------------------------- publishing (D3)


class Missing(StrEnum):
    """What a product lacks to be shown in the shop (`NOT_PUBLISHABLE.extensions.missing`)."""

    PRICE = "PRICE"
    VARIANT = "VARIANT"
    IMAGE = "IMAGE"


class Priced(Protocol):  # a row of `products`
    price: int | None


class PublishPolicy:
    def check(
        self, product: Priced, variants: Sequence[Variant], images: Sequence[Image]
    ) -> list[Missing]:
        """Empty when publishable: a price, a variant, and a photo of one of the variants'
        colours or of every colour (B1 UC22.1, D3)."""
        missing = []
        if product.price is None or product.price <= 0:
            missing.append(Missing.PRICE)
        if not variants:
            missing.append(Missing.VARIANT)
        colours = {v.color for v in variants}
        if not any(i.color is None or i.color in colours for i in images):
            missing.append(Missing.IMAGE)
        return missing


# --------------------------------------------------------------------------- try-on (D4)


class TryOnRefusal(StrEnum):
    """`FLAT_LAY_REQUIRED.extensions.reason`."""

    ACCESSORY = "ACCESSORY"
    MISSING_REFERENCE = "MISSING_REFERENCE"


class Photo(Image, Protocol):  # a row of `product_images` with its kind
    kind: str


class TryOnPolicy:
    def reference[P: Photo](self, slot: Slot, colour: str, images: Iterable[P]) -> P | None:
        """The photo a colour is tried on from (ADR 0003): its FLAT_LAY, else its MODEL photo
        with the lowest position; a photo without a colour counts for every colour; an
        ACCESSORY has none."""
        if slot == Slot.ACCESSORY:
            return None
        own = [i for i in images if i.color in (None, colour)]
        own.sort(key=lambda i: (i.kind != ImageKind.FLAT_LAY, i.position, i.object_key))
        return own[0] if own else None

    def missing_colours(
        self, slot: Slot, colours: Iterable[str], images: Sequence[Photo]
    ) -> list[str]:
        """The colours, in the order given, that have no reference photo."""
        return [c for c in colours if self.reference(slot, c, images) is None]

    def refusal(
        self, slot: Slot, colours: Sequence[str], images: Sequence[Photo]
    ) -> tuple[TryOnRefusal, list[str]] | None:
        """Why try-on cannot be switched on, with the colours at fault; None when it can."""
        if slot == Slot.ACCESSORY:
            return TryOnRefusal.ACCESSORY, []
        missing = self.missing_colours(slot, colours, images)
        return (TryOnRefusal.MISSING_REFERENCE, missing) if missing else None


# --------------------------------------------------------------------------- photos (D9)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # B1 6-2
MAX_PIXELS = 40_000_000  # checked from the header, before anything is decoded
MIN_WIDTH, MIN_HEIGHT = 480, 600
RATIO = 4 / 5  # B8 ui-standardization: refused, never cropped
RATIO_TOLERANCE = 0.01
MAX_WIDTH, MAX_HEIGHT = 1440, 1800  # larger photos are shrunk
WEBP_QUALITY = 90

_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
_NOT_DECLARED = {"", "application/octet-stream"}
_ORIENTATION = 0x0112  # EXIF tag
_QUARTER_TURNS = {5, 6, 7, 8}  # orientations that swap width and height


class ImageRejected(Exception):
    """`code` is the B5 7-1 code the API answers with; `message` is shown to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ImageFacts:
    content_type: str  # what the bytes are, whatever the browser said
    width: int
    height: int


def _sniff(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class FileValidator:
    def validate(self, data: bytes, declared: str | None) -> ImageFacts:
        """JPEG, PNG or WebP by its first bytes and as declared; at most 5 MB and 40 Mpx; 4:5
        within 1 %; at least 480x600 (B1 6-2, D9). Raises ImageRejected."""
        if len(data) > MAX_UPLOAD_BYTES:
            raise ImageRejected("FILE_TOO_LARGE", "Ảnh tối đa 5 MB")
        sniffed = _sniff(data)
        said = (declared or "").split(";")[0].strip().lower()
        if sniffed is None or (said not in _NOT_DECLARED and said != sniffed):
            raise ImageRejected("UNSUPPORTED_FILE_TYPE", "Chỉ nhận ảnh JPG, PNG hoặc WebP")
        width, height = self._size(data, sniffed)
        if abs(width / height / RATIO - 1) > RATIO_TOLERANCE:
            raise ImageRejected("VALIDATION_ERROR", "Ảnh phải tỉ lệ 4:5")
        if width < MIN_WIDTH or height < MIN_HEIGHT:
            raise ImageRejected("VALIDATION_ERROR", "Ảnh phải từ 480 x 600 trở lên")
        return ImageFacts(sniffed, width, height)

    @staticmethod
    def _size(data: bytes, sniffed: str) -> tuple[int, int]:
        """From the header only: nothing is decoded yet."""
        try:
            with Pillow.open(io.BytesIO(data)) as image:
                if _FORMATS.get(image.format or "") != sniffed:
                    raise ImageRejected("UNSUPPORTED_FILE_TYPE", "Không đọc được ảnh")
                width, height = image.size
                if width * height > MAX_PIXELS:
                    raise ImageRejected("FILE_TOO_LARGE", "Ảnh tối đa 40 triệu điểm ảnh")
                if _orientation(image.info.get("exif")) in _QUARTER_TURNS:
                    width, height = height, width  # as it is shown, and as it is stored
        except Pillow.DecompressionBombError:
            raise ImageRejected("FILE_TOO_LARGE", "Ảnh tối đa 40 triệu điểm ảnh") from None
        except (UnidentifiedImageError, OSError, ValueError):
            raise ImageRejected("UNSUPPORTED_FILE_TYPE", "Không đọc được ảnh") from None
        if width <= 0 or height <= 0:
            raise ImageRejected("UNSUPPORTED_FILE_TYPE", "Không đọc được ảnh")
        return width, height


def _orientation(raw: object) -> int | None:
    """The EXIF orientation from the raw block the header carried; getexif() could decode."""
    if not isinstance(raw, bytes):
        return None
    exif = Pillow.Exif()
    exif.load(raw)
    value = exif.get(_ORIENTATION)
    return value if isinstance(value, int) else None


def to_webp(data: bytes) -> bytes:
    """A checked photo as stored (rule 2): turned upright by its EXIF orientation, metadata
    dropped, never cropped, shrunk only above 1440x1800, WebP at quality 90."""
    try:
        with Pillow.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source)
            image.load()
    except (UnidentifiedImageError, OSError, ValueError, Pillow.DecompressionBombError):
        raise ImageRejected("UNSUPPORTED_FILE_TYPE", "Không đọc được ảnh") from None
    has_alpha = image.mode in ("RGBA", "LA") or "transparency" in image.info
    image = image.convert("RGBA" if has_alpha else "RGB")
    image.thumbnail((MAX_WIDTH, MAX_HEIGHT), Pillow.Resampling.LANCZOS)  # keeps the ratio
    out = io.BytesIO()
    # Only the pixels are written: no EXIF, ICC or XMP block is passed on.
    image.save(out, "WEBP", quality=WEBP_QUALITY, method=4)
    return out.getvalue()


# --------------------------------------------------------------------------- slugs and SKUs

SLUG_MAX = 220  # products.slug
_SLUG_BASE_MAX = 200  # room for "-2", "-3"...
_NOT_SLUG = re.compile(r"[^a-z0-9]+")
SKU_PATTERN = r"^[A-Z0-9-]{3,50}$"
SKU_PREFIX = "MR"
_SKU_NUMBER = re.compile(rf"^{SKU_PREFIX}(\d+)-")
_NOT_SKU = re.compile(r"[^A-Z0-9]+")


def slugify(name: str) -> str:
    """Lowercase ASCII words joined by "-", accents and đ dropped: "Áo Lụa Đỏ" -> "ao-lua-do"."""
    plain = unicodedata.normalize("NFD", name.replace("đ", "d").replace("Đ", "D"))
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).lower()
    slug = _NOT_SLUG.sub("-", plain).strip("-")[:_SLUG_BASE_MAX].strip("-")
    return slug or "san-pham"


def numbered_slug(base: str, n: int) -> str:
    """The n-th try at a free slug: base, base-2, base-3..."""
    return base if n <= 1 else f"{base}-{n}"


def next_sku(product_no: int, colour_index: int, size: str) -> str:
    """`MR###-C#-SIZE` (D7): the product's number, its colour's place from 1, the size."""
    size_part = _NOT_SKU.sub("", unicodedata.normalize("NFKD", size).upper()) or "X"
    return f"{SKU_PREFIX}{product_no:03d}-C{colour_index}-{size_part}"[:50]


def sku_number(sku: str) -> int | None:
    """The product number of a generated SKU."""
    found = _SKU_NUMBER.match(sku)
    return int(found.group(1)) if found else None

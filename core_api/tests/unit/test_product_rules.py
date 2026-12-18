"""PRD-01, PRD-02: the rules of managing products and prices (plan C8 sections 1, 4 and 8)."""

from __future__ import annotations

import io
import struct
import uuid
import zlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image

from core_api.domain.catalog import (
    MAX_UPLOAD_BYTES,
    FileValidator,
    ImageKind,
    ImageRejected,
    Missing,
    PublishPolicy,
    Slot,
    TryOnPolicy,
    TryOnRefusal,
    next_sku,
    numbered_slug,
    shop_images,
    sku_number,
    slugify,
    to_webp,
)
from core_api.domain.pricing import (
    PriceCalculator,
    PromotionOverlap,
    PromotionRefused,
    PromotionRule,
    PromotionState,
    promotion_state,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)


@dataclass
class Product:
    price: int | None = 300_000


@dataclass
class Variant:
    color: str
    sku: str = "X"


@dataclass
class Photo:
    color: str | None
    kind: str = ImageKind.MODEL
    position: int = 0
    object_key: str = field(default_factory=lambda: uuid.uuid4().hex)


# --------------------------------------------------------------------------- PublishPolicy


def test_prd01_a_priced_product_with_a_variant_and_its_photo_is_publishable() -> None:
    assert PublishPolicy().check(Product(), [Variant("Kem")], [Photo("Kem")]) == []


def test_prd01_a_photo_for_every_colour_counts() -> None:
    assert PublishPolicy().check(Product(), [Variant("Kem")], [Photo(None)]) == []


def test_prd01_everything_missing_is_listed() -> None:
    assert PublishPolicy().check(Product(None), [], []) == [
        Missing.PRICE,
        Missing.VARIANT,
        Missing.IMAGE,
    ]


def test_prd01_a_photo_of_a_colour_no_variant_has_does_not_count() -> None:
    missing = PublishPolicy().check(Product(), [Variant("Kem")], [Photo("Đen")])

    assert missing == [Missing.IMAGE]


# --------------------------------------------------------------------------- shop_images


def test_prd01_customers_do_not_see_the_flat_lay_made_for_try_on() -> None:
    flat = Photo("Kem", ImageKind.FLAT_LAY, position=0)
    second, first, other = Photo("Kem", position=2), Photo("Kem", position=1), Photo("Đen")

    assert shop_images([other, flat, second, first], ["Kem", "Đen"]) == [first, second, other]


def test_prd01_a_product_with_flat_lays_only_still_has_a_photo() -> None:
    flat = Photo("Kem", ImageKind.FLAT_LAY)

    assert shop_images([flat], ["Kem"]) == [flat]


# --------------------------------------------------------------------------- TryOnPolicy


def test_prd01_the_flat_lay_is_the_reference_whatever_its_position() -> None:
    model, flat = Photo("Kem", position=0), Photo("Kem", ImageKind.FLAT_LAY, position=3)

    assert TryOnPolicy().reference(Slot.TOP, "Kem", [model, flat]) is flat


def test_prd01_else_the_first_model_photo_and_photos_for_every_colour_count() -> None:
    second, first = Photo("Kem", position=1), Photo(None, position=0)

    assert TryOnPolicy().reference(Slot.TOP, "Kem", [second, first]) is first
    assert TryOnPolicy().reference(Slot.TOP, "Đen", [second, first]) is first


def test_prd01_an_accessory_has_no_reference() -> None:
    policy = TryOnPolicy()
    photos = [Photo("Nâu", ImageKind.FLAT_LAY)]

    assert policy.reference(Slot.ACCESSORY, "Nâu", photos) is None
    assert policy.refusal(Slot.ACCESSORY, ["Nâu"], photos) == (TryOnRefusal.ACCESSORY, [])


def test_prd01_try_on_needs_every_colour() -> None:
    policy = TryOnPolicy()
    photos = [Photo("Kem")]

    assert policy.missing_colours(Slot.TOP, ["Kem", "Đen", "Xanh"], photos) == ["Đen", "Xanh"]
    assert policy.refusal(Slot.TOP, ["Kem", "Đen"], photos) == (
        TryOnRefusal.MISSING_REFERENCE,
        ["Đen"],
    )
    assert policy.refusal(Slot.TOP, ["Kem"], photos) is None


# --------------------------------------------------------------------------- slugs and SKUs


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Áo Lụa Đỏ", "ao-lua-do"),
        ("  Fleur  Top / Kem  ", "fleur-top-kem"),
        ("Đầm   Hoa_Nhí 2026!", "dam-hoa-nhi-2026"),
        ("!!!", "san-pham"),
        ("a" * 300, "a" * 200),
    ],
)
def test_prd01_slugify(name: str, slug: str) -> None:
    assert slugify(name) == slug


def test_prd01_a_taken_slug_gets_a_number() -> None:
    assert [numbered_slug("ao", n) for n in (1, 2, 3)] == ["ao", "ao-2", "ao-3"]


@pytest.mark.parametrize(
    ("args", "sku"),
    [
        ((7, 1, "M"), "MR007-C1-M"),
        ((123, 2, "xl"), "MR123-C2-XL"),
        ((1234, 10, "Free size"), "MR1234-C10-FREESIZE"),
        ((5, 1, "38"), "MR005-C1-38"),
        ((5, 1, "—"), "MR005-C1-X"),
    ],
)
def test_prd01_next_sku(args: tuple[int, int, str], sku: str) -> None:
    assert next_sku(*args) == sku
    assert sku_number(sku) == args[0]


def test_prd01_only_generated_skus_have_a_number() -> None:
    assert [sku_number(s) for s in ("MR012-C1-S", "LILY-TOP-1", "MRX-1")] == [12, None, None]


# --------------------------------------------------------------------------- FileValidator


def picture(width: int, height: int, fmt: str = "PNG", **save) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 120, 90)).save(out, fmt, **save)
    return out.getvalue()


def with_size(png: bytes, width: int, height: int) -> bytes:
    """The PNG with another size written in its header: what a decompression bomb claims."""
    ihdr = struct.pack(">II", width, height) + png[24:29]
    chunk = b"IHDR" + ihdr
    return png[:12] + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[33:]


@pytest.mark.parametrize(
    ("fmt", "declared", "kind"),
    [
        ("PNG", "image/png", "image/png"),
        ("JPEG", "image/jpeg", "image/jpeg"),
        ("WEBP", "image/webp", "image/webp"),
        ("JPEG", None, "image/jpeg"),
        ("JPEG", "application/octet-stream", "image/jpeg"),
    ],
)
def test_prd01_a_4_5_photo_of_720_by_900_passes(fmt: str, declared, kind: str) -> None:
    facts = FileValidator().validate(picture(720, 900, fmt), declared)

    assert (facts.content_type, facts.width, facts.height) == (kind, 720, 900)


@pytest.mark.parametrize(
    ("width", "height", "message"),
    [
        (720, 960, "Ảnh phải tỉ lệ 4:5"),
        (900, 720, "Ảnh phải tỉ lệ 4:5"),
        (720, 890, "Ảnh phải tỉ lệ 4:5"),  # 1.1 % off
        (476, 595, "Ảnh phải từ 480 x 600 trở lên"),
    ],
)
def test_prd01_wrong_ratios_and_small_photos_are_refused(width, height, message) -> None:
    with pytest.raises(ImageRejected) as refused:
        FileValidator().validate(picture(width, height), "image/png")

    assert (refused.value.code, refused.value.message) == ("VALIDATION_ERROR", message)


def test_prd01_the_ratio_allows_one_percent_and_the_minimum_is_included() -> None:
    assert FileValidator().validate(picture(720, 893), None).height == 893  # 0.8 % off
    assert FileValidator().validate(picture(480, 600), None).width == 480


@pytest.mark.parametrize(
    ("data", "declared"),
    [
        (b"GIF89a" + b"\0" * 100, "image/gif"),
        (b"%PDF-1.7 not a photo", None),
        (picture(720, 900, "PNG"), "image/jpeg"),  # the bytes say otherwise
        (picture(720, 900, "JPEG"), "image/webp"),
        (b"\x89PNG\r\n\x1a\n" + b"\0" * 64, "image/png"),  # a broken PNG
    ],
)
def test_prd01_only_real_jpeg_png_and_webp_are_taken(data: bytes, declared) -> None:
    with pytest.raises(ImageRejected) as refused:
        FileValidator().validate(data, declared)

    assert refused.value.code == "UNSUPPORTED_FILE_TYPE"


def test_prd01_five_megabytes_is_the_limit() -> None:
    png = picture(720, 900)
    exactly = png + b"\0" * (MAX_UPLOAD_BYTES - len(png))  # trailing bytes are ignored

    assert FileValidator().validate(exactly, "image/png").width == 720
    with pytest.raises(ImageRejected) as refused:
        FileValidator().validate(exactly + b"\0", "image/png")
    assert refused.value.code == "FILE_TOO_LARGE"


@pytest.mark.parametrize(("width", "height"), [(6000, 7500), (40_000, 50_000)])
def test_prd01_a_decompression_bomb_is_refused_from_its_header(width, height) -> None:
    bomb = with_size(picture(720, 900), width, height)

    with pytest.raises(ImageRejected) as refused:
        FileValidator().validate(bomb, "image/png")

    assert refused.value.code == "FILE_TOO_LARGE"


def test_prd01_a_photo_is_checked_as_it_is_shown() -> None:
    """Stored 900x720 with "rotate 90": shown, and stored by us, as 720x900."""
    exif = Image.Exif()
    exif[0x0112] = 6
    rotated = picture(900, 720, "JPEG", exif=exif.tobytes())

    assert FileValidator().validate(rotated, "image/jpeg").width == 720
    with Image.open(io.BytesIO(to_webp(rotated))) as stored:
        assert (stored.format, stored.size) == ("WEBP", (720, 900))
        assert not stored.getexif()


def test_prd01_large_photos_are_shrunk_small_ones_kept() -> None:
    with Image.open(io.BytesIO(to_webp(picture(2000, 2500)))) as large:
        assert large.size == (1440, 1800)
    with Image.open(io.BytesIO(to_webp(picture(720, 900)))) as small:
        assert small.size == (720, 900)


# --------------------------------------------------------------------------- PromotionRule


@dataclass
class Window:
    starts_at: datetime
    ends_at: datetime
    id: uuid.UUID = field(default_factory=uuid.uuid4)


def days(n: float) -> datetime:
    return T0 + timedelta(days=n)


def test_prd01_a_promotion_below_the_price_in_a_free_window_passes() -> None:
    PromotionRule().check(300_000, 250_000, days(0), days(5), [Window(days(5), days(9))])
    PromotionRule().check(300_000, 250_000, days(5), days(9), [Window(days(0), days(5))])


@pytest.mark.parametrize(
    ("base", "sale", "start", "end", "field_name"),
    [
        (None, 100_000, days(0), days(1), "sale_price"),
        (300_000, 300_000, days(0), days(1), "sale_price"),
        (300_000, 400_000, days(0), days(1), "sale_price"),
        (300_000, 0, days(0), days(1), "sale_price"),
        (300_000, 200_000, days(1), days(1), "ends_at"),
        (300_000, 200_000, days(2), days(1), "ends_at"),
    ],
)
def test_prd01_a_promotion_is_below_the_price_and_ends_after_it_starts(
    base, sale, start, end, field_name
) -> None:
    with pytest.raises(PromotionRefused) as refused:
        PromotionRule().check(base, sale, start, end, [])

    assert refused.value.field == field_name


@pytest.mark.parametrize(
    ("start", "end"),
    [(days(4), days(6)), (days(-1), days(1)), (days(1), days(2)), (days(-5), days(10))],
)
def test_prd01_overlapping_windows_name_the_other_promotion(start, end) -> None:
    other = Window(days(0), days(5))

    with pytest.raises(PromotionOverlap) as clash:
        PromotionRule().check(300_000, 200_000, start, end, [Window(days(20), days(30)), other])

    assert clash.value.promotion_id == other.id


def test_prd01_the_state_of_a_promotion() -> None:
    states = [promotion_state(days(0), days(1), at) for at in (days(-1), days(0), days(1))]

    assert states == [PromotionState.SCHEDULED, PromotionState.ACTIVE, PromotionState.ENDED]


# --------------------------------------------------------------------------- PRD-02 calculator


@dataclass
class Sale:
    sale_price: int
    starts_at: datetime
    ends_at: datetime


@pytest.mark.parametrize(
    ("promotions", "at", "price"),
    [
        ([], T0, 300_000),
        ([Sale(250_000, days(0), days(1))], days(0), 250_000),  # the start is included
        ([Sale(250_000, days(0), days(1))], days(1), 300_000),  # the end is excluded
        ([Sale(250_000, days(0), days(1))], days(1) - timedelta(microseconds=1), 250_000),
        ([Sale(250_000, days(0), days(1))], days(0) - timedelta(microseconds=1), 300_000),
        ([Sale(299_999, days(0), days(1))], days(0), 299_999),
        ([Sale(350_000, days(0), days(1))], days(0), 300_000),  # a later lower base wins (D15)
        ([Sale(250_000, days(0), days(1)), Sale(260_000, days(1), days(2))], days(1), 260_000),
    ],
)
def test_prd02_effective_price(promotions, at, price) -> None:
    assert PriceCalculator().effective_price(300_000, promotions, at) == price

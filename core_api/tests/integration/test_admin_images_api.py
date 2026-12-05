"""PRD-05: product photos on the real object store, in a bucket of their own (plan C8 rules 2
and 6)."""

from __future__ import annotations

import io
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from PIL import Image
from tests.conftest import build_settings
from tests.integration.products import LILY, Studio, photo, problem

from core_api.composition import create_storage
from core_api.core.storage import MinioStorage
from core_api.domain.catalog import MAX_UPLOAD_BYTES
from core_api.services import catalog_admin

pytestmark = pytest.mark.integration


@pytest.fixture
async def store(studio: Studio) -> AsyncIterator[tuple[MinioStorage, str]]:
    bucket = f"test-products-{uuid.uuid4().hex[:10]}"
    storage = create_storage(build_settings(), public_buckets={bucket})
    studio.use(storage, bucket)
    try:
        yield storage, bucket
    finally:
        storage.drop_bucket(bucket)


def keys(storage: MinioStorage, bucket: str) -> list[str]:
    client = storage._client
    if not client.bucket_exists(bucket):
        return []
    return sorted(o.object_name for o in client.list_objects(bucket, recursive=True))


async def fetch(url: str) -> httpx.Response:
    async with httpx.AsyncClient() as client:
        return await client.get(url)


async def kem_product(studio: Studio) -> str:
    created = await studio.create()
    await studio.variant(created["id"])
    await studio.variant(created["id"], color="Đen")
    return created["id"]


async def test_prd05_a_photo_is_stored_public_as_webp_without_metadata(studio, store) -> None:
    storage, bucket = store
    id = await kem_product(studio)
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees
    exif[0x010F] = "Phone maker"
    shot = photo(1500, 1200, "JPEG", exif=exif.tobytes())  # shown as 1200x1500

    image = await studio.uploaded(id, data=shot, content_type="image/jpeg", color="Kem")

    [key] = keys(storage, bucket)
    assert key.startswith(f"uploads/{id}/") and key.endswith(".webp")
    uuid.UUID(key.removeprefix(f"uploads/{id}/").removesuffix(".webp"))
    assert image | {"id": ""} == {
        "id": "",
        "url": storage.public_url(bucket, key),
        "color": "Kem",
        "kind": "MODEL",
        "position": 0,
        "is_tryon_reference": True,
    }
    response = await fetch(image["url"])  # anyone may read it
    assert (response.status_code, response.headers["content-type"]) == (200, "image/webp")
    with Image.open(io.BytesIO(response.content)) as stored:
        assert (stored.format, stored.size) == ("WEBP", (1200, 1500))
        assert not stored.getexif()
        assert "exif" not in stored.info and "icc_profile" not in stored.info


async def test_prd05_large_photos_are_shrunk(studio, store) -> None:
    id = await kem_product(studio)

    image = await studio.uploaded(id, data=photo(2000, 2500), color="Kem")

    with Image.open(io.BytesIO((await fetch(image["url"])).content)) as stored:
        assert stored.size == (1440, 1800)


async def test_prd05_too_large_unsupported_and_misshapen_files_are_refused(studio, store) -> None:
    storage, bucket = store
    id = await kem_product(studio)
    png = photo()

    large = await studio.upload(id, png + b"\0" * (MAX_UPLOAD_BYTES + 1 - len(png)))
    gif = await studio.upload(id, b"GIF89a" + b"\0" * 64, content_type="image/gif")
    lying = await studio.upload(id, png, content_type="image/jpeg")
    wide = await studio.upload(id, photo(720, 960))

    assert problem(large) == (413, "FILE_TOO_LARGE")
    assert problem(gif) == (415, "UNSUPPORTED_FILE_TYPE")
    assert problem(lying) == (415, "UNSUPPORTED_FILE_TYPE")
    assert problem(wide) == (422, "VALIDATION_ERROR")
    assert wide.json()["errors"] == [{"field": "file", "message": "Ảnh phải tỉ lệ 4:5"}]
    assert keys(storage, bucket) == []


async def test_prd05_a_photo_names_a_colour_of_the_product(studio, store) -> None:
    id = await kem_product(studio)

    response = await studio.upload(id, color="Xanh")
    every = await studio.uploaded(id, color="")

    assert problem(response) == (422, "VALIDATION_ERROR")
    assert response.json()["errors"][0]["field"] == "color"
    assert every["color"] is None


async def test_prd05_ten_photos_per_colour(studio, store) -> None:
    id = await kem_product(studio)
    for _ in range(10):
        await studio.uploaded(id, color="Kem")

    response = await studio.upload(id, color="Kem")

    assert problem(response) == (422, "VALIDATION_ERROR")
    assert (await studio.uploaded(id, color="Đen"))["position"] == 0


async def test_prd05_reorder_and_move_photos(studio, store) -> None:
    id = await kem_product(studio)
    a, b, c = [await studio.uploaded(id, color="Kem") for _ in range(3)]
    first = await studio.uploaded(id, color="Kem", position=0)

    def order(items, colour):
        return [i["id"] for i in items if i["color"] == colour]

    product = await studio.product(id)
    assert order(product["images"], "Kem") == [first["id"], a["id"], b["id"], c["id"]]
    moved = await studio.ok("PATCH", f"/admin/images/{c['id']}", json={"position": 1})
    assert order(moved["items"], "Kem") == [first["id"], c["id"], a["id"], b["id"]]
    assert [i["position"] for i in moved["items"] if i["color"] == "Kem"] == [0, 1, 2, 3]
    moved = await studio.ok("PATCH", f"/admin/images/{a['id']}", json={"color": "Đen"})
    assert order(moved["items"], "Kem") == [first["id"], c["id"], b["id"]]
    assert [i["position"] for i in moved["items"] if i["color"] == "Kem"] == [0, 1, 2]
    assert [(i["id"], i["position"]) for i in moved["items"] if i["color"] == "Đen"] == [
        (a["id"], 0)
    ]
    await studio.ok("DELETE", f"/admin/images/{first['id']}", 204)
    product = await studio.product(id)
    assert [i["position"] for i in product["images"] if i["color"] == "Kem"] == [0, 1]


async def test_prd05_a_shared_object_stays_until_its_last_row_goes(studio, store) -> None:
    storage, bucket = store
    id = await kem_product(studio)
    image = await studio.uploaded(id, color="Kem")
    [key] = keys(storage, bucket)
    await studio.shop.sql(  # a set photo the seed shares between two products
        "INSERT INTO core.product_images (product_id, color, kind, object_key, position) "
        "VALUES (:product, NULL, 'MODEL', :key, 5)",
        product=LILY,
        key=key,
    )

    await studio.ok("DELETE", f"/admin/images/{image['id']}", 204)
    assert keys(storage, bucket) == [key]
    await studio.ok("DELETE", f"/admin/products/{id}", 204)
    assert keys(storage, bucket) == [key]
    [(shared,)] = await studio.shop.sql(
        "SELECT id FROM core.product_images WHERE object_key = :key", key=key
    )
    await studio.ok("DELETE", f"/admin/images/{shared}", 204)

    assert keys(storage, bucket) == []


async def test_prd05_deleting_a_product_removes_its_photos(studio, store) -> None:
    storage, bucket = store
    id = await kem_product(studio)
    await studio.uploaded(id, color="Kem")
    await studio.uploaded(id, color="Đen")

    await studio.ok("DELETE", f"/admin/products/{id}", 204)

    assert keys(storage, bucket) == []


async def test_prd05_a_rollback_removes_the_object(studio, store, monkeypatch) -> None:
    storage, bucket = store
    id = await kem_product(studio)

    def broken(*args, **kwargs) -> None:
        raise RuntimeError("the audit log is away")

    monkeypatch.setattr(catalog_admin, "audit", broken)  # fails after the row is written

    with pytest.raises(RuntimeError, match="audit log"):  # the test transport re-raises
        await studio.upload(id, color="Kem")

    assert keys(storage, bucket) == []
    assert (
        await studio.shop.sql("SELECT id FROM core.product_images WHERE product_id = :id", id=id)
        == []
    )

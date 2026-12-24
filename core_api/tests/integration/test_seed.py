"""CAT-04: the seed on the real database, with a store kept in memory."""

from __future__ import annotations

from collections import Counter
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from tests.seed_archives import REAL_SEED, write_archive

from core_api.adapters.seed_archive import SeedArchive
from core_api.core.jobs import EventPublisher
from core_api.core.storage import ObjectStorage
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.seed import seed_id
from core_api.domain.settings import SettingSchemaRegistry
from core_api.services.seed import SeedService

# Every business setting the registry knows (B5 7-2 and ADR 0046); the count itself is pinned in
# test_catalog_rules, so a new key changes one test, not this one.
SETTINGS = len(SettingSchemaRegistry().keys())

pytestmark = pytest.mark.integration

TABLES = (
    "categories",
    "size_charts",
    "products",
    "product_variants",
    "product_images",
    "promotions",
    "settings",
    "setting_history",
    "faqs",
)


class MemoryStorage(ObjectStorage):
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.fail = False

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        if self.fail:
            raise OSError("the store is away")
        self.objects[(bucket, key)] = (data, content_type)

    async def delete(self, bucket: str, key: str) -> None:
        self.objects.pop((bucket, key), None)

    def public_url(self, bucket: str, key: str) -> str:
        return f"http://media.test/{bucket}/{key}"

    async def signed_url(self, bucket: str, key: str, ttl: int) -> str:
        return self.public_url(bucket, key)


class Announcements(EventPublisher):
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict]] = []

    async def publish(self, stream: str, type: str, data: dict) -> None:
        self.sent.append((stream, type, data))


class Database:
    def __init__(self, sessionmaker) -> None:
        self.sessionmaker = sessionmaker
        self.storage = MemoryStorage()
        self.events = Announcements()
        self.service = SeedService(
            lambda: SqlAlchemyUnitOfWork(sessionmaker), self.storage, self.events
        )

    async def sql(self, statement: str) -> list[tuple]:
        async with self.sessionmaker() as session:
            result = await session.execute(text(statement))
            rows = result.fetchall() if result.returns_rows else []
            await session.commit()
        return [tuple(row) for row in rows]

    async def counts(self) -> dict[str, int]:
        return {t: (await self.sql(f"SELECT count(*) FROM core.{t}"))[0][0] for t in TABLES}


@pytest.fixture
async def database(sessionmaker) -> AsyncIterator[Database]:
    database = Database(sessionmaker)
    empty = "TRUNCATE " + ", ".join(f"core.{t}" for t in TABLES) + " CASCADE"
    await database.sql(empty)
    yield database
    await database.sql(empty)


@pytest.fixture
def archive(tmp_path):
    return SeedArchive(write_archive(tmp_path / "seed.zip")).read()


async def test_cat04_a_catalog_is_written(database: Database, archive) -> None:
    report = await database.service.seed(archive)

    assert await database.counts() == {
        "categories": 2,
        "size_charts": 1,
        "products": 2,
        "product_variants": 5,
        "product_images": 4,
        "promotions": 1,
        "settings": SETTINGS,
        "setting_history": SETTINGS,
        "faqs": 2,
    }
    assert (report.products, report.settings, report.photos) == (2, SETTINGS, 3)
    assert set(database.storage.objects) == {("products", key) for key in archive.photos}
    assert {kind for _, kind in database.storage.objects.values()} == {"image/webp"}


async def test_cat04_prices_status_and_try_on(database: Database, archive) -> None:
    await database.service.seed(archive)

    rows = await database.sql(
        "SELECT p.slug, p.price, s.sale_price, p.status, p.try_on_enabled, "
        "p.size_chart_id IS NOT NULL, v.weight_gram "
        "FROM core.products p "
        "LEFT JOIN core.promotions s ON s.product_id = p.id "
        "JOIN LATERAL (SELECT weight_gram FROM core.product_variants "
        "WHERE product_id = p.id LIMIT 1) v ON true ORDER BY p.slug"
    )

    assert rows == [
        ("daisy-skirt", 350_000, None, "PUBLISHED", True, False, 300),
        ("daisy-top", 400_000, 300_000, "PUBLISHED", True, True, 180),
    ]


async def test_cat04_images_keep_their_order_and_share_keys(database: Database, archive) -> None:
    await database.service.seed(archive)

    rows = await database.sql(
        "SELECT p.slug, i.color, i.position, i.object_key, i.kind FROM core.product_images i "
        "JOIN core.products p ON p.id = i.product_id ORDER BY p.slug, i.color, i.position"
    )

    assert rows == [
        ("daisy-skirt", "Kem", 0, "daisy-top/kem-1.webp", "MODEL"),
        ("daisy-top", "Đen", 0, "daisy-top/den-1.webp", "MODEL"),
        ("daisy-top", "Kem", 0, "daisy-top/kem-1.webp", "MODEL"),
        ("daisy-top", "Kem", 1, "daisy-top/kem-2.webp", "MODEL"),
    ]


async def test_cat04_running_again_adds_nothing(database: Database, archive) -> None:
    await database.service.seed(archive)
    before = await database.counts()

    report = await database.service.seed(archive)

    assert await database.counts() == before
    assert (report.categories, report.products, report.settings) == (0, 0, 0)


async def test_cat04_edits_made_since_survive(database: Database, archive) -> None:
    await database.service.seed(archive)
    await database.sql(
        "UPDATE core.products SET name = 'Edited', slug = 'renamed', price = 1 "
        "WHERE slug = 'daisy-top'"
    )
    await database.sql("UPDATE core.settings SET value = '9' WHERE key = 'tryon.daily_image_quota'")
    await database.sql("UPDATE core.categories SET name = 'Renamed' WHERE slug = 'chan-vay'")

    await database.service.seed(archive)

    assert await database.sql("SELECT name, price FROM core.products WHERE slug = 'renamed'") == [
        ("Edited", 1)
    ]
    assert (await database.counts())["products"] == 2  # not added again under the old slug
    assert await database.sql(
        "SELECT value FROM core.settings WHERE key = 'tryon.daily_image_quota'"
    ) == [(9,)]
    assert ("Renamed",) in await database.sql("SELECT name FROM core.categories")


async def test_cat04_without_the_store_nothing_is_written(database: Database, archive) -> None:
    database.storage.fail = True

    with pytest.raises(OSError):
        await database.service.seed(archive)

    assert set((await database.counts()).values()) == {0}


async def test_cat04_a_failure_rolls_everything_back(
    database: Database, archive, monkeypatch
) -> None:
    async def broken(*_args):
        raise RuntimeError("after the products were written")

    monkeypatch.setattr(database.service, "_settings", broken)

    with pytest.raises(RuntimeError):
        await database.service.seed(archive)

    assert set((await database.counts()).values()) == {0}


async def test_cat04_a_deleted_product_stays_deleted(database: Database, archive) -> None:
    await database.service.seed(archive)
    await database.sql("DELETE FROM core.products WHERE slug = 'daisy-top'")

    report = await database.service.seed(archive)

    assert report.products == 0
    assert await database.sql("SELECT slug FROM core.products") == [("daisy-skirt",)]


async def test_cat04_renamed_categories_and_charts_do_not_stop_a_rerun(
    database: Database, archive
) -> None:
    await database.service.seed(archive)
    await database.sql("UPDATE core.size_charts SET name = 'Renamed'")
    await database.sql("UPDATE core.categories SET slug = 'vay' WHERE slug = 'chan-vay'")
    before = await database.counts()

    report = await database.service.seed(archive)

    assert await database.counts() == before
    assert (report.categories, report.size_charts) == (0, 0)


async def test_cat04_the_real_catalog(database: Database) -> None:
    report = await database.service.seed(SeedArchive(REAL_SEED).read())

    assert await database.counts() == {
        "categories": 10,
        "size_charts": 3,
        "products": 193,
        "product_variants": 1008,
        "product_images": 339,
        "promotions": 50,
        "settings": SETTINGS,
        "setting_history": SETTINGS,
        "faqs": 20,
    }
    assert report.photos == 264
    [(try_on,)] = await database.sql("SELECT count(*) FROM core.products WHERE try_on_enabled")
    assert try_on == 182  # all but shoes and bags
    [(kinds,)] = await database.sql(
        "SELECT count(DISTINCT category_id) FROM "
        "(SELECT category_id FROM core.products ORDER BY created_at DESC LIMIT 9) newest"
    )
    assert kinds == 9  # one of each category that has products


async def test_aoc03_faqs_are_loaded_once_and_stay_deleted(database: Database, archive) -> None:
    await database.service.seed(archive)
    rows = await database.sql("SELECT kind, active FROM core.faqs ORDER BY kind")
    await database.sql("DELETE FROM core.faqs WHERE kind = 'FAQ'")

    report = await database.service.seed(archive)

    assert rows == [("FAQ", True), ("POLICY", True)]
    assert report.faqs == 0
    assert (await database.counts())["faqs"] == 1


async def test_aoc03_the_seed_announces_what_it_added(database: Database, archive) -> None:
    await database.service.seed(archive)
    first, database.events.sent = database.events.sent, []

    await database.service.seed(archive)

    kinds = Counter((stream, type) for stream, type, _ in first)
    assert kinds == {
        ("mirra:events:catalog", "product.changed"): 2,
        ("mirra:events:catalog", "faq.changed"): 2,
        ("mirra:events:settings", "settings.updated"): SETTINGS,
    }
    product = str(seed_id("product", "daisy-top"))
    assert (
        "mirra:events:catalog",
        "product.changed",
        {"product_id": product, "change": "CREATED"},
    ) in first
    assert database.events.sent == []


async def test_aoc03_nothing_is_announced_when_nothing_is_written(
    database: Database, archive, monkeypatch
) -> None:
    async def broken(*_args):
        raise RuntimeError("at the end")

    monkeypatch.setattr(database.service, "_settings", broken)

    with pytest.raises(RuntimeError):
        await database.service.seed(archive)

    assert database.events.sent == []

"""PAC-06: the address book (UC04.2, UC04.3; plan C4 section 2 and rules 1, 2)."""

from __future__ import annotations

import asyncio

import pytest
from tests.integration.accounts import Shop, code
from tests.integration.test_seed import Announcements, MemoryStorage
from tests.unit.test_admin_units import TEST_ADMIN_UNITS

from core_api.adapters.admin_units_csv import read_admin_units
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.admin_units import resolve
from core_api.services.seed import SeedService

pytestmark = pytest.mark.integration

URL = "/api/v1/me/addresses"


def body(**changes) -> dict:
    return {
        "receiver_name": "Nguyễn Lan",
        "phone": "0912345678",
        "province_code": "99",
        "ward_code": "99001",
        "street": "12 Hàng Bông",
    } | changes


class Book:
    """One signed-in customer of the shop, with the test provinces and wards."""

    def __init__(self, shop: Shop, headers: dict[str, str]) -> None:
        self.shop, self.client, self.headers = shop, shop.client, headers
        self.register, self.session, self.sql = shop.register, shop.session, shop.sql


async def seed_test_units(sessionmaker) -> None:
    seeder = SeedService(
        lambda: SqlAlchemyUnitOfWork(sessionmaker), MemoryStorage(), Announcements()
    )
    await seeder.seed_admin_units(resolve(read_admin_units(TEST_ADMIN_UNITS)))


@pytest.fixture
async def book(shop: Shop) -> Book:
    await seed_test_units(shop.sessionmaker)
    await shop.register()
    headers, _ = await shop.session()
    return Book(shop, headers)


async def add(shop: Book, **changes):
    return await shop.client.post(URL, headers=shop.headers, json=body(**changes))


async def listed(shop: Book) -> list[dict]:
    response = await shop.client.get(URL, headers=shop.headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def test_pac06_an_address_is_answered_with_its_place_names(book: Book) -> None:
    response = await add(book, street="  12 Hàng Bông ")

    assert response.status_code == 201, response.text
    out = response.json()
    assert set(out) == {
        "id",
        "receiver_name",
        "phone",
        "province_code",
        "province_name",
        "ward_code",
        "ward_name",
        "street",
        "is_default",
    }
    assert out | {"id": None} == {
        "id": None,
        "receiver_name": "Nguyễn Lan",
        "phone": "0912345678",
        "province_code": "99",
        "province_name": "Tỉnh Thử Nghiệm (dữ liệu thử)",
        "ward_code": "99001",
        "ward_name": "Phường Một (dữ liệu thử)",
        "street": "12 Hàng Bông",
        "is_default": True,  # the first one (rule 1)
    }
    assert await listed(book) == [out]


async def test_pac06_default_first_then_newest(book: Book) -> None:
    first = (await add(book, street="1")).json()
    second = (await add(book, street="2")).json()
    third = (await add(book, street="3", is_default=True)).json()

    assert [a["street"] for a in await listed(book)] == ["3", "2", "1"]
    assert [a["is_default"] for a in await listed(book)] == [True, False, False]
    assert not second["is_default"] and first["is_default"] and third["is_default"]


async def test_pac06_five_at_most(book: Book) -> None:
    for n in range(5):
        assert (await add(book, street=str(n))).status_code == 201

    assert code(await add(book)) == (409, "ADDRESS_LIMIT_REACHED")


async def test_pac06_adds_at_once_cannot_pass_five_and_leave_one_default(book: Book) -> None:
    responses = await asyncio.gather(*(add(book, street=str(n)) for n in range(8)))

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [201] * 5 + [409] * 3
    assert sum(a["is_default"] for a in await listed(book)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"ward_code": "00000"},  # unknown
        {"ward_code": "98001"},  # in another province
        {"province_code": "98"},
        {"province_code": "00", "ward_code": "00000"},
    ],
)
async def test_pac06_the_ward_must_lie_in_the_province(book: Book, changes: dict) -> None:
    assert code(await add(book, **changes)) == (422, "INVALID_WARD")


@pytest.mark.parametrize(
    "changes",
    [
        {"receiver_name": " "},
        {"receiver_name": "x" * 101},
        {"phone": "12ab"},
        {"phone": None},
        {"street": ""},
        {"street": "x" * 256},
        {"ward_code": None},
    ],
)
async def test_pac06_bad_fields_are_refused(book: Book, changes: dict) -> None:
    assert code(await add(book, **changes)) == (422, "VALIDATION_ERROR")


async def test_pac06_editing_changes_only_what_is_sent(book: Book) -> None:
    created = (await add(book)).json()
    url = f"{URL}/{created['id']}"

    moved = await book.client.patch(
        url,
        headers=book.headers,
        json={"province_code": "98", "ward_code": "98002", "phone": "0987654321"},
    )

    assert moved.status_code == 200, moved.text
    assert moved.json() == created | {
        "province_code": "98",
        "province_name": "Thành phố Mẫu (dữ liệu thử)",
        "ward_code": "98002",
        "ward_name": "Phường Chợ Mẫu (dữ liệu thử)",
        "phone": "0987654321",
    }


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"ward_code": "99002"}, "VALIDATION_ERROR"),  # province and ward together
        ({"province_code": "99"}, "VALIDATION_ERROR"),
        ({"province_code": "99", "ward_code": "98001"}, "INVALID_WARD"),
        ({"street": None}, "VALIDATION_ERROR"),
        ({"is_default": False}, "VALIDATION_ERROR"),  # the only default (rule 1)
    ],
)
async def test_pac06_bad_edits_are_refused(book: Book, changes: dict, expected: str) -> None:
    created = (await add(book)).json()

    response = await book.client.patch(
        f"{URL}/{created['id']}",
        headers=book.headers,
        json=changes,
    )

    assert response.json()["code"] == expected
    assert await listed(book) == [created]


async def test_pac06_making_another_address_the_default(book: Book) -> None:
    first = (await add(book, street="1")).json()
    second = (await add(book, street="2")).json()
    url = f"{URL}/{second['id']}"

    made = await book.client.patch(url, headers=book.headers, json={"is_default": True})
    again = await book.client.patch(url, headers=book.headers, json={"is_default": True})
    off = await book.client.patch(
        f"{URL}/{first['id']}",
        headers=book.headers,
        json={"is_default": False},
    )

    assert (made.status_code, made.json()["is_default"]) == (200, True)
    assert again.status_code == 200
    assert (off.status_code, off.json()["is_default"]) == (200, False)
    assert [(a["street"], a["is_default"]) for a in await listed(book)] == [
        ("2", True),
        ("1", False),
    ]


async def test_pac06_deleting_the_default_hands_it_to_the_newest(book: Book) -> None:
    first = (await add(book, street="1")).json()
    await add(book, street="2")
    await add(book, street="3")

    deleted = await book.client.delete(f"{URL}/{first['id']}", headers=book.headers)

    assert (deleted.status_code, deleted.content) == (204, b"")
    assert [(a["street"], a["is_default"]) for a in await listed(book)] == [
        ("3", True),
        ("2", False),
    ]


async def test_pac06_deleting_the_last_leaves_an_empty_book(book: Book) -> None:
    only = (await add(book)).json()

    assert (
        await book.client.delete(f"{URL}/{only['id']}", headers=book.headers)
    ).status_code == 204
    assert await listed(book) == []
    assert (await add(book)).json()["is_default"] is True


async def test_pac06_someone_elses_address_is_not_found(book: Book) -> None:
    mine = (await add(book)).json()
    await book.register(email="mai@example.com")
    other, _ = await book.session("mai@example.com")
    url = f"{URL}/{mine['id']}"

    assert (await book.client.get(URL, headers=other)).json() == {"items": []}
    assert code(await book.client.patch(url, headers=other, json={"street": "x"})) == (
        404,
        "NOT_FOUND",
    )
    assert code(await book.client.delete(url, headers=other)) == (404, "NOT_FOUND")
    assert code(
        await book.client.delete(
            f"{URL}/00000000-0000-0000-0000-000000000000",
            headers=book.headers,
        )
    ) == (404, "NOT_FOUND")
    assert await listed(book) == [mine]


async def test_pac06_customers_only(book: Book) -> None:
    await book.register(email="hoa@example.com")
    await book.sql("UPDATE core.users SET role = 'STAFF' WHERE email = 'hoa@example.com'")
    staff, _ = await book.session("hoa@example.com")

    assert code(await book.client.get(URL, headers=staff)) == (403, "FORBIDDEN")
    assert code(await book.client.post(URL, headers=staff, json=body())) == (403, "FORBIDDEN")
    assert code(await book.client.get(URL)) == (401, "UNAUTHENTICATED")

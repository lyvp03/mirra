"""ADM-01: the administration rules of the domain (plan C9 section 1) and the ai_service usage
adapter (D19), without a database."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from core_api.adapters.ai_usage import HttpAiUsageClient
from core_api.domain.accounts import StaffGuard, StaffRefusal, UserStatus, next_status_on_unlock
from core_api.domain.reports import (
    BOM,
    MAX_DAYS,
    CsvSection,
    InvalidPeriod,
    Purchase,
    ReportPeriod,
    TryOnPair,
    average_order_value,
    build_csv,
    csv_cell,
    tryon_conversion,
)
from core_api.domain.reviews import (
    ReviewRefusal,
    ReviewRule,
    ReviewTarget,
    rating_average,
    short_author,
)
from core_api.domain.settings import (
    TERMS_BUMP_REQUIRED,
    InvalidSetting,
    SettingSchemaRegistry,
    UnknownSetting,
)

ORDER = uuid.UUID(int=1)
A, B, C = (uuid.UUID(int=n) for n in (2, 3, 4))
T0 = datetime(2026, 11, 1, 3, tzinfo=UTC)

# --------------------------------------------------------------------------- reviews


@pytest.mark.parametrize(
    ("status", "has_line", "reviewed", "expected"),
    [
        ("DELIVERED", True, False, None),
        ("DELIVERED", True, True, ReviewRefusal.ALREADY_REVIEWED),
        ("DELIVERED", False, False, ReviewRefusal.REVIEW_NOT_ALLOWED),
        ("RETURNED", True, False, ReviewRefusal.REVIEW_NOT_ALLOWED),
        ("SHIPPING", True, False, ReviewRefusal.REVIEW_NOT_ALLOWED),
        ("CANCELLED", True, False, ReviewRefusal.REVIEW_NOT_ALLOWED),
    ],
)
def test_adm01_who_may_review(status, has_line, reviewed, expected) -> None:
    target = ReviewTarget(ORDER, status, has_line, reviewed)

    assert ReviewRule().check(target) == expected


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Nguyễn Thị Anh", "Anh N."),
        ("lê bình", "bình L."),
        ("  Trần   An  ", "An T."),
        ("Lan", "Lan"),
        ("", ""),
    ],
)
def test_adm01_authors_are_given_name_and_initial(name: str, shown: str) -> None:
    assert short_author(name) == shown


@pytest.mark.parametrize(
    ("total", "count", "average"),
    [(0, 0, None), (9, 2, 4.5), (17, 4, 4.3), (13, 3, 4.3), (21, 5, 4.2), (49, 20, 2.5)],
)
def test_adm01_ratings_have_one_decimal_half_up(total, count, average) -> None:
    assert rating_average(total, count) == average


# --------------------------------------------------------------------------- staff


@pytest.mark.parametrize(
    ("actor", "removes_admin", "admins", "expected"),
    [
        (A, False, 0, StaffRefusal.SELF),  # own account
        (A, True, 5, StaffRefusal.SELF),
        (B, True, 1, StaffRefusal.LAST_ADMIN),
        (B, True, 0, StaffRefusal.LAST_ADMIN),
        (B, True, 2, None),
        (B, False, 1, None),  # a Staff member or an invited Admin
    ],
)
def test_adm01_the_staff_guard(actor, removes_admin, admins, expected) -> None:
    refusal = StaffGuard().check(
        actor_id=actor, target_id=A, removes_admin=removes_admin, active_admins=admins
    )

    assert refusal == expected


def test_adm01_unlocking_an_account_without_a_password_invites_again() -> None:
    assert next_status_on_unlock(True) is UserStatus.ACTIVE
    assert next_status_on_unlock(False) is UserStatus.INVITED


# --------------------------------------------------------------------------- settings


def test_adm01_the_registry_lists_groups_and_describes_every_key() -> None:
    registry = SettingSchemaRegistry()

    assert registry.keys() == list(registry.defaults())
    assert len(registry.keys()) == 27
    assert registry.group("shipping.free_rules") == "shipping"
    assert registry.json_schema("tryon.enabled") == {"type": "boolean"}
    assert registry.json_schema("photo.retention_days") == {
        "type": "integer",
        "minimum": 1,
        "maximum": 30,
    }
    location = registry.json_schema("shipping.warehouse_location")
    assert set(location["properties"]) == {"lat", "lng"}
    for key in registry.defaults():
        assert registry.json_schema(key)  # every key has one
    with pytest.raises(UnknownSetting):
        registry.json_schema("tryon.nope")


SUPPORT_KEYS = ("support.phone", "support.zalo", "support.email", "support.hours")


def test_adm01_contact_channels_are_public_and_empty_by_default() -> None:
    """ADR 0046: the chat reads them from /settings/public; "" means the channel is not shown."""
    registry = SettingSchemaRegistry()
    for key in SUPPORT_KEYS:
        assert registry.is_public(key)
        assert registry.defaults()[key] == ""
        assert registry.validate(key, "") == ""
        assert registry.group(key) == "support"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("support.phone", "0912 345 678"),
        ("support.phone", "+84912345678"),
        ("support.phone", "024.3456.7890"),
        ("support.zalo", "0912345678"),
        ("support.zalo", "https://zalo.me/mirrashop"),
        ("support.email", "hotro@mirra.vn"),
        ("support.hours", "8:00 - 21:00, thứ Hai đến Chủ nhật"),
    ],
)
def test_adm01_a_contact_channel_is_stored_as_given(key: str, value: str) -> None:
    assert SettingSchemaRegistry().validate(key, value) == value


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("support.phone", "gọi shop"),  # not a number
        ("support.phone", "12345"),  # too short
        ("support.phone", "0912345678 "),  # trailing space
        ("support.phone", 912345678),  # strict: a number is not text
        ("support.zalo", "http://zalo.me/mirra"),  # only the https link
        ("support.zalo", "https://facebook.com/mirra"),
        ("support.email", "hotro@mirra"),
        ("support.email", "hotro mirra.vn"),
        ("support.hours", "8:00\n21:00"),  # one line
        ("support.hours", "x" * 61),
    ],
)
def test_adm01_a_malformed_contact_channel_is_refused(key: str, value: object) -> None:
    """Caught when the Admin saves it (UC27), not when a customer taps the link."""
    with pytest.raises(InvalidSetting):
        SettingSchemaRegistry().validate(key, value)


CURRENT = {"photo.retention_days": 14, "tryon.terms_version": "2026-12"}


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"photo.retention_days": 7}, None),  # lowering is free (D20)
        ({"photo.retention_days": 14}, None),
        ({"photo.retention_days": 20}, TERMS_BUMP_REQUIRED),
        ({"photo.retention_days": 20, "tryon.terms_version": "2026-12"}, TERMS_BUMP_REQUIRED),
        ({"photo.retention_days": 20, "tryon.terms_version": "2026-06"}, TERMS_BUMP_REQUIRED),
        ({"photo.retention_days": 20, "tryon.terms_version": "2027-01"}, None),
        ({"tryon.terms_version": "2027-01"}, None),
        ({"tryon.daily_image_quota": 9}, None),
    ],
)
def test_adm01_raising_the_retention_needs_newer_terms(changes, expected) -> None:
    assert SettingSchemaRegistry().cross_check(changes, CURRENT) == expected


# --------------------------------------------------------------------------- reports


def test_adm01_a_period_is_1_to_366_vietnam_days() -> None:
    one = ReportPeriod(date(2026, 11, 1), date(2026, 11, 1))
    leap = ReportPeriod(date(2024, 1, 1), date(2024, 12, 31))

    assert one.days() == [date(2026, 11, 1)]
    assert one.first_instant == datetime(2026, 10, 31, 17, tzinfo=UTC)
    assert one.after_instant == datetime(2026, 11, 1, 17, tzinfo=UTC)
    assert len(leap.days()) == MAX_DAYS == 366
    with pytest.raises(InvalidPeriod):
        ReportPeriod(date(2026, 11, 2), date(2026, 11, 1))
    with pytest.raises(InvalidPeriod):
        ReportPeriod(date(2025, 1, 1), date(2026, 1, 2))


def test_adm01_try_on_conversion() -> None:
    pairs = [
        TryOnPair(A, (B,), T0),
        TryOnPair(A, (C, B), T0 + timedelta(days=2)),  # B was bought before
        TryOnPair(C, (B,), T0),  # someone else bought B
    ]
    bought = [Purchase(A, B, T0 + timedelta(days=1)), Purchase(B, B, T0 + timedelta(days=1))]

    result = tryon_conversion(pairs, bought)

    assert (result.tried, result.bought, result.rate) == (3, 1, 0.3333)
    assert tryon_conversion([], bought).rate is None
    assert tryon_conversion([TryOnPair(A, (B,), T0)], [Purchase(A, B, T0)]).bought == 1


def test_adm01_the_average_order_is_whole_vnd() -> None:
    assert average_order_value(0, 0) is None
    assert average_order_value(1_000_001, 2) == 500_000  # rounds as Python does
    assert average_order_value(900_000, 3) == 300_000


@pytest.mark.parametrize(
    ("value", "cell"),
    [
        ("=SUM(A1)", "'=SUM(A1)"),
        ("+1", "'+1"),
        ("-x", "'-x"),
        ("@cmd", "'@cmd"),
        ("\tx", "'\tx"),
        ("Áo lụa", "Áo lụa"),
        (-5, "-5"),  # numbers stay numbers
        (0.25, "0.25"),
        (None, ""),
    ],
)
def test_adm01_csv_cells_never_run_as_formulas(value, cell) -> None:
    assert csv_cell(value) == cell


def test_adm01_the_csv_has_a_bom_and_its_sections() -> None:
    data = build_csv(
        [
            CsvSection("Tổng quan", ["Chỉ số", "Giá trị"], [["Doanh thu", 10]]),
            CsvSection("Sản phẩm", ["Tên"], [["=x"], ['Áo "lụa", đỏ']]),
        ]
    )

    text = data.decode("utf-8")
    assert text.startswith(BOM)
    assert text[1:].split("\r\n") == [
        "Tổng quan",
        "Chỉ số,Giá trị",
        "Doanh thu,10",
        "",
        "Sản phẩm",
        "Tên",
        "'=x",
        '"Áo ""lụa"", đỏ"',
        "",
    ]


# --------------------------------------------------------------------------- AiUsageClient


async def test_adm01_the_usage_client_sends_its_key_and_period() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"webcam_seconds": 3})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = HttpAiUsageClient("http://ai:8001/", "k3y", http)
        body = await client.usage_summary(date(2026, 11, 1), date(2026, 11, 3))

    assert body == {"webcam_seconds": 3}
    [request] = seen
    assert (
        str(request.url) == "http://ai:8001/internal/v1/usage/summary?from=2026-11-01&to=2026-11-03"
    )
    assert request.headers["X-Service-Key"] == "k3y"


@pytest.mark.parametrize(
    "answer",
    [
        lambda request: httpx.Response(401, json={"code": "UNAUTHENTICATED"}),
        lambda request: httpx.Response(200, content=b"not json"),
        lambda request: httpx.Response(200, json=[1, 2]),
        lambda request: (_ for _ in ()).throw(httpx.ConnectError("down")),
        lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
    ],
)
async def test_adm01_any_failure_of_ai_service_is_none(answer) -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = HttpAiUsageClient("http://ai:8001", "k", http)
        assert await client.usage_summary(date(2026, 11, 1), date(2026, 11, 1)) is None


async def test_adm01_no_ai_service_url_is_none() -> None:
    def answer(request: httpx.Request) -> httpx.Response:  # pragma: no cover - never called
        raise AssertionError("no call without a URL")

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        assert await HttpAiUsageClient("", "k", http).usage_summary(T0.date(), T0.date()) is None

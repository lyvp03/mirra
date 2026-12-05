"""ADM-02: /admin/settings (B5 3-4, 6-2, 7-2; UC27; plan C9 rule 1, D20-D22): the list with a JSON
Schema per key, changes with their history row and `settings.updated`, the retention and terms
rule also in `core-worker set-setting`, the history with the value before, two changes at once.
ADM-07 (API part): the size-chart editor (D23)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import pytest
from tests.conftest import build_settings
from tests.integration.accounts import Shop, code
from tests.integration.orders import Checkout

from core_api.core.errors import AppError
from core_api.domain.events import SETTINGS_STREAM
from core_api.domain.seed import seed_id
from core_api.domain.settings import SettingSchemaRegistry
from core_api.workers.app import set_setting

pytestmark = pytest.mark.integration

API = "/api/v1"
SETTINGS = f"{API}/admin/settings"
REGISTRY = SettingSchemaRegistry()
EMPTY = "TRUNCATE core.settings, core.setting_history CASCADE"


class Editor:
    def __init__(self, shop: Shop, admin: dict[str, str]) -> None:
        self.shop, self.client, self.admin = shop, shop.client, admin

    async def put(self, key: str, headers=None, **body):
        sent = self.admin if headers is None else headers
        return await self.client.put(f"{SETTINGS}/{key}", json=body, headers=sent)

    async def history(self, key: str, **params) -> dict:
        response = await self.client.get(
            f"{SETTINGS}/{key}/history", headers=self.admin, params=params
        )
        assert response.status_code == 200, response.text
        return response.json()

    async def events(self) -> list[str]:
        entries = await self.shop.redis.xrange(SETTINGS_STREAM)
        return [json.loads(f["data"])["key"] for _, f in entries if f["type"] == "settings.updated"]

    async def value(self, key: str):
        [(value,)] = await self.shop.sql("SELECT value FROM core.settings WHERE key = :k", k=key)
        return value


async def seed_defaults(shop: Shop) -> None:
    """What the seed writes: every default and one history row by the system."""
    await shop.sql(EMPTY)
    for key, value in REGISTRY.defaults().items():
        await shop.sql(
            "INSERT INTO core.settings (key, value) VALUES (:k, CAST(:v AS jsonb))",
            k=key,
            v=json.dumps(value),
        )
        await shop.sql(
            "INSERT INTO core.setting_history (setting_key, new_value, created_at) "
            "VALUES (:k, CAST(:v AS jsonb), now() - interval '1 day')",
            k=key,
            v=json.dumps(value),
        )


@pytest.fixture
async def editor(shop: Shop) -> AsyncIterator[Editor]:
    await seed_defaults(shop)
    await shop.redis.delete(SETTINGS_STREAM)
    await shop.register(email="boss@example.com")
    await shop.sql("UPDATE core.users SET role = 'ADMIN' WHERE email = 'boss@example.com'")
    headers, _ = await shop.session("boss@example.com")
    yield Editor(shop, headers)
    await shop.sql(EMPTY)
    await shop.redis.delete(SETTINGS_STREAM)


async def test_adm02_every_key_with_its_schema_and_last_change(editor: Editor) -> None:
    response = await editor.client.get(SETTINGS, headers=editor.admin)

    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [i["key"] for i in items] == REGISTRY.keys()
    quota = next(i for i in items if i["key"] == "tryon.daily_image_quota")
    assert quota == {
        "key": "tryon.daily_image_quota",
        "group": "tryon",
        "value": 5,
        "default": 5,
        "public": True,
        "schema": {"type": "integer", "minimum": 0, "maximum": 50},
        "updated_at": quota["updated_at"],
        "updated_by": None,  # the seed
    }
    assert quota["updated_at"].endswith("Z")
    tiers = next(i for i in items if i["key"] == "shipping.tiers")
    assert (tiers["group"], tiers["public"], tiers["schema"]["type"]) == (
        "shipping",
        False,
        "array",
    )

    await editor.put("tryon.daily_image_quota", value=7)
    items = (await editor.client.get(SETTINGS, headers=editor.admin)).json()["items"]
    quota = next(i for i in items if i["key"] == "tryon.daily_image_quota")
    assert (quota["value"], quota["default"]) == (7, 5)
    assert quota["updated_by"]["full_name"] == "Nguyễn Lan"


async def test_adm02_a_change_is_stored_announced_and_used_at_once(editor: Editor) -> None:
    response = await editor.put("tryon.daily_image_quota", value=7)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "key": "tryon.daily_image_quota",
        "value": 7,
        "public": True,
        "changed": True,
    }
    assert await editor.value("tryon.daily_image_quota") == 7
    assert await editor.events() == ["tryon.daily_image_quota"]
    public = (await editor.client.get(f"{API}/settings/public")).json()["settings"]
    assert public["tryon.daily_image_quota"] == 7  # no cache in core (rule 1)

    same = await editor.put("tryon.daily_image_quota", value=7)
    assert same.json()["changed"] is False
    assert await editor.events() == ["tryon.daily_image_quota"]  # nothing sent
    assert (await editor.history("tryon.daily_image_quota"))["total"] == 2


async def test_adm02_refusals(editor: Editor) -> None:
    await editor.shop.sql("UPDATE core.users SET role = 'STAFF' WHERE email = 'boss@example.com'")
    staff_headers, _ = await editor.shop.session("boss@example.com")

    assert code(await editor.put("tryon.nope", value=1)) == (404, "UNKNOWN_SETTING")
    assert code(await editor.put("tryon.daily_image_quota", value=51)) == (
        422,
        "INVALID_SETTING_VALUE",
    )
    assert code(await editor.put("tryon.daily_image_quota", value="5")) == (
        422,
        "INVALID_SETTING_VALUE",
    )
    assert code(await editor.put("shipping.tiers", value=[{"max_km": 10, "fee": 1}])) == (
        422,
        "INVALID_SETTING_VALUE",
    )  # the last tier is open
    response = await editor.client.put(
        f"{SETTINGS}/tryon.enabled", json={"value": True, "note": "x"}, headers=editor.admin
    )
    assert code(response) == (422, "VALIDATION_ERROR")
    response = await editor.client.put(f"{SETTINGS}/tryon.enabled", json={}, headers=editor.admin)
    assert code(response) == (422, "VALIDATION_ERROR")
    assert code(await editor.put("tryon.enabled", value=False, terms_version="2027-01")) == (
        422,
        "VALIDATION_ERROR",
    )  # terms_version only goes with the retention
    assert code(await editor.put("tryon.enabled", staff_headers, value=False)) == (
        403,
        "FORBIDDEN",
    )
    assert code(await editor.client.get(SETTINGS, headers=staff_headers)) == (403, "FORBIDDEN")
    assert code(await editor.client.get(SETTINGS)) == (401, "UNAUTHENTICATED")
    assert await editor.events() == []


async def test_adm02_raising_the_retention_needs_newer_terms(editor: Editor) -> None:
    lowered = await editor.put("photo.retention_days", value=14)
    raised = await editor.put("photo.retention_days", value=20)
    same_terms = await editor.put("photo.retention_days", value=20, terms_version="2026-12")
    older_terms = await editor.put("photo.retention_days", value=20, terms_version="2026-01")

    assert lowered.json()["changed"] is True  # lowering is free (D20)
    for response in (raised, same_terms, older_terms):
        assert code(response) == (422, "INVALID_SETTING_VALUE")
        assert response.json()["reason"] == "TERMS_BUMP_REQUIRED"
    assert await editor.value("photo.retention_days") == 14

    bumped = await editor.put("photo.retention_days", value=20, terms_version="2027-01")

    assert bumped.json() == {
        "key": "photo.retention_days",
        "value": 20,
        "public": True,
        "changed": True,
    }
    assert (
        await editor.value("photo.retention_days"),
        await editor.value("tryon.terms_version"),
    ) == (
        20,
        "2027-01",
    )
    assert await editor.events() == [
        "photo.retention_days",
        "photo.retention_days",
        "tryon.terms_version",
    ]
    assert [r["value"] for r in (await editor.history("tryon.terms_version"))["items"]] == [
        "2027-01",
        "2026-12",
    ]
    assert code(await editor.put("photo.retention_days", value=31, terms_version="2027-02")) == (
        422,
        "INVALID_SETTING_VALUE",
    )  # still within 1-30


async def test_adm02_the_history_is_newest_first_with_the_value_before(editor: Editor) -> None:
    for value in (6, 7, 8):
        assert (await editor.put("tryon.daily_image_quota", value=value)).status_code == 200

    page = await editor.history("tryon.daily_image_quota")
    second = await editor.history("tryon.daily_image_quota", page=2, page_size=3)

    assert [(r["value"], r["previous"]) for r in page["items"]] == [
        (8, 7),
        (7, 6),
        (6, 5),
        (5, None),  # the seed's row
    ]
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 4)
    assert page["items"][0]["actor"]["full_name"] == "Nguyễn Lan"
    assert page["items"][3]["actor"] is None
    assert [r["value"] for r in second["items"]] == [5]
    response = await editor.client.get(f"{SETTINGS}/tryon.nope/history", headers=editor.admin)
    assert code(response) == (404, "UNKNOWN_SETTING")


async def test_adm02_two_changes_at_once_take_turns(editor: Editor) -> None:
    first, second = await asyncio.gather(
        editor.put("tryon.daily_image_quota", value=9),
        editor.put("tryon.daily_image_quota", value=11),
    )

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json()["changed"] and second.json()["changed"]
    page = await editor.history("tryon.daily_image_quota")
    newest, older, seed = page["items"]
    assert await editor.value("tryon.daily_image_quota") == newest["value"]
    assert {newest["value"], older["value"]} == {9, 11}
    assert (newest["previous"], older["previous"], seed["value"]) == (older["value"], 5, 5)
    assert len(await editor.events()) == 2


async def test_adm02_two_same_changes_at_once_write_once(editor: Editor) -> None:
    first, second = await asyncio.gather(
        editor.put("tryon.daily_video_quota", value=4),
        editor.put("tryon.daily_video_quota", value=4),
    )

    assert sorted([first.json()["changed"], second.json()["changed"]]) == [False, True]
    assert (await editor.history("tryon.daily_video_quota"))["total"] == 2
    assert await editor.events() == ["tryon.daily_video_quota"]


async def test_adm02_set_setting_follows_the_retention_rule(editor: Editor) -> None:
    await set_setting(build_settings(), "photo.retention_days", "10")
    with pytest.raises(AppError) as refused:
        await set_setting(build_settings(), "photo.retention_days", "25")

    assert refused.value.extensions == {"reason": "TERMS_BUMP_REQUIRED"}
    assert await editor.value("photo.retention_days") == 10

    await set_setting(build_settings(), "photo.retention_days", "25", terms_version="2027-01")

    assert await editor.value("photo.retention_days") == 25
    assert await editor.value("tryon.terms_version") == "2027-01"


# --------------------------------------------------------------------------- size charts (D23)


CHART = seed_id("size_chart", "chart")
NEW_CHART = {
    "measures": ["bust", "waist"],
    "rows": [
        {"size": "S", "bust": "80-84", "waist": "60-64", "weight_kg": "40-46"},
        {"size": "M", "bust": "85-89", "waist": "65-69"},
    ],
}


async def test_adm07_an_admin_edits_a_size_chart(checkout: Checkout, caplog) -> None:
    caplog.set_level("INFO", logger="core_api.services.catalog_admin")
    admin = await checkout.admin()
    path = f"{API}/admin/size-charts/{CHART}"

    before = await checkout.client.get(path, headers=admin)
    saved = await checkout.client.put(
        path, json={"name": " Áo nữ 2027 ", "measurements": NEW_CHART}, headers=admin
    )
    page = await checkout.client.get(f"{API}/products/lily-top")

    assert before.status_code == 200, before.text
    assert before.json()["name"] == "Áo nữ"
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"id": str(CHART), "name": "Áo nữ 2027", "measurements": NEW_CHART}
    assert page.json()["size_chart"] == {"name": "Áo nữ 2027", "measurements": NEW_CHART}
    assert '"action": "size_chart.update"' in caplog.text


@pytest.mark.parametrize(
    "measurements",
    [
        {"measures": [], "rows": [{"size": "S"}]},
        {"measures": ["bust"], "rows": []},
        {"measures": ["bust", "bust"], "rows": [{"size": "S"}]},
        {"measures": ["bust"], "rows": [{"bust": "80"}]},  # no size
        {"measures": ["bust"], "rows": [{"size": "S"}, {"size": "S"}]},
        {"measures": ["bust"], "rows": [{"size": "S", "bust": 80}]},  # text, as the seed
        {"measures": ["bust"], "rows": [{"size": "S"}], "note": "x"},
    ],
)
async def test_adm07_a_bad_size_chart_is_refused(checkout: Checkout, measurements) -> None:
    admin = await checkout.admin()

    response = await checkout.client.put(
        f"{API}/admin/size-charts/{CHART}",
        json={"name": "Áo", "measurements": measurements},
        headers=admin,
    )

    assert code(response) == (422, "VALIDATION_ERROR")


async def test_adm07_size_charts_are_the_admins(checkout: Checkout) -> None:
    staff = await checkout.staff()
    admin = await checkout.admin()
    body = {"name": "Áo", "measurements": NEW_CHART}

    assert code(
        await checkout.client.put(f"{API}/admin/size-charts/{CHART}", json=body, headers=staff)
    ) == (403, "FORBIDDEN")
    assert code(await checkout.client.get(f"{API}/admin/size-charts/{CHART}", headers=staff)) == (
        403,
        "FORBIDDEN",
    )
    unknown = f"{API}/admin/size-charts/{seed_id('size_chart', 'nope')}"
    assert code(await checkout.client.put(unknown, json=body, headers=admin)) == (404, "NOT_FOUND")
    assert code(await checkout.client.get(unknown, headers=admin)) == (404, "NOT_FOUND")

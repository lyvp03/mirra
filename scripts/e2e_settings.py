#!/usr/bin/env python3
"""End-to-end check of the settings editor (roadmap C9 exit; test E2E of
docs/plans/c9-administration.md): an Admin's change of the try-on quota, `tryon.enabled` and the
customer chat limit takes effect on the running services, without restarting any of them.

Starts the same four processes as scripts/e2e_catalog.py (core-api, core-worker, ai_service's
dev app and dev worker) on free ports (default 8010 and 8011). Core reads its settings from the
database on every use, so `/settings/public` must show a change at once. ai_service caches them
in Redis (`ai:settings`): `settings.updated` drops the cache and its TTL ends it anyway, so a
change must show there within that TTL (read from ai_service's code, 60 s today) plus a margin;
a separate check says whether it came within seconds, through the event. Before every change the
cache is filled with the old values by asking ai_service first.

How each change is observed, with no paid call: the quota through `GET /ai/v1/tryon/quota`;
`tryon.enabled = false` through the same route answering 503 FEATURE_DISABLED; the chat limit
through `POST /ai/v1/chat/conversations/{id}/messages`, which answers 429 CHAT_LIMIT_REACHED
before any model call once the limit is reached. Below the limit the turn starts (200,
`message.start`) and ends with `LLM_UNAVAILABLE`, because the LLM keys are blank; that message
still counts toward the limit, so the limits set are computed from the messages stored. The
three settings are put back to their defaults at the end.

Needs `docker compose up -d`, `uv sync` in both services and the dev key pair
(scripts/dev_keys.py). Throwaway data only, as scripts/e2e_catalog.py: Postgres database
`mirra_test` (schema `core` TRUNCATED, an Admin and a customer inserted by SQL) and Redis
database 13 (FLUSHED). Paid and remote providers are blanked, so nothing leaves this machine.
Do not run it beside the other E2E or contract scripts or core_api's tests (same database).

Run from the repo root:
    uv run --offline --no-sync --project core_api python scripts/e2e_settings.py
Options: --port (default 8010), --ai-port (8011), --work-dir DIR (keeps the logs).

Prints one line per check; exits 1 if any check fails. Service logs of a failed run are kept,
in the folder printed at the end.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from e2e_catalog import (
    AI_API,
    API,
    Report,
    Stack,
    body_of,
    describe,
    elapsed_until,
    run,
    sign_in,
)
from e2e_identity import AI_DIR, bearer

TTL_SOURCE = AI_DIR / "src" / "ai_service" / "adapters" / "core_settings.py"
TTL_MARGIN_SECONDS = 15  # requests in flight, the poll interval, a slow machine
EVENT_SECONDS = 10  # "within seconds in ai_service" (plan c9 section 4)
IMAGE_QUOTA = "tryon.daily_image_quota"
TRYON_ENABLED = "tryon.enabled"
CHAT_LIMIT = "chat.customer_daily_limit"
KEYS = (IMAGE_QUOTA, TRYON_ENABLED, CHAT_LIMIT)


def cache_ttl(source=TTL_SOURCE) -> int:
    """`CACHE_TTL_SECONDS` of ai_service's CoreSettingsProvider, read from its code."""
    match = re.search(
        r"^CACHE_TTL_SECONDS\s*=\s*([\d_]+)",
        source.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    if match is None:
        raise ValueError(f"no CACHE_TTL_SECONDS in {source}")
    return int(match.group(1).replace("_", ""))


@dataclass
class Editor:
    """The Admin at core, the customer at ai_service."""

    report: Report
    client: httpx.Client
    stack: Stack
    admin_token: str
    customer_token: str
    ttl: int
    conversation: str = ""

    # ------------------------------------------------------------------ core

    def put(self, key: str, value: Any) -> httpx.Response:
        return self.client.put(
            f"{self.stack.core}{API}/admin/settings/{key}",
            json={"value": value},
            headers=bearer(self.admin_token),
        )

    def public(self, key: str) -> Any:
        response = self.client.get(f"{self.stack.core}{API}/settings/public")
        return body_of(response).get("settings", {}).get(key, "<missing>")

    def defaults(self) -> dict[str, Any]:
        response = self.client.get(
            f"{self.stack.core}{API}/admin/settings", headers=bearer(self.admin_token)
        )
        items = {i["key"]: i for i in body_of(response).get("items", [])}
        self.report.require(
            "Admin GET /admin/settings lists the three keys at their defaults",
            all(k in items and items[k]["value"] == items[k]["default"] for k in KEYS),
            describe(response),
        )
        return {k: items[k]["default"] for k in KEYS}

    # ------------------------------------------------------------------ ai_service

    def ai(self, method: str, path: str, **kwargs) -> httpx.Response:
        return self.client.request(
            method,
            f"{self.stack.ai}{AI_API}{path}",
            headers=bearer(self.customer_token),
            **kwargs,
        )

    def quota(self) -> httpx.Response:
        return self.ai("GET", "/tryon/quota")

    def send(self) -> httpx.Response:
        """One chat message; the whole stream is read (it ends without a model)."""
        return self.ai(
            "POST",
            f"/chat/conversations/{self.conversation}/messages",
            json={"content": "Áo croptop nào đang có size M?"},
            timeout=60,
        )

    def used(self) -> int:
        """The customer's messages stored today: what the limit counts."""
        response = self.ai("GET", f"/chat/conversations/{self.conversation}/messages")
        self.report.require(
            "GET the conversation's messages: 200",
            response.status_code == 200,
            describe(response),
        )
        return sum(1 for m in response.json() if m["role"] == "USER")

    # ------------------------------------------------------------------ one change

    def change(self, key: str, value: Any, shows: Callable[[], bool], what: str) -> None:
        """Admin PUT, then core at once and ai_service within the TTL, without a restart."""
        report = self.report
        response = self.put(key, value)
        body = body_of(response)
        report.require(
            f"Admin PUT /admin/settings/{key} = {value!r}: 200, changed",
            body.get("value") == value and body.get("changed") is True,
            describe(response),
        )
        shown = self.public(key)
        report.check(
            f"core /settings/public shows {key} = {value!r} at once",
            shown == value,
            shown,
        )
        took = elapsed_until(shows, self.ttl + TTL_MARGIN_SECONDS)
        report.check(
            f"ai_service {what} after {took:.1f} s, no restart"
            if took is not None
            else f"ai_service {what}",
            took is not None,
            f"not within the {self.ttl} s cache TTL + {TTL_MARGIN_SECONDS} s",
        )
        report.check(
            f"ai_service {what} within {EVENT_SECONDS} s (settings.updated, not the TTL)",
            took is not None and took < EVENT_SECONDS,
            "only the TTL ended the cached value" if took is not None else "never",
        )


def answers(response: httpx.Response, status: int, code: str) -> bool:
    return response.status_code == status and body_of(response, status).get("code") == code


def turn_started(response: httpx.Response) -> bool:
    return response.status_code == 200 and "event: message.start" in response.text


# --------------------------------------------------------------------------- the checks


def check_tryon(editor: Editor, defaults: dict[str, Any]) -> None:
    report = editor.report
    response = editor.quota()
    report.require(
        f"customer GET /ai/v1/tryon/quota: 200, {defaults[IMAGE_QUOTA]} images left "
        "(fills ai_service's cache with the defaults)",
        body_of(response).get("image_remaining") == defaults[IMAGE_QUOTA],
        describe(response),
    )
    quota = 2 if defaults[IMAGE_QUOTA] != 2 else 3
    editor.change(
        IMAGE_QUOTA,
        quota,
        lambda: body_of(editor.quota()).get("image_remaining") == quota,
        f"gives {quota} images left",
    )
    editor.change(
        TRYON_ENABLED,
        False,
        lambda: answers(editor.quota(), 503, "FEATURE_DISABLED"),
        "switches try-on off: quota answers 503 FEATURE_DISABLED",
    )
    editor.change(
        TRYON_ENABLED,
        True,
        lambda: editor.quota().status_code == 200,
        "switches try-on back on: quota answers 200",
    )


def check_chat(editor: Editor, defaults: dict[str, Any]) -> None:
    report = editor.report
    response = editor.ai("POST", "/chat/conversations", json={})
    editor.conversation = body_of(response, 201).get("id", "")
    report.require(
        "customer POST /ai/v1/chat/conversations: 201",
        bool(editor.conversation),
        describe(response),
    )
    response = editor.send()
    report.require(
        f"a message under the default limit ({defaults[CHAT_LIMIT]}) starts a turn: 200 "
        "message.start (fills the cache)",
        turn_started(response),
        describe(response),
    )
    limit = editor.used()
    editor.change(
        CHAT_LIMIT,
        limit,
        lambda: answers(editor.send(), 429, "CHAT_LIMIT_REACHED"),
        f"refuses the next message at {limit}: 429 CHAT_LIMIT_REACHED",
    )
    limit = editor.used() + 1  # stale sends while the cache held the old limit counted too
    editor.change(
        CHAT_LIMIT,
        limit,
        lambda: turn_started(editor.send()),
        f"accepts one more message at {limit}: 200 message.start",
    )


def restore(editor: Editor, defaults: dict[str, Any]) -> None:
    report = editor.report
    for key in KEYS:
        response = editor.put(key, defaults[key])
        report.check(
            f"{key} put back to its default {defaults[key]!r}",
            body_of(response).get("value") == defaults[key],
            describe(response),
        )
    response = editor.client.get(
        f"{editor.stack.core}{API}/admin/settings/{CHAT_LIMIT}/history",
        headers=bearer(editor.admin_token),
    )
    items = body_of(response).get("items", [])
    report.check(
        f"{CHAT_LIMIT} history: the Admin's 3 changes, newest first",
        len(items) == 3
        and items[0]["value"] == defaults[CHAT_LIMIT]
        and all((i.get("actor") or {}).get("id") == editor.stack.admin.id for i in items),
        describe(response),
    )


def check_settings(report: Report, stack: Stack, client: httpx.Client) -> None:
    ttl = cache_ttl()
    report.check(f"ai_service's settings cache TTL read from its code: {ttl} s", ttl > 0, ttl)
    editor = Editor(
        report,
        client,
        stack,
        sign_in(report, client, stack, stack.admin),
        sign_in(report, client, stack, stack.customer),
        ttl,
    )
    defaults = editor.defaults()
    check_tryon(editor, defaults)
    check_chat(editor, defaults)
    restore(editor, defaults)


def main(argv: list[str] | None = None) -> int:
    return run(argv, __doc__, "mirra-e2e-settings-", check_settings)


if __name__ == "__main__":
    sys.exit(main())

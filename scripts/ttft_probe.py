#!/usr/bin/env python3
"""Time to the first token of the assistant (NFR03: p95 under 3 s on staging; B9 exit criteria).

Sends N chat turns to `/ai/v1/chat/conversations/{id}/messages`, each in a new conversation,
reads the Server-Sent Events as they arrive (httpx streaming) and records, per turn, the time
from sending the request to the first `token` event, and to the end of the stream
(`message.end`). Prints one line per turn, then p50 and p95, and exits 1 when the p95 of the
first token is not under the threshold or a turn failed.

k6 (load/chat.js) reads each answer to its end, so it cannot see the first token; this probe
can. Run it alone (no other load) for the NFR03 figure, or beside load/chat.js to see the first
token under load.

Every turn calls the real chat model, so every request costs money: start with `-n 1`.

Who chats: a Customer's access token (`--token` or MIRRA_TOKEN; it lasts 15 minutes) or, by
default, guests: one guest session per 20 turns (chat.guest_session_limit). The service under
test needs CHAT_GUEST_SESSIONS_PER_IP_HOUR high enough for N / 20 sessions and
RATE_LIMIT_PER_MINUTE high enough (see load/README.md).

Run from the repo root (httpx comes with ai_service's environment):
    uv run --project ai_service python scripts/ttft_probe.py --base-url https://staging.example

with `-n 1` first, then `-n 30` (one turn at a time) for the NFR03 figure.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import os
import random
import sys
import time
from dataclasses import dataclass

import httpx

GUEST_SESSION_TURNS = 20  # chat.guest_session_limit (B5 7-2)

QUESTIONS = [
    "Tìm giúp mình đầm dự tiệc khoảng 1 triệu",
    "Shop đổi trả trong bao lâu?",
    "Có áo sơ mi màu trắng không?",
    "Mình cao 1m60 nặng 50kg thì mặc size gì?",
    "Gợi ý chân váy mặc đi làm",
    "Phí giao hàng tính thế nào?",
]


@dataclass
class Turn:
    index: int
    first_token: float | None = None  # seconds
    first_event: str | None = None  # the first event that was not a ping
    total: float | None = None
    error: str | None = None


class Chat:
    """The chat routes of B5 4-1 for one actor."""

    def __init__(self, client: httpx.AsyncClient, base: str, token: str | None) -> None:
        self._client = client
        self._base = f"{base.rstrip('/')}/ai/v1/chat"
        self._token = token
        self._guest: str | None = None
        self._guest_turns = 0
        self._lock = asyncio.Lock()

    async def headers(self) -> dict[str, str]:
        if self._token:
            return {"Authorization": f"Bearer {self._token}"}
        async with self._lock:
            if self._guest is None or self._guest_turns >= GUEST_SESSION_TURNS:
                res = await self._client.post(f"{self._base}/guest-sessions")
                res.raise_for_status()
                self._guest = res.json()["guest_session_id"]
                self._guest_turns = 0
            self._guest_turns += 1
            return {"X-Guest-Session": self._guest}

    async def turn(self, index: int, content: str) -> Turn:
        result = Turn(index)
        try:
            headers = await self.headers()
            res = await self._client.post(f"{self._base}/conversations", json={}, headers=headers)
            res.raise_for_status()
            url = f"{self._base}/conversations/{res.json()['id']}/messages"
            started = time.perf_counter()
            async with self._client.stream(
                "POST", url, json={"content": content}, headers=headers
            ) as stream:
                if stream.status_code != 200:
                    await stream.aread()
                    result.error = f"HTTP {stream.status_code}: {stream.text[:200]}"
                    return result
                async for event, data in sse_events(stream):
                    if result.first_event is None:
                        result.first_event = event
                    if event == "token" and result.first_token is None:
                        result.first_token = time.perf_counter() - started
                    elif event == "error":
                        result.error = f"error event: {data[:200]}"
                    elif event == "message.end":
                        break
            result.total = time.perf_counter() - started
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            result.error = f"{type(exc).__name__}: {exc}"
        return result


async def sse_events(stream: httpx.Response):
    """(event, data) pairs of a text/event-stream; comment lines (pings) are skipped."""
    event, data = "message", []
    async for line in stream.aiter_lines():
        if line == "":
            if data or event != "message":
                yield event, "\n".join(data)
            event, data = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())


def percentile(values: list[float], share: float) -> float:
    """Nearest-rank percentile, as k6 and the agent evaluation report it."""
    ordered = sorted(values)
    rank = max(1, math.ceil(share * len(ordered)))
    return ordered[rank - 1]


async def run(args: argparse.Namespace) -> int:
    token = args.token or os.environ.get("MIRRA_TOKEN") or None
    timeout = httpx.Timeout(args.timeout, connect=10.0)
    limits = httpx.Limits(max_connections=args.concurrency + 2)
    async with httpx.AsyncClient(
        timeout=timeout, limits=limits, verify=not args.insecure
    ) as client:
        chat = Chat(client, args.base_url, token)
        gate = asyncio.Semaphore(args.concurrency)
        rng = random.Random(args.seed)
        questions = [args.message] if args.message else QUESTIONS

        async def one(index: int) -> Turn:
            async with gate:
                turn = await chat.turn(index, rng.choice(questions))
                print(describe(turn), flush=True)
                if args.pause:
                    await asyncio.sleep(args.pause)
                return turn

        turns = await asyncio.gather(*(one(i) for i in range(1, args.requests + 1)))

    firsts = [t.first_token for t in turns if t.first_token is not None]
    totals = [t.total for t in turns if t.total is not None and t.error is None]
    failed = [t for t in turns if t.error]
    without = [t for t in turns if t.error is None and t.first_token is None]
    print()
    print(f"turns: {len(turns)}, failed: {len(failed)}, without a token event: {len(without)}")
    if without:
        kinds = sorted({t.first_event or "nothing" for t in without})
        print(f"  (those started with: {', '.join(kinds)}; e.g. a confirmation card)")
    if not firsts:
        print("no first token measured")
        return 1
    p50, p95 = percentile(firsts, 0.50), percentile(firsts, 0.95)
    print(f"first token: p50 {p50:.2f} s, p95 {p95:.2f} s, max {max(firsts):.2f} s")
    if totals:
        print(
            f"whole turn:  p50 {percentile(totals, 0.50):.2f} s, "
            f"p95 {percentile(totals, 0.95):.2f} s"
        )
    passed = p95 < args.threshold and not failed
    verdict = "PASS" if passed else "FAIL"
    print(f"NFR03 (first token p95 < {args.threshold:g} s): {verdict}")
    return 0 if passed else 1


def describe(turn: Turn) -> str:
    if turn.error:
        return f"#{turn.index:>3}  error  {turn.error}"
    first = f"{turn.first_token:.2f} s" if turn.first_token is not None else "  -   "
    return f"#{turn.index:>3}  first token {first}  whole turn {turn.total:.2f} s"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Measure the time to the first token of the assistant (NFR03).",
        epilog="Every request is a real, paid chat turn. Never point it at production.",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("BASE_URL", "http://127.0.0.1:8001"),
        help="origin serving /ai/v1 (default: BASE_URL or http://127.0.0.1:8001)",
    )
    parser.add_argument("-n", "--requests", type=int, default=20, help="turns to send (20)")
    parser.add_argument(
        "-c", "--concurrency", type=int, default=1, help="turns in flight at once (1)"
    )
    parser.add_argument(
        "--token", help="a Customer's access token (default: MIRRA_TOKEN, else guests)"
    )
    parser.add_argument("--message", help="send this text every time instead of the sample set")
    parser.add_argument(
        "--threshold", type=float, default=3.0, help="p95 bound in seconds (3, NFR03)"
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=1.0,
        help="seconds between turns of one worker (1)",
    )
    parser.add_argument("--timeout", type=float, default=90.0, help="read timeout, s (90)")
    parser.add_argument("--seed", type=int, default=7, help="question order seed (7)")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="skip TLS verification (self-signed staging)",
    )
    args = parser.parse_args(argv)
    if args.requests < 1 or args.concurrency < 1:
        parser.error("--requests and --concurrency must be at least 1")
    return args


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    sys.exit(main())

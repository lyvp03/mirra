#!/usr/bin/env python3
"""End-to-end check of identity (roadmap C1, UC01-UC03; test E2E of docs/plans/c1-identity.md).

Starts core-api (:8000), core-worker and ai_service's dev app (:8001, fake core and try-on
providers) with their own virtualenv interpreters, points ai_service's JWKS_URL at core, and walks
through the life of an account over HTTP.

Needs `docker compose up -d`, `uv sync` in both services and the signing key written by
scripts/dev_keys.py. Throwaway data only: Postgres database `mirra_test` (core.users is
TRUNCATED), Redis database 13 (FLUSHED) and a temporary mail folder. The settings of paid and
remote services are blanked, so nothing leaves this machine.

Run from the repo root:
    uv run --offline --no-sync --project core_api python scripts/e2e_identity.py [--work-dir DIR]

Prints one line per check; exits 1 if any check fails. Service logs and mails of a failed run
are kept, in the folder printed at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import asyncpg
import httpx
import redis

ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = ROOT / "core_api"
AI_DIR = ROOT / "ai_service"
PRIVATE_KEY = ROOT / ".dev-keys" / "private.pem"

CORE_PORT, AI_PORT = 8000, 8001
CORE_ROOT = f"http://127.0.0.1:{CORE_PORT}"
AI_ROOT = f"http://127.0.0.1:{AI_PORT}"
CORE = f"{CORE_ROOT}/api/v1"
AI = f"{AI_ROOT}/ai/v1"
JWKS_URL = f"{CORE}/.well-known/jwks.json"
WEB_URL = "http://localhost:3000"

CORE_DATABASE_URL = "postgresql+asyncpg://mirra_core:mirra_core_dev@127.0.0.1:5432/mirra_test"
AI_DATABASE_URL = "postgresql+asyncpg://mirra_ai:mirra_ai_dev@127.0.0.1:5432/mirra_test"
REDIS_URL = "redis://127.0.0.1:6379/13"
EMAIL_STREAM, EMAIL_GROUP, DEAD_STREAM = "mirra:jobs:email", "core-worker", "mirra:dead"

COOKIE = "mirra_refresh"
COOKIE_PATH = "/api/v1/auth"
REFRESH_MAX_AGE = 7 * 24 * 3600  # B5 2-1

# Environment variables win over the services' .env files.
OFFLINE = {
    "OPENAI_API_KEY": "",
    "GEMINI_API_KEY": "",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
    "LANGSMITH_TRACING": "false",
    "LANGCHAIN_TRACING_V2": "false",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "",
    "NO_PROXY": "127.0.0.1,localhost",
    "ENV": "dev",
    "LOG_LEVEL": "INFO",
    "REDIS_URL": REDIS_URL,
    "WEB_ORIGIN": WEB_URL,
    "PYTHONUTF8": "1",
    "PYTHONUNBUFFERED": "1",
}


class Abort(Exception):
    """A check that later steps depend on failed."""


class Report:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, name: str, ok: bool, detail: object = "") -> bool:
        if ok:
            self.passed += 1
            print(f"PASS  {name}", flush=True)
        else:
            self.failed += 1
            print(f"FAIL  {name}: {detail}", flush=True)
        return ok

    def require(self, name: str, ok: bool, detail: object = "") -> None:
        if not self.check(name, ok, detail):
            raise Abort

    def response(
        self, name: str, response: httpx.Response, status: int, code: str | None = None
    ) -> bool:
        ok = response.status_code == status and (code is None or _code(response) == code)
        return self.check(name, ok, _describe(response))


def _code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("code") if isinstance(body, dict) else None


def _describe(response: httpx.Response) -> str:
    return f"HTTP {response.status_code} {response.text[:300]}"


# --------------------------------------------------------------------------- processes


def interpreter(service_dir: Path) -> Path:
    scripts = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
    return service_dir / ".venv" / scripts


def child_env(**values: str) -> dict[str, str]:
    inherited = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "VIRTUAL_ENV"}}
    return inherited | OFFLINE | values


def core_env(outbox: Path) -> dict[str, str]:
    return child_env(
        DATABASE_URL=CORE_DATABASE_URL,
        JWT_PRIVATE_KEY_PATH=str(PRIVATE_KEY),
        JWT_PREVIOUS_PUBLIC_KEY_PATHS="[]",
        PUBLIC_WEB_URL=WEB_URL,
        RATE_LIMIT_PER_MINUTE="300",
        AUTH_RATE_LIMIT_PER_MINUTE="20",
        SMTP_HOST="",
        SMTP_USER="",
        SMTP_PASSWORD="",
        EMAIL_OUTBOX_DIR=str(outbox),
        ADMIN_EMAIL="",
        ADMIN_PASSWORD="",
    )


def ai_env() -> dict[str, str]:
    return child_env(
        DATABASE_URL=AI_DATABASE_URL,
        JWKS_URL=JWKS_URL,
        JWT_ISSUER="mirra-core",
        JWT_AUDIENCE="mirra-ai",
        CORE_API_BASE_URL="",  # the dev app then serves the fake core, whatever .env says
        MINIO_ENDPOINT="127.0.0.1:9000",
        MINIO_PUBLIC_ENDPOINT="",
        MINIO_ACCESS_KEY="mirra_minio",
        MINIO_SECRET_KEY="mirra_minio_dev",
        MINIO_SECURE="false",
        PHOTO_MODERATION="off",
        RATE_LIMIT_PER_MINUTE="120",
        PORT=str(AI_PORT),
    )


class Service:
    def __init__(
        self,
        name: str,
        service_dir: Path,
        args: list[str],
        env: dict[str, str],
        log_dir: Path,
    ) -> None:
        self.name = name
        self.log = log_dir / f"{name}.log"
        self._command = [str(interpreter(service_dir)), *args]
        self._cwd = service_dir
        self._env = env
        self._process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        with self.log.open("wb") as output:  # the child keeps its own handle
            self._process = subprocess.Popen(
                self._command,
                cwd=self._cwd,
                env=self._env,
                stdout=output,
                stderr=subprocess.STDOUT,
            )

    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def log_text(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> None:
        if self._process is None or self._process.poll() is not None:
            return
        if sys.platform == "win32":
            # The venv python.exe starts the real interpreter as its child: end the whole tree.
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(self._process.pid)],
                capture_output=True,
                check=False,
            )
        else:
            self._process.kill()
        self._process.wait(timeout=30)


def port_in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return True
    with socket.socket() as probe:
        if sys.platform != "win32":
            # Connections closed a moment ago (TIME_WAIT) hold the port for a minute on Linux; a
            # server may bind over them, as uvicorn does. Windows would let it take a live port.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def wait_until(condition, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)
    return True


def wait_healthy(client: httpx.Client, service: Service, url: str) -> str:
    """Empty when healthy, else why not."""
    last = "no answer"

    def ready() -> bool:
        nonlocal last
        if not service.alive():
            return True
        try:
            response = client.get(url, timeout=5)
        except httpx.HTTPError as exc:
            last = repr(exc)
            return False
        last = _describe(response)
        return response.status_code == 200

    if wait_until(ready, 90) and service.alive():
        return ""
    return f"{last}; end of {service.log.name}:\n{service.log_text()[-3000:]}"


# --------------------------------------------------------------------------- set-up


def preflight(report: Report) -> None:
    for path in (interpreter(CORE_DIR), interpreter(AI_DIR), PRIVATE_KEY):
        if not path.is_file():
            report.require(f"{path} exists", False, "run `uv sync` / scripts/dev_keys.py")
    for port in (CORE_PORT, AI_PORT):
        report.require(
            f"port {port} is free",
            not port_in_use(port),
            "stop whatever listens on it first",
        )


def migrate(report: Report, name: str, service_dir: Path, env: dict[str, str]) -> None:
    result = run_command(service_dir, ["-m", "alembic", "upgrade", "head"], env)
    report.require(
        f"{name}: schema in mirra_test is at head",
        result.returncode == 0,
        result.stdout[-3000:],
    )


def run_command(
    service_dir: Path, args: list[str], env: dict[str, str], timeout: float = 120
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(interpreter(service_dir)), *args],
        cwd=service_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


async def truncate_users() -> None:
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        await connection.execute("TRUNCATE core.users CASCADE")
    finally:
        await connection.close()


# --------------------------------------------------------------------------- helpers


@dataclass(frozen=True)
class RefreshCookie:
    value: str
    attributes: dict[str, str]  # lower-case names


def refresh_cookie(response: httpx.Response) -> RefreshCookie | None:
    for header in response.headers.get_list("set-cookie"):
        first, *rest = header.split(";")
        name, _, value = first.strip().partition("=")
        if name == COOKIE:
            attributes = {}
            for part in rest:
                key, _, text = part.strip().partition("=")
                attributes[key.lower()] = text
            return RefreshCookie(value.strip('"'), attributes)
    return None


def cookie_cleared(response: httpx.Response) -> bool:
    cookie = refresh_cookie(response)
    return cookie is not None and cookie.value == "" and cookie.attributes.get("max-age") == "0"


def cookie_problems(cookie: RefreshCookie) -> list[str]:
    attributes = cookie.attributes
    wanted = {
        "HttpOnly": "httponly" in attributes,
        "Secure": "secure" in attributes,
        "SameSite=Strict": attributes.get("samesite", "").lower() == "strict",
        f"Path={COOKIE_PATH}": attributes.get("path") == COOKIE_PATH,
        f"Max-Age={REFRESH_MAX_AGE}": attributes.get("max-age") == str(REFRESH_MAX_AGE),
    }
    return [name for name, present in wanted.items() if not present]


def _b64decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def claims(token: str) -> dict:
    return json.loads(_b64decode(token.split(".")[1]))


def forge_admin(token: str) -> str:
    """The same header and signature around a payload that claims the Admin role."""
    header, _, signature = token.split(".")
    payload = json.dumps(claims(token) | {"role": "ADMIN"}).encode()
    return f"{header}.{base64.urlsafe_b64encode(payload).rstrip(b'=').decode()}.{signature}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@dataclass
class Outbox:
    directory: Path
    seen: set[Path] = field(default_factory=set)

    def next_link(self, to: str) -> str | None:
        """The link of the next unread mail to `to`, waiting for the worker to write it."""
        found: list[str] = []

        def arrived() -> bool:
            for path in sorted(self.directory.glob("*.html")):
                if path in self.seen:
                    continue
                text = path.read_text(encoding="utf-8")
                if f"<!-- to: {to}\n" not in text or "</html>" not in text:
                    continue
                self.seen.add(path)
                match = re.search(r'href="([^"]+)"', text)
                found.append(html.unescape(match.group(1)) if match else "")
                return True
            return False

        wait_until(arrived, 30)
        return found[0] if found else None


@dataclass
class Run:
    report: Report
    client: httpx.Client
    outbox: Outbox
    email: str = field(default_factory=lambda: f"e2e-{secrets.token_hex(4)}@example.com")
    password: str = field(default_factory=lambda: secrets.token_urlsafe(12))

    def post(
        self, url: str, *, body: object = None, token: str = "", refresh: str = ""
    ) -> httpx.Response:
        headers = bearer(token) if token else {}
        if refresh:
            headers["Cookie"] = f"{COOKIE}={refresh}"
        self.client.cookies.clear()  # every cookie sent here is chosen explicitly
        return self.client.post(url, json=body, headers=headers)

    def get(self, url: str, token: str = "") -> httpx.Response:
        self.client.cookies.clear()
        return self.client.get(url, headers=bearer(token) if token else {})

    def sign_in(self, email: str, password: str) -> httpx.Response:
        return self.post(f"{CORE}/auth/login", body={"email": email, "password": password})

    def refresh(self, cookie: str) -> httpx.Response:
        return self.post(f"{CORE}/auth/refresh", refresh=cookie)

    def session(self, name: str, response: httpx.Response) -> tuple[str, RefreshCookie]:
        """Access token and refresh cookie of a sign-in or refresh answer; aborts without them."""
        cookie = refresh_cookie(response)
        self.report.require(
            name,
            response.status_code == 200 and cookie is not None and bool(cookie.value),
            _describe(response),
        )
        assert cookie is not None
        return response.json()["access_token"], cookie

    def mailed_token(self, what: str, page: str) -> str:
        link = self.outbox.next_link(self.email)
        self.report.require(
            f"worker writes the {what} mail to the outbox",
            link is not None,
            "no mail within 30 s",
        )
        assert link is not None
        parts = urlsplit(link)
        token = parse_qs(parts.query).get("token", [""])[0]
        self.report.require(
            f"{what} link points at {WEB_URL}/{page} and has a token",
            f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{WEB_URL}/{page}"
            and len(token) >= 32,
            link,
        )
        return token


# --------------------------------------------------------------------------- the checks


def check_registration(run: Run) -> tuple[str, str]:
    """Register, then sign in before verifying. Returns the unverified session."""
    report = run.report
    response = run.post(
        f"{CORE}/auth/register",
        body={
            "full_name": "Nguyễn Thị Thử",
            "email": run.email,
            "password": run.password,
            "accept_terms": True,
        },
    )
    body = response.json() if response.status_code == 201 else {}
    report.require(
        "register: 201, an unverified customer",
        body.get("role") == "CUSTOMER" and body.get("email_verified") is False,
        _describe(response),
    )
    token = run.mailed_token("verification", "verify-email")

    response = run.sign_in(run.email, run.password)
    access, cookie = run.session("sign in before verifying: 200 with a refresh cookie", response)
    problems = cookie_problems(cookie)
    report.check(
        "refresh cookie: HttpOnly, Secure, SameSite=Strict, Path, 7 days",
        not problems,
        f"missing {problems}: {cookie.attributes}",
    )
    report.check(
        "sign-in answer is not cacheable",
        response.headers.get("cache-control") == "no-store",
        response.headers.get("cache-control"),
    )
    report.check(
        "unverified token says email_verified false",
        claims(access)["email_verified"] is False,
        claims(access),
    )
    report.response(
        "ai_service refuses try-on for the unverified token: EMAIL_NOT_VERIFIED",
        run.get(f"{AI}/tryon/consent", access),
        403,
        "EMAIL_NOT_VERIFIED",
    )
    report.response(
        "verify e-mail with the mailed token: 204",
        run.post(f"{CORE}/auth/verify-email", body={"token": token}),
        204,
    )
    return access, cookie.value


def check_verified_session(run: Run, old_refresh: str) -> tuple[str, str, str]:
    """Refresh and use the new token at both services. Returns access, old and new cookie."""
    report = run.report
    access, cookie = run.session("refresh after verifying: 200", run.refresh(old_refresh))
    report.check("refresh rotates the cookie", cookie.value != old_refresh, "same value")
    report.check(
        "new token says email_verified true",
        claims(access)["email_verified"] is True,
        claims(access),
    )
    me = run.get(f"{CORE}/me", access)
    report.check(
        "core GET /me shows the verified account",
        me.status_code == 200
        and me.json()["email"] == run.email
        and me.json()["email_verified"] is True,
        _describe(me),
    )
    check_tryon(run, access)
    return access, old_refresh, cookie.value


def check_tryon(run: Run, access: str) -> None:
    report = run.report
    response = run.get(f"{AI}/tryon/consent", access)
    consent = response.json() if response.status_code == 200 else {}
    report.require(
        "ai_service accepts the token: GET consent 200, not accepted yet",
        consent.get("accepted") is False and bool(consent.get("terms_version")),
        _describe(response),
    )
    report.response(
        "ai_service POST consent with the current terms version: 204",
        run.post(
            f"{AI}/tryon/consent",
            body={"terms_version": consent["terms_version"]},
            token=access,
        ),
        204,
    )
    response = run.get(f"{AI}/tryon/consent", access)
    report.check(
        "ai_service GET consent: accepted",
        response.status_code == 200 and response.json()["accepted"] is True,
        _describe(response),
    )
    response = run.get(f"{AI}/tryon/quota", access)
    quota = response.json() if response.status_code == 200 else {}
    report.check(
        "ai_service GET quota: 200 with remaining counts",
        all(isinstance(quota.get(k), int) for k in ("image_remaining", "video_remaining"))
        and bool(quota.get("reset_at")),
        _describe(response),
    )


def check_tampered_token(run: Run, access: str) -> None:
    forged = forge_admin(access)
    for name, url in (
        ("core GET /me", f"{CORE}/me"),
        ("ai_service GET consent", f"{AI}/tryon/consent"),
        ("ai_service GET admin/conversations", f"{AI}/admin/conversations"),
    ):
        run.report.response(
            f"tampered token (role changed to ADMIN) refused by {name}: 401",
            run.get(url, forged),
            401,
            "UNAUTHENTICATED",
        )


def check_replay(run: Run, rotated: str, current: str) -> None:
    response = run.refresh(rotated)
    run.report.response(
        "replaying the rotated refresh token: 401", response, 401, "UNAUTHENTICATED"
    )
    run.report.check(
        "the refused refresh clears the cookie",
        cookie_cleared(response),
        response.headers.get_list("set-cookie"),
    )
    run.report.response(
        "the replay ended the session: the newest refresh token gets 401",
        run.refresh(current),
        401,
        "UNAUTHENTICATED",
    )


def check_password_reset(run: Run) -> None:
    report = run.report
    _, before = run.session(
        "sign in again with the first password", run.sign_in(run.email, run.password)
    )
    report.response(
        "forgot password: 202",
        run.post(f"{CORE}/auth/password/forgot", body={"email": run.email}),
        202,
    )
    token = run.mailed_token("password reset", "reset-password")
    old_password, run.password = run.password, secrets.token_urlsafe(12)
    report.response(
        "reset the password with the mailed token: 204",
        run.post(
            f"{CORE}/auth/password/reset",
            body={"token": token, "new_password": run.password},
        ),
        204,
    )
    report.response(
        "the reset ended the earlier session: 401",
        run.refresh(before.value),
        401,
        "UNAUTHENTICATED",
    )
    report.response(
        "old password refused: INVALID_CREDENTIALS",
        run.sign_in(run.email, old_password),
        401,
        "INVALID_CREDENTIALS",
    )


def check_admin(run: Run, customer_access: str, env: dict[str, str]) -> None:
    report = run.report
    email = f"admin-{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(12)
    result = run_command(
        CORE_DIR,
        ["-m", "core_api.workers", "create-admin"],
        env | {"ADMIN_EMAIL": email, "ADMIN_PASSWORD": password},
    )
    report.require(
        "`core_api.workers create-admin` creates the Admin",
        result.returncode == 0 and "Admin account created" in result.stdout,
        f"exit {result.returncode}: {result.stdout[-2000:]}",
    )
    access, _ = run.session("the Admin signs in", run.sign_in(email, password))
    report.check(
        "the Admin token has role ADMIN",
        claims(access)["role"] == "ADMIN",
        claims(access),
    )
    response = run.get(f"{AI}/admin/conversations", access)
    report.check(
        "ai_service GET admin/conversations opens for the Admin: 200",
        response.status_code == 200 and "items" in response.json(),
        _describe(response),
    )
    report.response(
        "ai_service GET admin/conversations refuses a customer: 403",
        run.get(f"{AI}/admin/conversations", customer_access),
        403,
        "FORBIDDEN",
    )


def check_sign_out(run: Run, access: str, refresh: str) -> None:
    response = run.post(f"{CORE}/auth/logout", token=access, refresh=refresh)
    run.report.response("sign out: 204", response, 204)
    run.report.check(
        "sign out clears the cookie",
        cookie_cleared(response),
        response.headers.get_list("set-cookie"),
    )
    run.report.response(
        "the signed-out refresh token is refused: 401",
        run.refresh(refresh),
        401,
        "UNAUTHENTICATED",
    )


def check_mail_stream(run: Run, queue: redis.Redis) -> None:
    wait_until(lambda: queue.xlen(EMAIL_STREAM) == 0, 15)
    groups = {g["name"]: g for g in queue.xinfo_groups(EMAIL_STREAM)}
    group = groups.get(EMAIL_GROUP, {})
    run.report.check(
        f"both mail jobs went through {EMAIL_STREAM} and none is pending",
        group.get("entries-read") == 2 and group.get("pending") == 0,
        groups,
    )
    left = queue.xrange(EMAIL_STREAM)
    run.report.check(
        f"no mail parameters remain in {EMAIL_STREAM}",
        not left,
        f"{len(left)} entries left, ids {[entry[0] for entry in left]}",
    )
    dead = queue.xlen(DEAD_STREAM)
    run.report.check("no dead letters", dead == 0, f"{dead} in {DEAD_STREAM}")
    mails = list(run.outbox.directory.glob("*.html"))
    run.report.check("exactly two mails were sent", len(mails) == 2, [m.name for m in mails])


def check_services(report: Report, services: list[Service]) -> None:
    for service in services:
        report.check(
            f"{service.name} is still running",
            service.alive(),
            service.log_text()[-3000:],
        )
        errors = [
            line
            for line in service.log_text().splitlines()
            if " ERROR " in line or line.startswith(("ERROR", "Traceback"))
        ]
        report.check(f"{service.name} logged no error", not errors, "\n".join(errors[:10]))


def check_flow(run: Run, env: dict[str, str]) -> None:
    response = run.get(JWKS_URL)
    keys = response.json().get("keys", []) if response.status_code == 200 else []
    run.report.require(
        "core publishes its RS256 key at the JWKS URL",
        len(keys) == 1 and keys[0].get("alg") == "RS256",
        _describe(response),
    )
    _, first_refresh = check_registration(run)
    access, rotated, current = check_verified_session(run, first_refresh)
    check_tampered_token(run, access)
    check_replay(run, rotated, current)
    check_password_reset(run)
    access, cookie = run.session("new password accepted: 200", run.sign_in(run.email, run.password))
    check_admin(run, access, env)
    check_sign_out(run, access, cookie.value)


# --------------------------------------------------------------------------- run


def execute(report: Report, run_dir: Path, services: list[Service]) -> None:
    """Appends to `services` what it starts, so the caller can stop them whatever happens."""
    outbox = run_dir / "outbox"
    outbox.mkdir()
    environment = core_env(outbox)
    preflight(report)
    migrate(report, "core_api", CORE_DIR, environment)
    migrate(report, "ai_service", AI_DIR, ai_env())
    asyncio.run(truncate_users())
    with redis.Redis.from_url(REDIS_URL, decode_responses=True) as queue:
        queue.flushdb()
        report.check("throwaway data reset (core.users, Redis database 13)", True)
        core_api = [
            *("-m", "uvicorn", "core_api.main:create_app", "--factory"),
            *("--host", "127.0.0.1", "--port", str(CORE_PORT)),
        ]
        planned = [
            Service("core-api", CORE_DIR, core_api, environment, run_dir),
            Service(
                "core-worker",
                CORE_DIR,
                ["-m", "core_api.workers"],
                environment,
                run_dir,
            ),
            Service(
                "ai-service",
                AI_DIR,
                ["-m", "ai_service.eval.dev_app"],
                ai_env(),
                run_dir,
            ),
        ]
        with httpx.Client(timeout=30, trust_env=False) as client:
            for service in planned:
                services.append(service)
                service.start()
            for service, url in ((planned[0], CORE_ROOT), (planned[2], AI_ROOT)):
                problem = wait_healthy(client, service, f"{url}/health")
                report.require(f"{service.name} is healthy on {url}", not problem, problem)
            run = Run(report, client, Outbox(outbox))
            check_flow(run, environment)
            check_mail_stream(run, queue)
        check_services(report, services)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        help="parent folder for logs and mails; kept after the run (default: temporary)",
    )
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.work_dir:
        args.work_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="mirra-e2e-", dir=args.work_dir))

    report = Report()
    services: list[Service] = []
    try:
        execute(report, run_dir, services)
    except Abort:
        print("Stopped: later checks depend on the failed one.")
    except (
        OSError,
        KeyError,
        ValueError,
        httpx.HTTPError,
        redis.RedisError,
        asyncpg.PostgresError,
        subprocess.SubprocessError,
    ):
        # Reported as a failed check; anything else ends the run with its own traceback.
        report.check("the run completed", False, traceback.format_exc())
    finally:
        for service in reversed(services):
            service.stop()
        if services:
            ports = (CORE_PORT, AI_PORT)
            released = wait_until(lambda: not any(map(port_in_use, ports)), 15)
            report.check("every started process is stopped, ports are free", released, ports)

    print(f"\n{report.passed} passed, {report.failed} failed")
    if report.failed or args.work_dir:
        print(f"Logs and mails: {run_dir}")
    else:
        shutil.rmtree(run_dir)
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())

"""ID-01, ID-08, ID-09 (without services): account rules, one-time tokens, access tokens, the
mail adapters and how they are chosen."""

from __future__ import annotations

import asyncio
import ssl
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from pydantic import ValidationError
from tests.conftest import build_prod_settings, build_settings, new_key_pem

from core_api.adapters import email as email_module
from core_api.adapters.email import (
    SUBJECTS,
    OutboxEmailSender,
    SmtpEmailSender,
    TemplateRenderer,
)
from core_api.adapters.passwords import HASH_THREADS, Argon2Hasher
from core_api.composition import create_email_sender, create_signer
from core_api.core.db import create_engine
from core_api.core.errors import AppError
from core_api.core.security import Rs256Signer, key_id
from core_api.domain.accounts import EmailTemplate, PasswordPolicy, TokenKind, normalise_email
from core_api.domain.roles import Role
from core_api.domain.tokens import OneTimeTokenService, TokenRejected, TokenRejection, hash_token
from core_api.main import create_app
from core_api.schemas.identity import EmailIn

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


@dataclass
class Row:
    user_id: UUID
    kind: str
    token_hash: str
    expires_at: datetime
    used_at: datetime | None = None


class MemoryStore:
    def __init__(self) -> None:
        self.rows: list[Row] = []

    async def add_token(self, user_id, kind, token_hash, expires_at) -> None:
        self.rows.append(Row(user_id, kind, token_hash, expires_at))

    async def get_by_hash(self, token_hash):
        return next((r for r in self.rows if r.token_hash == token_hash), None)


@pytest.mark.parametrize(("password", "strong"), [("1234567", False), ("12345678", True)])
def test_id01_a_password_needs_eight_characters(password: str, strong: bool) -> None:
    assert PasswordPolicy().is_strong_enough(password) is strong


def test_id01_emails_are_lower_case() -> None:
    assert normalise_email("  Lan.Nguyen@Example.COM ") == "lan.nguyen@example.com"


@pytest.mark.parametrize(
    ("kind", "lifetime"),
    [
        (TokenKind.REFRESH, timedelta(days=7)),
        (TokenKind.VERIFY_EMAIL, timedelta(hours=24)),
        (TokenKind.RESET_PASSWORD, timedelta(minutes=30)),
    ],
)
async def test_id01_a_token_is_stored_hashed_and_used_once(kind, lifetime) -> None:
    store, owner = MemoryStore(), uuid4()
    service = OneTimeTokenService(store, clock=lambda: NOW)

    raw = await service.issue(owner, kind)

    [row] = store.rows
    assert (row.token_hash, row.expires_at) == (hash_token(raw), NOW + lifetime)
    assert raw not in row.token_hash and len(raw) >= 40
    assert (await service.consume(raw, kind)).user_id == owner
    assert row.used_at == NOW
    with pytest.raises(TokenRejected) as again:
        await service.consume(raw, kind)
    assert (again.value.reason, again.value.user_id) == (TokenRejection.USED, owner)


async def test_id01_other_kind_unknown_and_expired_tokens_are_refused() -> None:
    store, times = MemoryStore(), [NOW]
    service = OneTimeTokenService(store, clock=lambda: times[0])
    raw = await service.issue(uuid4(), TokenKind.RESET_PASSWORD)

    for token, kind in ((raw, TokenKind.VERIFY_EMAIL), ("nothing", TokenKind.RESET_PASSWORD)):
        with pytest.raises(TokenRejected) as refused:
            await service.consume(token, kind)
        assert refused.value.reason is TokenRejection.UNKNOWN

    times[0] = NOW + timedelta(minutes=30)
    with pytest.raises(TokenRejected) as late:
        await service.consume(raw, TokenKind.RESET_PASSWORD)
    assert late.value.reason is TokenRejection.EXPIRED


@dataclass
class Person:
    id: UUID
    role: str = "STAFF"
    email_verified_at: datetime | None = None


def test_id08_the_claims_of_b5(signing_key_pem: bytes) -> None:
    signer, person = Rs256Signer(signing_key_pem), Person(uuid4())

    token = signer.sign_access(person)

    header = jwt.get_unverified_header(token)
    claims = jwt.decode(token, options={"verify_signature": False})
    [key] = signer.jwks()["keys"]
    assert (header["alg"], header["kid"]) == ("RS256", key["kid"])
    assert claims["iss"] == "mirra-core" and claims["aud"] == ["mirra-core", "mirra-ai"]
    assert (claims["role"], claims["email_verified"]) == ("STAFF", False)
    assert claims["exp"] - claims["iat"] == 15 * 60 and claims["jti"]
    assert "d" not in key  # nothing private is published
    user = signer.verify_access(token)
    assert (user.id, user.role, user.email_verified) == (person.id, Role.STAFF, False)


def test_id08_a_replaced_key_stays_valid_while_listed(signing_key_pem: bytes) -> None:
    old, new_pem = Rs256Signer(signing_key_pem), new_key_pem()
    token = old.sign_access(Person(uuid4()))
    old_public = (
        serialization.load_pem_private_key(signing_key_pem, password=None)
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )

    rotated = Rs256Signer(new_pem, [old_public])

    assert rotated.verify_access(token).role is Role.STAFF
    new_key = serialization.load_pem_private_key(new_pem, password=None).public_key()
    kids = [k["kid"] for k in rotated.jwks()["keys"]]
    assert kids == [key_id(new_key), old.jwks()["keys"][0]["kid"]]
    assert jwt.get_unverified_header(rotated.sign_access(Person(uuid4())))["kid"] == kids[0]
    with pytest.raises(AppError):
        Rs256Signer(new_pem).verify_access(token)


@pytest.mark.parametrize("broken", ["", "not.a.token", "tampered", "expired", "other-key"])
def test_id08_other_tokens_are_refused(signing_key_pem: bytes, broken: str) -> None:
    signer = Rs256Signer(signing_key_pem)
    token = broken
    if broken == "tampered":
        head, body, signature = signer.sign_access(Person(uuid4())).split(".")
        token = f"{head}.{body}.{signature[::-1]}"
    elif broken == "expired":
        hour_ago = datetime.now(UTC) - timedelta(hours=1)
        token = Rs256Signer(signing_key_pem, clock=lambda: hour_ago).sign_access(Person(uuid4()))
    elif broken == "other-key":
        token = Rs256Signer(new_key_pem()).sign_access(Person(uuid4()))

    with pytest.raises(AppError) as refused:
        signer.verify_access(token)
    assert refused.value.code == "UNAUTHENTICATED"


async def test_id08_passwords_are_argon2id() -> None:
    hasher = Argon2Hasher()
    stored = await hasher.hash("mật khẩu dài")
    assert stored.startswith("$argon2id$")
    assert await hasher.verify("mật khẩu dài", stored)
    assert not await hasher.verify("mật khẩu khác", stored)
    assert not await hasher.verify("x", "not a hash")


def test_id08_without_a_key_dev_starts_and_production_does_not(tmp_path, signing_key_pem) -> None:
    assert create_signer(build_settings()) is None
    with pytest.raises(RuntimeError, match="No signing key"):
        create_app(build_settings(env="prod"))
    key = tmp_path / "private.pem"
    key.write_bytes(signing_key_pem)
    assert create_signer(build_settings(jwt_private_key_path=str(key))) is not None


def test_id08_accounts_answer_feature_disabled_without_a_key() -> None:
    from fastapi.testclient import TestClient

    with TestClient(create_app(build_settings())) as client:
        response = client.get("/api/v1/.well-known/jwks.json")
    assert (response.status_code, response.json()["code"]) == (503, "FEATURE_DISABLED")


def test_id09_a_mail_escapes_what_users_typed() -> None:
    mail = TemplateRenderer().render(
        EmailTemplate.VERIFY_EMAIL, {"name": "<script>x</script>", "link": "https://m/?token=a"}
    )
    assert mail.subject.startswith("Xác thực email")
    assert "<script>" not in mail.html and "&lt;script&gt;" in mail.html
    assert 'href="https://m/?token=a"' in mail.html


def test_id09_a_missing_value_or_template_is_an_error(monkeypatch) -> None:
    renderer = TemplateRenderer()
    with pytest.raises(Exception, match="link"):
        renderer.render(EmailTemplate.RESET_PASSWORD, {"name": "Lan", "email": "lan@x.vn"})
    monkeypatch.delitem(SUBJECTS, EmailTemplate.STAFF_INVITE)
    with pytest.raises(ValueError, match="No e-mail template"):
        renderer.render(EmailTemplate.STAFF_INVITE, {"name": "Lan", "email": "lan@x.vn"})


def test_adm04_every_template_has_a_subject_and_a_page() -> None:
    renderer = TemplateRenderer()
    invite = renderer.render(
        EmailTemplate.STAFF_INVITE,
        {"name": "Lan", "email": "lan@x.vn", "link": "https://m/set-password?token=a"},
    )

    assert set(SUBJECTS) == set(EmailTemplate)
    assert invite.subject == "Lời mời tham gia quản trị Mirra"
    assert 'href="https://m/set-password?token=a"' in invite.html and "24 giờ" in invite.html
    assert "lan@x.vn" in invite.html  # the address to sign in with, not only the name


async def test_id09_the_dev_outbox_writes_files(tmp_path) -> None:
    await OutboxEmailSender(tmp_path / "out").send("A/..\\b@x.vn", "Chủ đề", "<p>nội dung</p>")

    [written] = (tmp_path / "out").iterdir()
    assert written.parent == tmp_path / "out"  # the address cannot leave the folder
    text = written.read_text(encoding="utf-8")
    assert "Chủ đề" in text and "<p>nội dung</p>" in text


async def test_id09_smtp_logs_in_over_tls(monkeypatch) -> None:
    steps: list = []

    class FakeSmtp:
        def __init__(self, host, port, timeout) -> None:
            steps.append((host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def starttls(self, *, context=None) -> None:
            checked = context is not None and context.check_hostname
            assert checked and context.verify_mode == ssl.CERT_REQUIRED
            steps.append("tls")

        def login(self, user, password) -> None:
            steps.append((user, password))

        def send_message(self, message) -> None:
            steps.append((message["To"], message["Subject"], message.get_content_type()))

    monkeypatch.setattr(email_module.smtplib, "SMTP", FakeSmtp)
    sender = SmtpEmailSender("smtp.x", 587, "Mirra <n@x>", user="u", password="p")

    await sender.send("lan@x.vn", "S", "<b>h</b>")

    assert steps == [("smtp.x", 587), "tls", ("u", "p"), ("lan@x.vn", "S", "text/html")]


def test_id09_the_sender_follows_the_settings() -> None:
    assert isinstance(create_email_sender(build_settings(smtp_host="smtp.x")), SmtpEmailSender)
    assert isinstance(create_email_sender(build_settings()), OutboxEmailSender)
    with pytest.raises(RuntimeError, match="SMTP_HOST"):
        create_email_sender(build_settings(env="prod"))


@pytest.mark.parametrize(
    "address",
    [
        "a1,victim@real.vn",
        "a..b@x.vn",
        ".a@x.vn",
        "a.@x.vn",
        "a@x..vn",
        "a@.x.vn",
        "a@x.vn.",
        "x<victim@real.vn>",
        "g:victim@real.vn;.x",
        '"a"@x.vn',
        "a(b)@x.vn",
        "a[b]@x.vn",
        "a\\b@x.vn",
        "a\x01@x.vn",
    ],
)
def test_id02_one_address_means_one_mailbox(address: str) -> None:
    with pytest.raises(ValidationError):
        EmailIn(email=address)


@pytest.mark.parametrize("address", ["lan.nguyen+shop@mail.example.vn", "o'brien@x.vn"])
def test_id02_ordinary_addresses_are_accepted(address: str) -> None:
    assert EmailIn(email=address).email == address


async def test_id08_only_a_few_passwords_are_hashed_at_once() -> None:
    lock, running, peak = threading.Lock(), 0, 0

    class Slow:
        def verify(self, _hashed: str, _password: str) -> bool:
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.02)
            with lock:
                running -= 1
            return True

    hasher = Argon2Hasher()
    hasher._argon2 = Slow()

    await asyncio.gather(*(hasher.verify("p", "h") for _ in range(16)))

    assert 1 <= peak <= HASH_THREADS


def test_id09_database_errors_do_not_quote_values() -> None:
    engine = create_engine(build_settings())
    assert engine.sync_engine.hide_parameters


def test_id09_production_needs_the_address_of_the_web(signer) -> None:
    with pytest.raises(RuntimeError, match="PUBLIC_WEB_URL"):
        create_app(build_settings(env="prod"), signer=signer)
    create_app(build_prod_settings(), signer=signer)

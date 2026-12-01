"""ID-09: the e-mail consumer on the real Redis, and the first Admin account."""

from __future__ import annotations

import asyncio
import json

import pytest
from sqlalchemy import text

from core_api.adapters.email import (
    EMAIL_STREAM,
    EmailSender,
    RedisEmailQueue,
    TemplateRenderer,
)
from core_api.adapters.passwords import Argon2Hasher
from core_api.core.jobs import RedisStreamPublisher
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.accounts import EmailTemplate
from core_api.services.bootstrap import create_first_admin
from core_api.workers.email import EmailConsumer

pytestmark = pytest.mark.integration

PARAMS = {"name": "Lan", "link": "http://localhost:3000/verify-email?token=SECRET-TOKEN"}


class Mailbox(EmailSender):
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.failures = 0

    async def send(self, to: str, subject: str, html: str) -> None:
        if self.failures:
            self.failures -= 1
            raise ConnectionError("smtp down: SECRET-TOKEN")
        self.sent.append((to, subject, html))


async def consume_until(consumer: EmailConsumer, done) -> None:
    task = asyncio.create_task(consumer.run())
    try:
        async with asyncio.timeout(10):
            while True:
                if await done():
                    break
                await asyncio.sleep(0.05)
    finally:
        consumer.stop()
        await task


@pytest.fixture
async def stream(redis, stream_names):
    name, dead = stream_names
    yield name, dead
    await redis.delete(name, dead, EMAIL_STREAM)


def consumer_of(redis, stream, mailbox, **options) -> EmailConsumer:
    consumer = EmailConsumer(
        redis,
        "c1",
        TemplateRenderer(),
        mailbox,
        block_ms=50,
        dead_stream=stream[1],
        **options,
    )
    consumer.stream = stream[0]
    return consumer


async def test_id09_a_queued_mail_is_rendered_sent_and_forgotten(redis, stream) -> None:
    mailbox = Mailbox()
    await redis.delete(EMAIL_STREAM)
    await RedisEmailQueue(RedisStreamPublisher(redis)).enqueue(
        EmailTemplate.VERIFY_EMAIL, "lan@example.com", PARAMS
    )
    consumer = consumer_of(redis, (EMAIL_STREAM, stream[1]), mailbox)

    async def sent() -> bool:
        return bool(mailbox.sent) and await redis.xlen(EMAIL_STREAM) == 0

    await consume_until(consumer, sent)

    [(to, subject, html)] = mailbox.sent
    assert to == "lan@example.com" and subject.startswith("Xác thực")
    assert "SECRET-TOKEN" in html  # the token only travels in the mail


async def test_id09_a_failed_delivery_is_retried(redis, stream) -> None:
    mailbox = Mailbox()
    mailbox.failures = 1
    queue = RedisStreamPublisher(redis)
    data = {"template": "VERIFY_EMAIL", "to": "lan@example.com", "params": PARAMS}
    await queue.enqueue(stream[0], "email.send", data)
    consumer = consumer_of(redis, stream, mailbox, claim_idle_ms=100)

    async def sent() -> bool:
        return bool(mailbox.sent)

    await consume_until(consumer, sent)

    assert len(mailbox.sent) == 1


@pytest.mark.parametrize(
    ("type_", "template"), [("email.send", "ORDER_PLACED"), ("something.else", "VERIFY_EMAIL")]
)
async def test_id09_dead_letters_keep_no_token(redis, stream, type_, template) -> None:
    data = {"template": template, "to": "lan@example.com", "params": PARAMS}
    await RedisStreamPublisher(redis).enqueue(stream[0], type_, data)
    consumer = consumer_of(redis, stream, Mailbox(), claim_idle_ms=50, max_deliveries=2)

    async def dead() -> bool:
        return await redis.xlen(stream[1]) == 1 and await redis.xlen(stream[0]) == 0

    await consume_until(consumer, dead)

    [(_, fields)] = await redis.xrange(stream[1])
    assert "SECRET-TOKEN" not in json.dumps(fields)
    assert json.loads(fields["data"])["to"] == "lan@example.com"
    assert fields["type"] == type_ and fields["error"]


async def test_id09_the_first_admin_is_created_once(sessionmaker) -> None:
    async with sessionmaker() as session:
        await session.execute(text("TRUNCATE core.users CASCADE"))
        await session.commit()

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessionmaker)

    hasher = Argon2Hasher()
    args = (uow_factory, hasher, "Admin@Example.com", "mat-khau-admin", "Quản trị")

    assert await create_first_admin(*args) is True
    assert await create_first_admin(*args) is False
    async with sessionmaker() as session:
        [row] = (
            await session.execute(
                text(
                    "SELECT email, role, status, email_verified_at IS NOT NULL, password_hash "
                    "FROM core.users"
                )
            )
        ).all()
    assert row[:4] == ("admin@example.com", "ADMIN", "ACTIVE", True)
    assert await hasher.verify("mat-khau-admin", row[4])


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("", "mat-khau-admin"),
        ("a@x.vn", "short"),
        ("a@x.vn", "x" * 129),  # signing in refuses it
        ("a,b@x.vn", "mat-khau-admin"),
    ],
)
async def test_id09_the_admin_needs_an_email_and_a_password(email: str, password: str) -> None:
    with pytest.raises(ValueError, match="ADMIN_EMAIL"):
        await create_first_admin(None, Argon2Hasher(), email, password, "Quản trị")

"""ORD-10 (worker part): an ORDER_PLACED job travels the e-mail stream to the sender on Redis."""

from __future__ import annotations

import pytest
from tests.integration.test_worker import Mailbox, consume_until, consumer_of
from tests.unit.test_order_emails import PLACED

from core_api.adapters.email import EMAIL_STREAM, RedisEmailQueue
from core_api.core.jobs import RedisStreamPublisher
from core_api.domain.accounts import EmailTemplate

pytestmark = pytest.mark.integration


@pytest.fixture
async def stream(redis, stream_names):
    yield stream_names
    await redis.delete(*stream_names, EMAIL_STREAM)


async def test_ord10_an_order_mail_is_rendered_and_sent_by_the_worker(redis, stream) -> None:
    mailbox = Mailbox()
    await redis.delete(EMAIL_STREAM)
    await RedisEmailQueue(RedisStreamPublisher(redis)).enqueue(
        EmailTemplate.ORDER_PLACED, "an@example.com", PLACED
    )
    consumer = consumer_of(redis, (EMAIL_STREAM, stream[1]), mailbox)

    async def sent() -> bool:
        return bool(mailbox.sent) and await redis.xlen(EMAIL_STREAM) == 0

    await consume_until(consumer, sent)

    [(to, subject, html)] = mailbox.sent
    assert (to, subject) == ("an@example.com", "Mirra đã nhận đơn hàng của bạn")
    assert "2612030002" in html and "SECRET-TOKEN" in html and "1.118.000 đ" in html

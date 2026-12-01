"""EmailConsumer (B6 3-5): `email.send` jobs of stream mirra:jobs:email, group core-worker.

The parameters of a mail hold one-time tokens and Redis is shared with ai_service, so a handled
message is deleted and a dead letter keeps no parameters (plan C1 2.6).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from redis.asyncio import Redis

from core_api.adapters.email import EMAIL_STREAM, EMAIL_TYPE, EmailSender, TemplateRenderer
from core_api.core.streams import StreamConsumer
from core_api.domain.accounts import EmailTemplate

logger = logging.getLogger(__name__)


class EmailConsumer(StreamConsumer):
    stream = EMAIL_STREAM
    group = "core-worker"

    def __init__(
        self,
        redis: Redis,
        consumer: str,
        renderer: TemplateRenderer,
        sender: EmailSender,
        **options: Any,
    ) -> None:
        super().__init__(redis, consumer, **options)
        self._renderer = renderer
        self._sender = sender

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        if type != EMAIL_TYPE:
            raise ValueError(f"Unknown e-mail job {type!r}")
        template = EmailTemplate(data["template"])
        mail = self._renderer.render(template, data["params"])
        await self._sender.send(data["to"], mail.subject, mail.html)

    async def on_dead_letter(self, message_id: str, error: Exception) -> None:
        entries = await self._redis.xrange(self.stream, message_id, message_id)
        fields = entries[0][1] if entries else {}
        await self._redis.xadd(
            self._dead_stream,
            {
                "stream": self.stream,
                "group": self.group,
                "message_id": message_id,
                "type": fields.get("type", ""),
                "data": _without_params(fields.get("data", "")),
                "error": type(error).__name__,  # the text could quote a parameter
            },
        )
        logger.error("Dead-lettered %s %s: %s", self.stream, message_id, type(error).__name__)

    async def _ack(self, message_id: str) -> None:
        # One transaction: a crash cannot leave an acknowledged mail, and its token, behind.
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.xack(self.stream, self.group, message_id)
            pipeline.xdel(self.stream, message_id)
            await pipeline.execute()
        self._last_errors.pop(message_id, None)


def _without_params(data: str) -> str:
    try:
        parsed = json.loads(data)
        parsed.pop("params", None)
        return json.dumps(parsed)
    except (ValueError, AttributeError, TypeError):
        return ""  # unreadable data may still hold a token

"""E-mail (B6 3-1, 3-5; B5 6-2): EmailQueue for core-api, EmailSender and TemplateRenderer for
core-worker.

Messages carry one-time tokens in their parameters (plan C1 2.6).
"""

from __future__ import annotations

import asyncio
import re
import smtplib
import ssl
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from core_api.core.jobs import JobQueue
from core_api.domain.accounts import EmailTemplate

EMAIL_STREAM = "mirra:jobs:email"
EMAIL_TYPE = "email.send"
TEMPLATE_DIR = Path(__file__).with_name("email_templates")
SUBJECTS: dict[EmailTemplate, str] = {
    EmailTemplate.VERIFY_EMAIL: "Xác thực email của bạn tại Mirra",
    EmailTemplate.RESET_PASSWORD: "Đặt lại mật khẩu Mirra",
    EmailTemplate.STAFF_INVITE: "Lời mời tham gia quản trị Mirra",
    EmailTemplate.ORDER_PLACED: "Mirra đã nhận đơn hàng của bạn",
    EmailTemplate.ORDER_CANCELLED: "Đơn hàng Mirra của bạn đã hủy",
    EmailTemplate.ORDER_STATUS_CHANGED: "Đơn hàng Mirra của bạn có cập nhật",
    EmailTemplate.ORDER_TRACKING_LINK: "Link theo dõi đơn hàng Mirra",
    EmailTemplate.LATE_PAYMENT: "Thanh toán đến muộn cho đơn hàng Mirra",
    EmailTemplate.REFUNDED: "Mirra đã hoàn tiền đơn hàng của bạn",
}
SMTP_TIMEOUT_SECONDS = 20


class EmailQueue(ABC):
    @abstractmethod
    async def enqueue(self, template: EmailTemplate, to: str, params: dict[str, Any]) -> None: ...


class RedisEmailQueue(EmailQueue):
    def __init__(self, queue: JobQueue) -> None:
        self._queue = queue

    async def enqueue(self, template: EmailTemplate, to: str, params: dict[str, Any]) -> None:
        data = {"template": template.value, "to": to, "params": params}
        await self._queue.enqueue(EMAIL_STREAM, EMAIL_TYPE, data)


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html: str


class TemplateRenderer:
    def __init__(self, directory: Path = TEMPLATE_DIR) -> None:
        # Autoescape: names come from users. StrictUndefined: a missing value is an error.
        self._environment = Environment(
            loader=FileSystemLoader(directory), autoescape=True, undefined=StrictUndefined
        )
        self._environment.filters["vnd"] = format_vnd

    def render(self, template: EmailTemplate, params: Mapping[str, Any]) -> RenderedEmail:
        if template not in SUBJECTS:
            raise ValueError(f"No e-mail template for {template.value}")
        page = self._environment.get_template(f"{template.value.lower()}.html")
        return RenderedEmail(SUBJECTS[template], page.render(**params))


def format_vnd(amount: int) -> str:
    """268000 -> "268.000 đ" (B5 1-2: money is an integer in VND)."""
    return f"{int(amount):,}".replace(",", ".") + " đ"


class EmailSender(ABC):
    @abstractmethod
    async def send(self, to: str, subject: str, html: str) -> None: ...


class SmtpEmailSender(EmailSender):
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        *,
        user: str = "",
        password: str = "",
        starttls: bool = True,
    ) -> None:
        self._host, self._port, self._sender = host, port, sender
        self._user, self._password, self._starttls = user, password, starttls

    async def send(self, to: str, subject: str, html: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(html, subtype="html")
        await asyncio.to_thread(self._deliver, message)

    def _deliver(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
            if self._starttls:
                # The default context checks the certificate; smtplib on its own does not.
                smtp.starttls(context=ssl.create_default_context())
            if self._user:
                smtp.login(self._user, self._password)
            smtp.send_message(message)


class OutboxEmailSender(EmailSender):
    """Development without SMTP: every mail becomes a file."""

    def __init__(
        self, directory: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._directory = directory
        self._clock = clock

    async def send(self, to: str, subject: str, html: str) -> None:
        stamp = self._clock().strftime("%Y%m%d-%H%M%S-%f")
        name = f"{stamp}-{re.sub(r'[^a-z0-9.@_-]', '_', to.lower())}.html"
        header = f"<!-- to: {to}\n     subject: {subject} -->\n"
        await asyncio.to_thread(self._write, name, header + html)

    def _write(self, name: str, content: str) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        (self._directory / name).write_text(content, encoding="utf-8")

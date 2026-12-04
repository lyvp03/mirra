"""PAY-10 (config part): the gateway chosen by PAYMENT_GATEWAY and the production rules of ADR
0026 D1."""

from __future__ import annotations

import logging

import pytest
from tests.conftest import build_settings

from core_api.adapters.payments import FakePaymentGateway, PayOSGateway
from core_api.composition import (
    check_payment_gateway,
    create_payment_gateway,
    payment_return_url,
)


def test_pay10_the_fake_gateway_is_the_default() -> None:
    settings = build_settings()

    assert settings.payment_gateway == "fake"
    assert isinstance(create_payment_gateway(settings, redis=None), FakePaymentGateway)


def test_pay10_payos_needs_its_keys_in_production() -> None:
    bare = build_settings(env="prod", payment_gateway="payos", public_web_url="https://shop.vn")

    with pytest.raises(RuntimeError, match="PAYOS_CLIENT_ID, PAYOS_API_KEY, PAYOS_CHECKSUM_KEY"):
        check_payment_gateway(bare)

    keyed = build_settings(
        env="prod",
        payment_gateway="payos",
        public_web_url="https://shop.vn",
        payos_client_id="id",
        payos_api_key="key",
        payos_checksum_key="sum",
    )
    check_payment_gateway(keyed)  # nothing raised
    assert isinstance(create_payment_gateway(keyed, redis=None), PayOSGateway)


def test_pay10_the_fake_in_production_only_warns(caplog) -> None:
    settings = build_settings(env="prod", payment_gateway="fake", public_web_url="https://shop.vn")

    with caplog.at_level(logging.WARNING, logger="core_api.composition"):
        check_payment_gateway(settings)

    assert "PAYMENT_GATEWAY=fake in production" in caplog.text


def test_pay10_dev_never_complains() -> None:
    check_payment_gateway(build_settings(env="dev", payment_gateway="payos"))


def test_pay10_payos_returns_the_buyer_to_the_payment_screen() -> None:
    url = payment_return_url(build_settings(public_web_url="https://shop.vn/"))

    assert url == "https://shop.vn/checkout/payment/{code}?from=payos"  # ADR 0026 D5
    assert url.format(code="2612040001").endswith("/checkout/payment/2612040001?from=payos")

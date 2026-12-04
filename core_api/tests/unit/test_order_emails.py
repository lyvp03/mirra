"""ORD-10 (unit part): the four order e-mails render (B5 6-2; ADR 0025 D2)."""

from __future__ import annotations

import pytest

from core_api.adapters.email import SUBJECTS, TemplateRenderer, format_vnd
from core_api.domain.accounts import EmailTemplate

LINK = "http://localhost:3000/orders/2612030002?token=SECRET-TOKEN"
PLACED = {
    "name": "Nguyễn <An>",
    "code": "2612030002",
    "link": LINK,
    "items": [
        {"name": "Lily Top", "color": "Kem", "size": "S", "quantity": 2, "unit_price": 300_000},
        {
            "name": "Nora Bag",
            "color": "Nâu",
            "size": "Freesize",
            "quantity": 1,
            "unit_price": 500_000,
        },
    ],
    "subtotal": 1_100_000,
    "shipping_fee": 18_000,
    "total": 1_118_000,
    "payment_method": "COD",
}


@pytest.mark.parametrize(
    ("amount", "text"), [(0, "0 đ"), (18_000, "18.000 đ"), (1_118_000, "1.118.000 đ")]
)
def test_ord10_money_is_shown_the_vietnamese_way(amount: int, text: str) -> None:
    assert format_vnd(amount) == text


def test_ord10_the_order_placed_mail_lists_the_lines_and_the_link() -> None:
    mail = TemplateRenderer().render(EmailTemplate.ORDER_PLACED, PLACED)

    assert mail.subject == SUBJECTS[EmailTemplate.ORDER_PLACED]
    assert "2612030002" in mail.html and f'href="{LINK}"' in mail.html
    times = chr(0xD7)  # the multiplication sign of the template
    assert "Lily Top" in mail.html and f"{times} 2" in mail.html and "300.000 đ" in mail.html
    assert "1.118.000 đ" in mail.html and "18.000 đ" in mail.html
    assert "tiền mặt khi nhận hàng" in mail.html
    assert "<An>" not in mail.html and "&lt;An&gt;" in mail.html  # names are escaped


def test_ord10_the_cancelled_mail_carries_the_reason() -> None:
    params = {"name": "An", "code": "2612030002", "link": LINK, "reason": "Đặt nhầm <size>"}

    mail = TemplateRenderer().render(EmailTemplate.ORDER_CANCELLED, params)

    assert "đã được hủy" in mail.html and "Đặt nhầm &lt;size&gt;" in mail.html
    assert f'href="{LINK}"' in mail.html


def test_ord10_the_status_changed_mail_names_the_status() -> None:
    params = {
        "name": "An",
        "code": "2612030002",
        "link": LINK,
        "status_label": "Đang giao",
        "tracking_no": "GHN123",
        "note": None,
    }

    mail = TemplateRenderer().render(EmailTemplate.ORDER_STATUS_CHANGED, params)

    assert "Đang giao" in mail.html and "GHN123" in mail.html and "Ghi chú" not in mail.html


def test_ord10_the_tracking_link_mail_sends_the_new_link() -> None:
    mail = TemplateRenderer().render(
        EmailTemplate.ORDER_TRACKING_LINK, {"name": "An", "code": "2612030002", "link": LINK}
    )

    assert mail.subject == "Link theo dõi đơn hàng Mirra"
    assert f'href="{LINK}"' in mail.html and "Link cũ không còn dùng được" in mail.html


def test_ord10_a_missing_parameter_is_an_error() -> None:
    with pytest.raises(Exception, match="total"):
        without_total = {key: value for key, value in PLACED.items() if key != "total"}
        TemplateRenderer().render(EmailTemplate.ORDER_PLACED, without_total)


# --------------------------------------------------------------------------- C6 (PAY-10)


@pytest.mark.parametrize(
    ("reopened", "sentence"),
    [(True, "đã được mở lại"), (False, "shop sẽ hoàn tiền")],
)
def test_pay10_the_late_payment_mail_has_two_variants(reopened: bool, sentence: str) -> None:
    params = {"name": "An", "code": "2612030002", "link": LINK, "amount": 318_000}
    params["reopened"] = reopened

    mail = TemplateRenderer().render(EmailTemplate.LATE_PAYMENT, params)

    assert mail.subject == "Thanh toán đến muộn cho đơn hàng Mirra"
    assert "318.000 đ" in mail.html and sentence in mail.html and f'href="{LINK}"' in mail.html


def test_pay10_the_order_placed_mail_tells_a_vietqr_buyer_where_and_until_when_to_pay() -> None:
    params = {
        **PLACED,
        "payment_method": "VIETQR",
        "payment_url": "http://localhost:3000/checkout/payment/2612030002?token=T",
        "deadline": "15:15 ngày 03/12/2026",
    }

    mail = TemplateRenderer().render(EmailTemplate.ORDER_PLACED, params)

    assert "15:15 ngày 03/12/2026" in mail.html
    assert 'href="http://localhost:3000/checkout/payment/2612030002?token=T"' in mail.html
    assert "tiền mặt khi nhận hàng" not in mail.html


def test_pay10_a_cod_mail_needs_no_payment_link() -> None:
    mail = TemplateRenderer().render(
        EmailTemplate.ORDER_PLACED, {**PLACED, "payment_url": None, "deadline": None}
    )

    assert "tiền mặt khi nhận hàng" in mail.html and "Thanh toán ngay" not in mail.html


def test_c7_the_refunded_mail_names_the_amount_and_the_reference() -> None:
    params = {"name": "An", "code": "2612030002", "link": LINK, "amount": 318_000}
    params["refund_txn_ref"], params["note"] = "FT-REFUND-1", None

    mail = TemplateRenderer().render(EmailTemplate.REFUNDED, params)

    assert mail.subject == "Mirra đã hoàn tiền đơn hàng của bạn"
    assert "318.000 đ" in mail.html and "FT-REFUND-1" in mail.html and f'href="{LINK}"' in mail.html

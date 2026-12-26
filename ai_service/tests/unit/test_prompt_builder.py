"""AS-02: PromptBuilder (B7 5-2 structure, 5-7 storage and versioning)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ai_service.agent.prompt_builder import PromptBuilder
from ai_service.domain.chat import PageContext
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient

NOW = datetime(2026, 11, 28, 10, 5, tzinfo=UTC)  # 17:05 in Vietnam


def write_prompts(root: Path) -> Path:
    files = {
        "base.md": "BASE",
        "role_guest.md": "ROLE-GUEST",
        "role_customer.md": "ROLE-CUSTOMER",
        "role_staff.md": "ROLE-STAFF",
        "role_admin.md": "ROLE-ADMIN",
        # Same variables as the design template (B7 5-4): `now` is a datetime, `page_context`.
        "context.md.j2": (
            "NOW={{ now.strftime('%Y-%m-%d %H:%M') }}"
            "{% if page_context %} PAGE={{ page_context.product_slug }}{% endif %}"
        ),
        "tools_exhausted.md": "NO-MORE-TOOLS",
    }
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def builder(tmp_path: Path) -> PromptBuilder:
    return PromptBuilder(write_prompts(tmp_path))


def test_as02_order_base_role_context(builder: PromptBuilder) -> None:
    text = builder.system_prompt(Role.CUSTOMER, None, NOW, tools_exhausted=False)
    assert text == "BASE\n\nROLE-CUSTOMER\n\nNOW=2026-11-28 17:05"  # Vietnam time


def test_as02_page_context_and_tools_exhausted_line(builder: PromptBuilder) -> None:
    page = PageContext(product_slug="dam-midi-hoa-nhi", product_name="Đầm midi hoa nhí")
    text = builder.system_prompt(Role.GUEST, page, NOW, tools_exhausted=True)
    assert text.splitlines()[0] == "BASE"
    assert "ROLE-GUEST" in text
    assert "PAGE=dam-midi-hoa-nhi" in text
    assert text.endswith("NO-MORE-TOOLS")


def test_as02_version_is_stable_and_follows_the_role_file(tmp_path: Path) -> None:
    root = write_prompts(tmp_path)
    first = PromptBuilder(root)
    assert first.version(Role.STAFF) == PromptBuilder(root).version(Role.STAFF)
    assert len(first.version(Role.STAFF)) == 8
    assert first.version(Role.STAFF) != first.version(Role.ADMIN)
    (root / "role_staff.md").write_text("ROLE-STAFF v2", encoding="utf-8")
    assert PromptBuilder(root).version(Role.STAFF) != first.version(Role.STAFF)


def test_real_prompt_files_load_for_every_role() -> None:
    builder = PromptBuilder()
    for role in Role:
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert "Vietnamese" in text  # base prompt: default to Vietnamese


# ------------------------------------------------------------------ real prompt files = B7 text


def test_base_prompt_is_the_b7_text() -> None:
    text = PromptBuilder().system_prompt(Role.CUSTOMER, None, NOW, tools_exhausted=False)
    assert text.startswith("You are Mirra Assistant, the shopping assistant of Mirra")  # B7 5-3
    assert 'call yourself "Mirra" and address the user as "bạn"' in text  # B7 5-1
    assert 'Never use "em", "chị" or "anh"' in text
    # B7 5-3 wording, sharpened by ADR 0032: Vietnamese only for Vietnamese or unclear input.
    assert (
        "Reply in the language of the user's latest message. Default to Vietnamese only when"
        in text
    )
    assert "you can only help with shopping at Mirra" in text  # scope rule
    assert "never calculate a new one" in text
    assert "Never ask for passwords, OTP codes or payment card numbers." in text


def test_every_role_is_told_to_advise_like_a_stylist() -> None:
    # ADR 0045: a pick with its reason and one question, not a list the cards already show.
    builder = PromptBuilder()
    for role in Role:
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert "Advise like a stylist, not a catalogue" in text
        assert "ask ONE short question" in text
        # The examples must not teach the model to invent products.
        assert "only name products that a tool returned" in text
        assert "never calculate a new one" in text  # the fact rules stay


def test_every_role_is_told_to_answer_english_in_english() -> None:
    # ADR 0032: Vietnamese tool results must not pull an English conversation into Vietnamese.
    builder = PromptBuilder()
    for role in Role:
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert "When the latest message is in English, write the whole reply in English" in text
        assert "translate what you take from them" in text


def test_every_role_is_told_to_answer_in_plain_text() -> None:
    # The chat shows the answer as plain text, so Markdown marks would show as they are.
    builder = PromptBuilder()
    for role in Role:
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert "Write plain text, never Markdown" in text
        assert "own line" in text  # line breaks stay allowed


def test_product_names_are_kept_as_english_trade_names() -> None:
    # ADR 0019: the shop shows the English trade name; Vietnamese names are secondary.
    text = PromptBuilder().system_prompt(Role.CUSTOMER, None, NOW, tools_exhausted=False)
    assert "English trade names" in text
    assert "Product names, descriptions and policies are in Vietnamese" not in text


def test_every_role_is_told_how_a_name_becomes_a_slug() -> None:
    # ADR 0051: without it a named product was searched for first, at times in a wrong category.
    builder = PromptBuilder()
    for role in Role:
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert '"Lily Mini Dress" is "lily-mini-dress"' in text
        assert "Only if the tool answers NOT_FOUND, search by the name alone" in text


def test_the_slug_rule_of_the_prompt_holds_for_the_catalog() -> None:
    # The rule is only worth stating while the shop builds slugs this way (core: `slugify`).
    for product in FakeCoreApiClient().store.products.values():
        assert re.sub(r"[^a-z0-9]+", "-", product["name"].lower()).strip("-") == product["slug"]


def test_staff_and_admin_change_an_order_without_looking_it_up() -> None:
    # ADR 0051: B7 5-4 asks for the code and the target status, not for a list_orders call.
    builder = PromptBuilder()
    for role in (Role.STAFF, Role.ADMIN):
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert "call it at once, without looking the order up first" in text


def test_role_parts_are_the_b7_text() -> None:
    builder = PromptBuilder()

    def prompt(role: Role) -> str:
        return builder.system_prompt(role, None, NOW, tools_exhausted=False)

    assert "The user is a guest (not signed in)." in prompt(Role.GUEST)
    assert "Before add_to_cart, check with get_product" in prompt(Role.CUSTOMER)
    staff = prompt(Role.STAFF)
    assert "neutral, short, operational tone" in staff
    assert "Change at most one order per request." in staff
    admin = prompt(Role.ADMIN)
    assert "Change at most one order per request." in admin  # admin = staff + one line (B7 5-4)
    assert "You can also read sales reports." in admin
    assert "sales reports" not in staff


def test_customers_and_guests_are_pointed_to_the_shop_staff() -> None:
    # ADR 0046: the model names the chat control and never writes a contact detail or code
    # itself (it does not know them, and an invented phone number would mislead).
    builder = PromptBuilder()
    for role in (Role.CUSTOMER, Role.GUEST):
        text = builder.system_prompt(role, None, NOW, tools_exhausted=False)
        assert '"Liên hệ nhân viên" ("Contact staff" in\n  English)' in text
        assert "asks to talk to a person" in text
        # The staff can only read the conversation once the customer gives them the code.
        assert (
            "give the staff the support code\n  shown there so the staff can handle their case"
            in text
        )
        assert "who will see this conversation" not in text
        assert "Never write a phone number, an e-mail address or a support code\n  yourself" in text
    for role in (Role.STAFF, Role.ADMIN):  # the people the control reaches
        assert "Liên hệ nhân viên" not in builder.system_prompt(
            role, None, NOW, tools_exhausted=False
        )


def test_the_control_the_prompt_names_is_the_web_label() -> None:
    # ADR 0046: the model tells customers to tap a button by its label; a rename in the web that
    # the prompt does not follow would send them looking for a button that is not there.
    messages = Path(__file__).resolve().parents[3] / "web" / "messages"
    prompt = PromptBuilder().system_prompt(Role.CUSTOMER, None, NOW, tools_exhausted=False)
    for language in ("vi", "en"):
        label = json.loads((messages / f"{language}.json").read_text(encoding="utf-8"))["chat"][
            "support"
        ]["open"]
        assert f'"{label}"' in prompt, (language, label)


def test_context_part_is_the_b7_template() -> None:
    page = PageContext(product_slug="dam-midi-hoa-nhi", product_name="Đầm midi hoa nhí")
    text = PromptBuilder().system_prompt(Role.GUEST, page, NOW, tools_exhausted=False)
    assert "# Context\n- Now: 2026-11-28 17:05 (Asia/Ho_Chi_Minh)" in text
    assert 'The user is viewing the product "Đầm midi hoa nhí" (slug: dam-midi-hoa-nhi).' in text
    assert '"This item" or "this one" means this product.' in text


def test_tools_exhausted_line_follows_b7_2_7() -> None:
    builder = PromptBuilder()
    text = builder.system_prompt(Role.GUEST, None, NOW, tools_exhausted=True)
    assert text.endswith(builder.tools_exhausted_text)
    # B7 2-7: answer with what you have AND say clearly what could not be looked up.
    assert "information you already have" in builder.tools_exhausted_text
    assert "could not look up" in builder.tools_exhausted_text

"""Support code and the facts Staff read with it (ADR 0046, plan `support-code`). Pure: no I/O.

A customer who wants a person asks for a code in the chat and gives it to the shop by phone, Zalo
or e-mail; Staff type it to read that one conversation. Handing the code over is the consent.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Crockford base32 without I, L, O and U: nothing to misread on the phone.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LENGTH = 8
# The same rule as a Postgres CHECK on ai.conversations.support_code (models/conversation.py).
CODE_PATTERN = r"^[0-9A-HJKMNP-TV-Z]{8}$"
_CODE = re.compile(CODE_PATTERN)

# Core's order code is YYMMDD + a 4-digit sequence (core domain/orders.py). Asking for a real month
# and day, and a first digit that is not 0, leaves out Vietnamese phone numbers (10 digits, 0...).
ORDER_CODE = re.compile(r"(?<!\d)[1-9]\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{4}(?!\d)")
MAX_ORDER_CODES = 10
MAX_PRODUCTS = 20
MAX_OUTFITS = 10


class InvalidSupportCode(ValueError):
    """Not 8 characters of ALPHABET once spaces and dashes are dropped."""


def new_code(pick: Callable[[int], int] = secrets.randbelow) -> str:
    """A fresh code as stored: 8 characters, no dash. 32**8 ≈ 1.1e12 values."""
    return "".join(ALPHABET[pick(len(ALPHABET))] for _ in range(LENGTH))


def normalise(text: str) -> str:
    """The stored form of what Staff typed: `abcd-2345`, ` ABCD 2345 ` → `ABCD2345`."""
    code = re.sub(r"[\s-]", "", text).upper()
    if not _CODE.fullmatch(code):
        raise InvalidSupportCode(text)
    return code


def display(code: str) -> str:
    """`ABCD2345` → `ABCD-2345`, the form shown to people."""
    return f"{code[:4]}-{code[4:]}"


# --------------------------------------------------------------------------- facts


@dataclass(frozen=True)
class MessageRecord:
    role: str
    content: str
    cards: Sequence[Mapping[str, Any]] | None


@dataclass(frozen=True)
class ActionRecord:
    tool_name: str
    args: Mapping[str, Any]
    status: str


@dataclass(frozen=True)
class ProductFact:
    slug: str
    name: str


@dataclass(frozen=True)
class OutfitItemFact:
    slug: str
    name: str
    color: str


@dataclass(frozen=True)
class OutfitFact:
    items: tuple[OutfitItemFact, ...]


@dataclass(frozen=True)
class CartActionFact:
    slug: str
    name: str | None  # known when a card of the conversation showed the product
    color: str
    size: str
    quantity: int
    status: str


@dataclass(frozen=True)
class SupportFacts:
    products: tuple[ProductFact, ...]
    outfits: tuple[OutfitFact, ...]
    cart_actions: tuple[CartActionFact, ...]
    order_codes: tuple[str, ...]


def build_facts(messages: Sequence[MessageRecord], actions: Sequence[ActionRecord]) -> SupportFacts:
    """What the stored data proves, without a model: cards shown, cart actions and their
    decision, order codes written in the messages (text only: Staff check them in core).

    Stored JSON is read defensively: a card or argument that lacks a field is skipped.
    """
    cards = [card for m in messages for card in (m.cards or []) if isinstance(card, Mapping)]
    products = _last(_unique(_products(cards)), MAX_PRODUCTS)
    outfits = _last(_unique(_outfits(cards)), MAX_OUTFITS)
    names = {p.slug: p.name for p in products} | {
        item.slug: item.name for outfit in outfits for item in outfit.items
    }
    codes = _unique(code for m in messages for code in ORDER_CODE.findall(m.content))
    return SupportFacts(
        products=products,
        outfits=outfits,
        cart_actions=tuple(_cart_actions(actions, names)),
        order_codes=codes[:MAX_ORDER_CODES],
    )


def _products(cards: Iterable[Mapping[str, Any]]) -> Iterable[ProductFact]:
    for card in cards:
        if card.get("type") != "products":
            continue
        for item in card.get("items") or []:
            if _text(item, "slug") and _text(item, "name"):
                yield ProductFact(slug=item["slug"], name=item["name"])


def _outfits(cards: Iterable[Mapping[str, Any]]) -> Iterable[OutfitFact]:
    for card in cards:
        if card.get("type") != "outfit":
            continue
        for outfit in card.get("sets") or []:
            items = tuple(
                OutfitItemFact(slug=i["product_slug"], name=i["name"], color=i["color"])
                for i in (outfit.get("items") or [])
                if all(_text(i, key) for key in ("product_slug", "name", "color"))
            )
            if items:
                yield OutfitFact(items=items)


def _cart_actions(
    actions: Iterable[ActionRecord], names: Mapping[str, str]
) -> Iterable[CartActionFact]:
    for action in actions:
        args = action.args
        if action.tool_name != "add_to_cart":
            continue
        if not all(_text(args, key) for key in ("slug", "color", "size")):
            continue
        quantity = args.get("quantity", 1)
        yield CartActionFact(
            slug=args["slug"],
            name=names.get(args["slug"]),
            color=args["color"],
            size=args["size"],
            quantity=quantity if isinstance(quantity, int) else 1,
            status=action.status,
        )


def _text(record: Any, key: str) -> bool:
    return isinstance(record, Mapping) and isinstance(record.get(key), str) and bool(record[key])


def _unique[T](values: Iterable[T]) -> tuple[T, ...]:
    """In order of first appearance."""
    return tuple(dict.fromkeys(values))


def _last[T](values: tuple[T, ...], limit: int) -> tuple[T, ...]:
    return values[-limit:]

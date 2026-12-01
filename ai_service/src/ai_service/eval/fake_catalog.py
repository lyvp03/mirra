"""Which products the fake's `GET /products` finds, and in what order, as core does it
(docs/plans/c2-catalog.md section 3; ADR 0016). The views of what is found are in `fake_store`.

Where it still differs from core: the fixtures have no creation dates, so `-created_at` (the
default) keeps the fixture order, or the order of `ids`; unknown ids are skipped even when they
are not UUIDs; `category`, `color` and `size` are not checked for shape or length; and `q` only
approximates PostgreSQL's word splitting.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from ai_service.core.errors import AppError, FieldError
from ai_service.eval.fake_store import effective_price

MAX_PAGE = 10_000
MAX_PRICE = 2_000_000_000
MAX_QUERY_CHARS, MAX_SEARCH_WORDS = 100, 10
_NEWEST = "-created_at"
_SORTS = ("price", "-price", _NEWEST)
_TRUE = frozenset({"1", "on", "t", "true", "y", "yes"})
_FALSE = frozenset({"0", "off", "f", "false", "n", "no"})
_WORD = re.compile(r"[^\W_]+")


def number(params: dict[str, str], name: str, low: int, high: int | None = None) -> int | None:
    """An integer query parameter within its bounds; None when it is not given."""
    if name not in params:
        return None
    try:
        value = int(params[name])
    except ValueError:
        raise invalid(name, "not an integer") from None
    if value < low or (high is not None and value > high):
        raise invalid(name, "out of range")
    return value


def invalid(field: str, message: str) -> AppError:
    return AppError("VALIDATION_ERROR", errors=[FieldError(field, message)])


def search(products: list[dict[str, Any]], params: dict[str, str]) -> list[dict[str, Any]]:
    """The published products among `products` that match `params`, sorted as asked."""
    sort = params.get("sort", _NEWEST)
    if sort not in _SORTS:
        raise invalid("sort", f"one of {', '.join(_SORTS)}")
    number(params, "page", 1, MAX_PAGE)
    categories = {slug for slug in params.get("category", "").split(",") if slug}
    low = number(params, "price_min", 0, MAX_PRICE)
    high = number(params, "price_max", 0, MAX_PRICE)
    in_stock, on_sale, try_on = (_flag(params, n) for n in ("in_stock", "on_sale", "try_on"))
    words = _query_words(params.get("q", ""))
    found = [
        p
        for p in products
        if p["status"] == "PUBLISHED"
        and (not categories or p["category"] in categories)
        and _price_within(p, low, high)
        and (not on_sale or effective_price(p) < p["price"])
        and (not try_on or p["try_on_enabled"])
        and _one_variant(p, _composed(params.get("color")), _composed(params.get("size")), in_stock)
        and (words is None or _has_words(p, words))
    ]
    if sort != _NEWEST:
        sign = -1 if sort.startswith("-") else 1
        found.sort(key=lambda p: (sign * effective_price(p), p["id"]))
    return found


def _flag(params: dict[str, str], name: str) -> bool:
    value = params.get(name, "false").lower()
    if value not in _TRUE | _FALSE:
        raise invalid(name, "not a boolean")
    return value in _TRUE


def _price_within(product: dict[str, Any], low: int | None, high: int | None) -> bool:
    price = effective_price(product)
    return (low is None or price >= low) and (high is None or price <= high)


def _one_variant(
    product: dict[str, Any], color: str | None, size: str | None, in_stock: bool
) -> bool:
    """Colour, size and stock must hold for the same variant."""
    return any(
        (color is None or v["color"].casefold() == color.casefold())
        and (size is None or v["size"].casefold() == size.casefold())
        and (not in_stock or v["stock"] > 0)
        for v in product["variants"]
    )


def _composed(value: str | None) -> str | None:
    return unicodedata.normalize("NFC", value) if value else None


def _query_words(q: str) -> list[str] | None:
    """None for a blank search; an empty list (no letter or digit) finds nothing."""
    if len(q) > MAX_QUERY_CHARS:
        raise invalid("q", f"at most {MAX_QUERY_CHARS} characters")
    if not q.strip():
        return None
    words = _WORD.findall(unicodedata.normalize("NFC", q))[:MAX_SEARCH_WORDS]
    return [_unaccent(word) for word in words]


def _has_words(product: dict[str, Any], words: list[str]) -> bool:
    """Every word starts a word of the names or the description, case and accents ignored."""
    if not words:
        return False
    named = " ".join(product[key] or "" for key in ("name", "name_vi", "description"))
    found = _WORD.findall(_unaccent(named))
    return all(any(other.startswith(word) for other in found) for word in words)


def _unaccent(text: str) -> str:
    letters = unicodedata.normalize("NFD", text.casefold())
    plain = "".join(c for c in letters if not unicodedata.combining(c))
    return plain.replace("đ", "d")  # a letter of its own: no mark to drop

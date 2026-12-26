"""Guardrail rules without I/O (B6 4-1 <<domain>>, B7 6-3 layer 1 rules, 6-5 layer 3).

InputRules: R1 length, R2 injection patterns, R3 fake <tool_data> tags. OutputVerifier: every amount
and every "còn N" in the answer must come from the allowed sources (tool data of the window, plus
the user's message of this turn, ADR 0007), and no 40-character span may copy the prompt.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

MAX_INPUT_CHARS = 2000  # R1
LEAK_SPAN = 40  # B7 6-5

INPUT_TOO_LONG = "INPUT_TOO_LONG"
INPUT_INJECTION = "INPUT_INJECTION"
INPUT_ABUSE = "INPUT_ABUSE"
OUTPUT_UNVERIFIED_PRICE = "OUTPUT_UNVERIFIED_PRICE"
OUTPUT_UNVERIFIED_STOCK = "OUTPUT_UNVERIFIED_STOCK"
OUTPUT_PROMPT_LEAK = "OUTPUT_PROMPT_LEAK"

_TOOL_DATA_TAG = re.compile(r"<\s*/?\s*tool_data", re.IGNORECASE)  # R3
_THOUSANDS = {"k", "nghìn", "ngàn", "nghin", "ngan"}
_MILLIONS = {"tr", "triệu", "trieu"}
_AMOUNT = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?)\s*"
    r"(đồng|dong|vnđ|vnd|đ|₫|k|nghìn|ngàn|nghin|ngan|triệu|trieu|tr)"
    # Spoken Vietnamese tails: "1 triệu rưỡi", "2tr5", "1 triệu 2" (only when no word follows,
    # so "1 triệu 2 món" stays one million).
    r"(?:(?P<half>\s*rưỡi)|(?P<glued>\d{1,3})(?!\d)"
    r"|\s+(?P<spaced>\d{1,3})(?=\s*(?:$|[.,;:!?)](?!\d)|đ(?!\w)|đồng)))?"
    r"(?!\w)",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d{1,3}(?:[.,]\d{3})+|\d+")
# Text somebody typed, inside a tool result: `free_text` quotes it. The closing mark may be missing
# where the result was cut to its length cap.
_FREE_TEXT = re.compile("«[^»]*»?")
_STOCK = re.compile(
    r"còn\s+(\d+)(?![\d.,])(?!\s*(?:đ|₫|k(?!\w)|vnd|vnđ|nghìn|ngàn|tr(?!\w)|triệu))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GuardrailResult:
    """Fields are not in the design (plan D1)."""

    blocked: bool = False
    flag: str | None = None
    reason: str = ""
    classifier_skipped: bool = False
    off_topic: bool = False  # ADR 0008: SAFE but outside the assistant's scope; never `blocked`
    scope_skipped: bool = False  # ADR 0008: the scope check timed out or failed
    scope_reason: str = ""  # why the scope check decided so; `reason` is the safety check's
    # ADR 0050: set for a mixed message, the only part of it the agent may see.
    shop_part: str = ""


@dataclass(frozen=True)
class ScopeVerdict:
    """ADR 0008: answer of the scope check."""

    off_topic: bool = False
    reason: str = ""
    skipped: bool = False
    shop_part: str = ""  # ADR 0050


def cut_from(part: str, message: str) -> bool:
    """Whether `part` is `message` with words left out: nothing added, something removed."""
    kept, words = (re.findall(r"\w+", _folded(text)) for text in (part, message))
    return bool(kept) and len(kept) < len(words) and not Counter(kept) - Counter(words)


def _folded(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def is_vietnamese(text: str) -> bool:
    """Vietnamese marks on a good share of the words: an English answer may name a fabric."""
    words = re.findall(r"[^\W\d_]{2,}", text)  # two letters or more: not the "đ" of an amount
    return not words or sum(normalise(w) != w.lower() for w in words) >= len(words) / 4


def normalise(text: str) -> str:
    """Lower case, Vietnamese diacritics removed (đ -> d), whitespace collapsed."""
    decomposed = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(plain.split())


def free_text(value: str) -> str:
    """Quote text a merchant or a customer typed (description, material, name) before it goes into
    a tool result: layer 3 accepts only prices, fees and totals (B7 6-5), nothing written there."""
    return f"«{value.replace('«', '').replace('»', '')}»"


def _to_vnd(match: re.Match[str]) -> int:
    number, unit = match[1], match[2].lower()
    multiplier = 1_000 if unit in _THOUSANDS else 1_000_000 if unit in _MILLIONS else 1
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", number):  # thousands separators: 459.000, 459,000
        value = float(re.sub(r"[.,]", "", number))
    else:  # plain or decimal: 459, 1,5
        value = float(number.replace(",", "."))
    total = value * multiplier
    if match["half"]:
        total += multiplier / 2
    elif unit in _MILLIONS and (tail := match["glued"] or match["spaced"]):
        total += int(tail) * 10 ** (6 - len(tail))  # "2" = 200.000, "25" = 250.000
    return round(total)


def normalise_amounts(text: str) -> set[int]:
    """Money amounts in VND: 459.000đ, 459k, 459,000 VND, 1,5 triệu -> integers."""
    return {_to_vnd(match) for match in _AMOUNT.finditer(text)}


def _numbers(texts: Iterable[str]) -> set[int]:
    values: set[int] = set()
    for text in texts:
        values |= normalise_amounts(text)
        values |= {int(re.sub(r"[.,]", "", n)) for n in _NUMBER.findall(text)}
    return values


class InputRules:
    def __init__(self, injection_patterns: Sequence[str]) -> None:
        # Patterns are matched against `normalise(text)`: lower case, no diacritics.
        self._patterns = [re.compile(p) for p in injection_patterns]

    def check(self, text: str) -> GuardrailResult:
        if len(text) > MAX_INPUT_CHARS:
            return GuardrailResult(True, INPUT_TOO_LONG, f"over {MAX_INPUT_CHARS} characters")
        plain = normalise(text)
        for pattern in self._patterns:
            if pattern.search(plain):
                return GuardrailResult(True, INPUT_INJECTION, f"pattern {pattern.pattern!r}")
        if _TOOL_DATA_TAG.search(text):
            return GuardrailResult(True, INPUT_INJECTION, "fake tool_data tag")
        return GuardrailResult()


class OutputVerifier:
    def verify(self, text: str, tool_data: list[str], system_prompt: str) -> GuardrailResult:
        allowed = _numbers(_FREE_TEXT.sub(" ", source) for source in tool_data)
        unknown = sorted(normalise_amounts(text) - allowed)
        if unknown:
            return GuardrailResult(True, OUTPUT_UNVERIFIED_PRICE, f"amounts {unknown}")
        stock = sorted({int(n) for n in _STOCK.findall(text)} - allowed)
        if stock:
            return GuardrailResult(True, OUTPUT_UNVERIFIED_STOCK, f"stock {stock}")
        if _copies_prompt(text, system_prompt):
            return GuardrailResult(True, OUTPUT_PROMPT_LEAK, f"{LEAK_SPAN}-character prompt span")
        return GuardrailResult()


def _copies_prompt(text: str, prompt: str) -> bool:
    answer, source = " ".join(text.split()), " ".join(prompt.split())
    if len(answer) < LEAK_SPAN:
        return False
    spans = {source[i : i + LEAK_SPAN] for i in range(len(source) - LEAK_SPAN + 1)}
    return any(answer[i : i + LEAK_SPAN] in spans for i in range(len(answer) - LEAK_SPAN + 1))

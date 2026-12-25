"""WebcamBudgetPolicy (B6 4-3 <<domain>>, BR21): the daily session limit and the shared budget of
webcam seconds, and the garment prompt the browser hands to the realtime provider (ADR 0023)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from ai_service.domain.outfit import BOTTOM, TOP, VariantInfo

DAILY_LIMIT = "WEBCAM_DAILY_LIMIT"
BUDGET_EXHAUSTED = "WEBCAM_BUDGET_EXHAUSTED"


class SessionStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"


@dataclass(frozen=True)
class WebcamLimits:
    session_seconds: int
    daily_sessions: int
    budget_seconds: int  # for the whole system


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str | None = None  # the B5 error code when refused


class WebcamBudgetPolicy:
    def can_open(
        self, sessions_today: int, used_total: int, open_reserved: int, limits: WebcamLimits
    ) -> Decision:
        """A new session reserves its full length, so open sessions can never overspend."""
        if sessions_today >= limits.daily_sessions:
            return Decision(False, DAILY_LIMIT)
        if used_total + open_reserved + limits.session_seconds > limits.budget_seconds:
            return Decision(False, BUDGET_EXHAUSTED)
        return Decision(True)

    def charge(self, used_seconds: int, max_seconds: int) -> int:
        return min(max(used_seconds, 0), max_seconds)


# ---------------------------------------------------------------------------- garment prompt

# Per slot: what the person wears now, and what the reference image shows. Decart's prompting
# guide asks for 20-30 plain English words, so the nouns stay short.
_GARMENT_WORDS = {
    "TOP": ("top", "top"),
    "BOTTOM": ("bottoms", "bottoms"),
    "ONE_PIECE": ("outfit", "one-piece"),
}
_DEFAULT_WORDS = ("garment", "garment")

# What a garment is, in the words tryon_gpu has a prompt for (its prompts.py). A set needs them:
# told only "a top and bottoms", WearAct often dressed one of the two and left the shopper's own
# sleeves or trousers on (ADR 0040, notes of 2026-12-25). They tell which parts of the body the
# garment leaves bare, and no more: whether a bare-shouldered top has straps, the picture shows
# and the shop's text sometimes gets wrong.
GARMENT_KINDS = {
    TOP: (
        "long-sleeved top",
        "short-sleeved top",
        "sleeveless top",
        "bare-shouldered top",
        "halter-neck top",
        "off-the-shoulder top",
        "off-the-shoulder long-sleeved top",
    ),
    BOTTOM: ("shorts", "long trousers", "skirt", "mini skirt", "midi skirt", "maxi skirt"),
}

# Catalogue colours are Vietnamese (B5 4-2); the prompt is English. Unknown colours pass as
# they are: a wrong word costs less than no colour at all.
_COLOUR_WORDS = {
    "đen": "black",
    "trắng": "white",
    "đỏ": "red",
    "hồng": "pink",
    "cam": "orange",
    "vàng": "yellow",
    "xanh": "blue",
    "xanh lá": "green",
    "xanh navy": "navy blue",
    "xanh nhạt": "light blue",
    "xanh bạc hà": "mint green",
    "tím": "purple",
    "nâu": "brown",
    "be": "beige",
    "kem": "cream",
    "xám": "grey",
    "ghi": "grey",
    "bạc": "silver",
    "vàng bơ": "butter yellow",
    "kem hoa nhí": "cream floral",
}
_KEEP = "keep the person's face, body and background unchanged."


def colour_words(colour: str) -> str:
    """English for a catalogue colour; the colour itself when it is not in the table."""
    return _COLOUR_WORDS.get(colour.strip().casefold(), colour.strip())


def garment_kind(slot: str, text: str) -> str | None:
    """One of GARMENT_KINDS, from what the shop's Vietnamese text calls the garment: "Áo Trễ Vai
    Ôm Eo" is an off-the-shoulder top. None when the text does not tell."""
    words = unicodedata.normalize("NFC", text).casefold()

    def says(*phrases: str) -> bool:
        return any(re.search(rf"\b{phrase}\b", words) for phrase in phrases)

    if slot == TOP:
        return _top_kind(says)
    return _bottom_kind(says) if slot == BOTTOM else None


def _top_kind(says: Callable[..., bool]) -> str | None:
    long_sleeves = says("tay dài", "dài tay", "tay loe")
    if says("trễ vai", "bẹt vai"):
        return "off-the-shoulder long-sleeved top" if long_sleeves else "off-the-shoulder top"
    if says("yếm"):
        return "halter-neck top"
    if long_sleeves:
        return "long-sleeved top"
    if says("lệch vai", "một dây", "hai dây", "2 dây", "cúp ngực", "áo ống", "áo quây"):
        return "bare-shouldered top"
    if says("sát nách", "ba lỗ", "không tay", "gile"):
        return "sleeveless top"
    if says("tay ngắn", "ngắn tay", "tay cộc", "cộc tay", "tay lỡ", "tay cánh", "áo thun"):
        return "short-sleeved top"
    return None


def _bottom_kind(says: Callable[..., bool]) -> str | None:
    if says("quần short", "quần soóc", "quần sooc", "quần đùi"):
        return "shorts"
    if says("váy"):
        if says("maxi", "mắt cá", "chạm gót"):
            return "maxi skirt"
        if says("midi", "bắp chân", "qua gối"):
            return "midi skirt"
        return "mini skirt" if says("mini", "ngắn") else "skirt"
    if says("quần") and not says("lửng", "ngố"):
        return "long trousers"
    return None


def garment_prompt(items: Sequence[VariantInfo], kinds: Sequence[str | None] = ()) -> str:
    """One sentence that swaps every item of the set (top first) for what the image shows.

    "Substitute the current top with the white top shown in the image, keep the person's face,
    body and background unchanged." A set names both garments before "shown in the image".
    `kinds`, one per item where the kind is known, says what the items are: "the white
    off-the-shoulder top" instead of "the white top".
    """
    if not items:
        raise ValueError("A webcam session tries on at least one item")
    swaps = []
    for item, kind in zip(items, kinds or [None] * len(items), strict=True):
        current, shown = _GARMENT_WORDS.get(item.slot, _DEFAULT_WORDS)
        swaps.append(f"the current {current} with the {colour_words(item.color)} {kind or shown}")
    return f"Substitute {' and '.join(swaps)} shown in the image, {_KEEP}"


def prompt_slots(prompt: str) -> list[str]:
    """The slots a `garment_prompt` swaps, in its order; [] for any other text.

    The provider interface carries only the prompt (B6 4-3, ADR 0023); a provider that needs the
    garment kind instead (the self-hosted WearAct, ADR 0040) reads it back with the same words.
    """
    found = [
        (prompt.find(f"the current {current} with"), slot)
        for slot, (current, _) in _GARMENT_WORDS.items()
        if f"the current {current} with" in prompt
    ]
    return [slot for _, slot in sorted(found)]


def prompt_kinds(prompt: str) -> dict[str, str]:
    """Per slot, the kind a `garment_prompt` names; a slot it calls by its plain word is left out.
    Read back like `prompt_slots`."""
    found = {}
    for slot, kinds in GARMENT_KINDS.items():
        current, _ = _GARMENT_WORDS[slot]
        swap = re.search(
            rf"the current {current} with the (.+?)(?: and the current| shown in the image)", prompt
        )
        named = [kind for kind in kinds if swap and swap[1].endswith(f" {kind}")]
        if named:
            found[slot] = max(named, key=len)  # "mini skirt" also ends in "skirt"
    return found

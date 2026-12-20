"""WebcamBudgetPolicy (B6 4-3 <<domain>>, BR21): the daily session limit and the shared budget of
webcam seconds, and the garment prompt the browser hands to the realtime provider (ADR 0023)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from ai_service.domain.outfit import VariantInfo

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


def garment_prompt(items: Sequence[VariantInfo]) -> str:
    """One sentence that swaps every item of the set (top first) for what the image shows.

    "Substitute the current top with the white top shown in the image, keep the person's face,
    body and background unchanged." A set names both garments before "shown in the image".
    """
    if not items:
        raise ValueError("A webcam session tries on at least one item")
    swaps = []
    for item in items:
        current, shown = _GARMENT_WORDS.get(item.slot, _DEFAULT_WORDS)
        swaps.append(f"the current {current} with the {colour_words(item.color)} {shown}")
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

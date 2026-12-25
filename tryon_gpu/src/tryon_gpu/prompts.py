"""WearAct's editing instruction per garment category; `[image1]` is the reference garment.

Phrased as WearAct's own examples (assets/examples/*/prompt.txt): what to replace and what to keep.
"""

from __future__ import annotations

KEEP = "keeping the person's face, hairstyle, other clothes, movements and background unchanged."

# The two garments of a set, by the names ai-service gives them (GARMENT_KINDS in its
# domain/webcam.py), and how the prompt describes them. A top also says what it leaves bare, so
# that the sleeves the person wears go too.
TOPS = {
    "long-sleeved top": "long-sleeved top",
    "short-sleeved top": "short-sleeved top",
    "sleeveless top": "sleeveless top, leaving the arms bare",
    "bare-shouldered top": "sleeveless top, leaving the shoulders and arms bare",
    "halter-neck top": "halter-neck top, leaving the shoulders and arms bare",
    "off-the-shoulder top": "off-the-shoulder top, leaving the shoulders and arms bare",
    "off-the-shoulder long-sleeved top": "off-the-shoulder long-sleeved top, "
    "leaving the shoulders bare",
}
BOTTOMS = ("shorts", "long trousers", "skirt", "mini skirt", "midi skirt", "maxi skirt")


def set_category(top: str, bottom: str) -> str:
    """The category of a set whose two garments are known; its prompt names them."""
    return f"set: {top} + {bottom}"


def _set_prompt(top: str, bottom: str) -> str:
    return (
        f"Replace the person's top with the {TOPS[top]}, and replace the person's bottoms with "
        f"the {bottom} shown in [image1], keeping the person's face, hairstyle, motion, "
        "expression, and background unchanged."
    )


PROMPTS = {
    "tops": f"Replace the person's top with the garment in [image1], {KEEP}",
    "bottoms": f"Replace the person's trousers or skirt with the garment in [image1], {KEEP}",
    "one-pieces": "Replace the person's outfit with the dress in [image1], keeping the person's "
    "face, hairstyle, movements and background unchanged.",
    # ai-service composes a top and bottoms into one reference picture (OutfitComposer). This one
    # is for a garment nobody could name: it often dresses the person in one of the two only.
    "set": "Replace the person's top and trousers or skirt with the garments in [image1], "
    "keeping the person's face, hairstyle, movements and background unchanged.",
    **{set_category(top, bottom): _set_prompt(top, bottom) for top in TOPS for bottom in BOTTOMS},
}


def prompt_for(category: str) -> str:
    return PROMPTS[category]

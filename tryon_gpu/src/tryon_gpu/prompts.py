"""WearAct's editing instruction per garment category; `[image1]` is the reference garment.

Phrased as WearAct's own examples (assets/examples/*/prompt.txt): what to replace and what to keep.
"""

from __future__ import annotations

KEEP = "keeping the person's face, hairstyle, other clothes, movements and background unchanged."

PROMPTS = {
    "tops": f"Replace the person's top with the garment in [image1], {KEEP}",
    "bottoms": f"Replace the person's trousers or skirt with the garment in [image1], {KEEP}",
    "one-pieces": "Replace the person's outfit with the dress in [image1], keeping the person's "
    "face, hairstyle, movements and background unchanged.",
    # ai-service composes a top and bottoms into one reference picture (OutfitComposer).
    "set": "Replace the person's top and trousers or skirt with the garments in [image1], "
    "keeping the person's face, hairstyle, movements and background unchanged.",
}


def prompt_for(category: str) -> str:
    return PROMPTS[category]

import pytest

from tryon_gpu.backends.base import CATEGORIES
from tryon_gpu.prompts import BOTTOMS, TOPS, prompt_for, set_category


@pytest.mark.parametrize("category", CATEGORIES)
def test_every_category_has_a_wearact_prompt(category: str) -> None:
    prompt = prompt_for(category)
    assert "[image1]" in prompt  # WearAct's reference-image token
    assert "background unchanged" in prompt


@pytest.mark.parametrize("bottom", BOTTOMS)
@pytest.mark.parametrize("top", TOPS)
def test_a_set_is_told_to_replace_both_garments_by_name(top: str, bottom: str) -> None:
    prompt = prompt_for(set_category(top, bottom))
    assert prompt.startswith(f"Replace the person's top with the {TOPS[top]}, and replace ")
    assert f"replace the person's bottoms with the {bottom} shown in [image1], " in prompt
    assert prompt.endswith("background unchanged.")


@pytest.mark.parametrize(
    ("top", "bottom", "named"),
    [
        (
            "off-the-shoulder top",
            "shorts",
            "off-the-shoulder top, leaving the shoulders and arms bare, and replace the person's "
            "bottoms with the shorts",
        ),
        (
            "halter-neck top",
            "long trousers",
            "halter-neck top, leaving the shoulders and arms bare, and replace the person's "
            "bottoms with the long trousers",
        ),
        (
            "sleeveless top",
            "skirt",
            "sleeveless top, leaving the arms bare, and replace the person's bottoms with the "
            "skirt",
        ),
        (
            "long-sleeved top",
            "skirt",
            "long-sleeved top, and replace the person's bottoms with the skirt",
        ),
        (
            "off-the-shoulder long-sleeved top",
            "shorts",
            "off-the-shoulder long-sleeved top, leaving the shoulders bare, and replace the "
            "person's bottoms with the shorts",
        ),
    ],
)
def test_the_wording_is_the_one_measured_on_the_gpu(top: str, bottom: str, named: str) -> None:
    """Word for word what dressed both garments in every clip (docs/evidence/webcam-set.md). A new
    wording is a new measurement, not an edit."""
    assert prompt_for(set_category(top, bottom)) == (
        f"Replace the person's top with the {named} shown in [image1], keeping the person's face, "
        "hairstyle, motion, expression, and background unchanged."
    )


def test_every_top_but_one_with_plain_sleeves_says_what_it_leaves_bare() -> None:
    plain = {top for top, words in TOPS.items() if "bare" not in words}
    assert plain == {"long-sleeved top", "short-sleeved top"}

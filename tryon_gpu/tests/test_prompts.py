import pytest

from tryon_gpu.backends.base import CATEGORIES
from tryon_gpu.prompts import prompt_for


@pytest.mark.parametrize("category", CATEGORIES)
def test_every_category_has_a_wearact_prompt(category: str) -> None:
    prompt = prompt_for(category)
    assert "[image1]" in prompt  # WearAct's reference-image token
    assert "background unchanged" in prompt

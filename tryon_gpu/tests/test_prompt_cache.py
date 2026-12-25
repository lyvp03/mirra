"""The prompt cache of the wearact backend: which prompts it must hold, when WearAct's own text
encoder still loads, and how the pipeline is handed the cached one (without torch or WearAct)."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from tryon_gpu.backends.wearact import (
    WARMUP_PROMPT,
    WearActTryOn,
    cached_prompts,
    missing_prompts,
    text_encoder_given,
    write_prompt_cache,
)
from tryon_gpu.prompts import PROMPTS
from tryon_gpu.settings import Settings


class FakePipeline:
    """WearAct's CausalInferencePipeline as far as the text encoder goes."""

    def __init__(
        self, args: Any, device: Any, text_encoder: Any = None, vae: Any = None, **_: Any
    ) -> None:
        self.text_encoder = text_encoder


@pytest.fixture
def causal_inference(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    """`pipeline.causal_inference` of WearAct's vendored wan_src, holding FakePipeline."""
    package = types.ModuleType("pipeline")
    module = types.ModuleType("pipeline.causal_inference")
    module.CausalInferencePipeline = FakePipeline  # type: ignore[attr-defined]
    package.causal_inference = module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pipeline", package)
    monkeypatch.setitem(sys.modules, "pipeline.causal_inference", module)
    return module


def test_the_cache_holds_every_garment_prompt_and_the_warm_up() -> None:
    assert set(cached_prompts()) == {*PROMPTS.values(), WARMUP_PROMPT}
    assert len(cached_prompts()) == len(PROMPTS) + 1


def test_missing_prompts() -> None:
    full = dict.fromkeys(cached_prompts(), "embedding")
    assert missing_prompts(full) == []
    del full[PROMPTS["set"]]
    assert missing_prompts(full) == [PROMPTS["set"]]
    assert missing_prompts({}) == list(cached_prompts())


@pytest.mark.parametrize("setting", ["", "missing/prompt-embeds.pt"])
def test_without_a_cache_file_the_text_encoder_loads(tmp_path: Path, setting: str) -> None:
    path = str(tmp_path / setting) if setting else ""
    backend = WearActTryOn(Settings(prompt_cache=path))

    assert backend._cached_text_encoder() is None


def test_writing_the_cache_needs_a_path() -> None:
    with pytest.raises(ValueError, match="nowhere to write"):
        write_prompt_cache(Settings(prompt_cache=""))


def test_the_pipeline_gets_the_cached_encoder_during_the_load(
    causal_inference: types.ModuleType,
) -> None:
    ours, theirs = object(), object()

    with text_encoder_given(ours):
        # As WanRuntime.load imports it, inside the call.
        from pipeline.causal_inference import CausalInferencePipeline

        assert CausalInferencePipeline("config", "cuda").text_encoder is ours
        # A follower's empty encoder, handed in by the loader itself, is kept.
        assert CausalInferencePipeline("config", "cuda", text_encoder=theirs).text_encoder is theirs

    assert causal_inference.CausalInferencePipeline is FakePipeline


def test_the_pipeline_is_restored_when_the_load_fails(causal_inference: types.ModuleType) -> None:
    with pytest.raises(RuntimeError, match="out of memory"), text_encoder_given(object()):
        raise RuntimeError("CUDA out of memory")

    assert causal_inference.CausalInferencePipeline is FakePipeline

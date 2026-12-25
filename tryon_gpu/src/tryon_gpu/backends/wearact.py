"""WearAct-480p through its own streaming runtime (demo/src/streamedit), unmodified (ADR 0040).

`WanRuntime.load` builds the causal Wan2.2-5B pipeline; `create_v2v_session` with the garment as
the reference image gives a `WanV2VStreamingSession`, whose `push_frame` runs VAE encode, DiT and
decode on separate CUDA streams and answers JPEG frames encoded on the GPU. Needs a GPU with room
for the bf16 model (Modal H100 or L40S); verified in phase 2 of webcam-modal-live.md.

The runtime only ever encodes a handful of prompts (one per garment kind, and its warm-up's), so
`write_prompt_cache` encodes them once with WearAct's own text encoder and `load` hands the
pipeline those embeddings: the 11 GB UMT5-XXL encoder, which WearAct builds in fp32 on the CPU,
is then not loaded on a cold start.
"""

from __future__ import annotations

import io
import sys
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any

from PIL import Image

from tryon_gpu.backends.base import StreamingTryOn, TryOnStream
from tryon_gpu.prompts import PROMPTS, prompt_for
from tryon_gpu.settings import Settings

# `WanRuntime.warmup` runs a synthetic session with this prompt (streamedit wan_runtime.py).
WARMUP_PROMPT = "warmup"
CONFIG = "src/streamedit/configs/causal_cd_tokencat_infer.yaml"  # in WearAct's demo/


def cached_prompts() -> tuple[str, ...]:
    """Every prompt the runtime encodes: one per garment kind, then the warm-up's."""
    return (*PROMPTS.values(), WARMUP_PROMPT)


def missing_prompts(cache: Mapping[str, Any]) -> list[str]:
    """The prompts a cache lacks; with any missing, WearAct's own text encoder is loaded."""
    return [prompt for prompt in cached_prompts() if prompt not in cache]


def _streamedit(settings: Settings) -> Path:
    """Puts WearAct's streaming demo on sys.path (streamedit adds its vendored wan_src itself);
    answers the demo folder."""
    demo = Path(settings.wearact_root) / "demo"
    if str(demo / "src") not in sys.path:
        sys.path.insert(0, str(demo / "src"))
    return demo


def cached_text_encoder(embeddings: Mapping[str, Any]) -> Any:
    """Stands in for WearAct's WanTextEncoder: the same `{"prompt_embeds": [B, 512, 4096]}` for
    a cached prompt, and KeyError for any other (never a wrong garment instruction)."""
    import torch

    class CachedTextEncoder(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.prompts = {prompt: index for index, prompt in enumerate(embeddings)}
            # Buffers follow the pipeline's .to(dtype) and .to(device), as the encoder's weights.
            for index, tensor in enumerate(embeddings.values()):
                self.register_buffer(f"prompt_{index}", tensor, persistent=False)

        def forward(self, text_prompts: list[str]) -> dict[str, Any]:
            for prompt in text_prompts:
                if prompt not in self.prompts:
                    raise KeyError(f"prompt not in the prompt cache: {prompt!r}")
            rows = [getattr(self, f"prompt_{self.prompts[prompt]}") for prompt in text_prompts]
            return {"prompt_embeds": torch.cat(rows).clone()}  # a fresh tensor, as the encoder's

    return CachedTextEncoder()


@contextmanager
def text_encoder_given(encoder: Any) -> Iterator[None]:
    """For one `WanRuntime.load`: its CausalInferencePipeline gets `encoder` instead of building
    WearAct's T5. The pipeline takes a text encoder already (the loader hands sequence-parallel
    followers an empty one); WearAct's files stay unmodified, as with backends/tae.py."""
    import pipeline.causal_inference as causal_inference

    original = causal_inference.CausalInferencePipeline

    class WithCachedPrompts(original):
        def __init__(self, *args: Any, text_encoder: Any = None, **kwargs: Any) -> None:
            given = encoder if text_encoder is None else text_encoder
            super().__init__(*args, text_encoder=given, **kwargs)

    causal_inference.CausalInferencePipeline = WithCachedPrompts
    try:
        yield
    finally:
        causal_inference.CausalInferencePipeline = original


def write_prompt_cache(settings: Settings) -> list[str]:
    """Encodes `cached_prompts()` with WearAct's own text encoder as a session does (bf16, on the
    GPU, without gradients) and saves them at `settings.prompt_cache`; answers what it wrote."""
    if not settings.prompt_cache:
        raise ValueError("TRYON_GPU_PROMPT_CACHE is empty: there is nowhere to write the cache")
    import torch

    demo = _streamedit(settings)
    from streamedit.backends.wan_runtime import _load_config  # also puts wan_src on sys.path
    from utils.wan_wrapper import WanTextEncoder

    config = _load_config(str(demo / CONFIG), model_root=settings.weights_dir)
    # As WanRuntime.load leaves it: built by WearAct, then cast to bf16 and moved to the GPU.
    encoder = WanTextEncoder(model_name=config.model_name).to(dtype=torch.bfloat16).to("cuda")
    prompts = cached_prompts()
    with torch.no_grad():
        embeddings = {
            prompt: encoder(text_prompts=[prompt])["prompt_embeds"].cpu() for prompt in prompts
        }
    path = Path(settings.prompt_cache)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(embeddings, path)
    return list(prompts)


class WearActStream(TryOnStream):
    def __init__(self, session: Any) -> None:
        self._session = session
        self._closed = False

    def push(self, jpeg: bytes) -> list[bytes]:
        frame = Image.open(io.BytesIO(jpeg)).convert("RGB")
        frames: list[bytes] = []
        for result in self._session.push_frame(frame):
            jpegs = result.jpegs or []
            if result.valid_count is not None:
                jpegs = jpegs[: result.valid_count]
            frames.extend(jpegs)
        return frames

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._session.close()


class WearActTryOn(StreamingTryOn):
    name = "wearact"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._runtime: Any = None
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._runtime is not None

    def load(self) -> None:
        with self._lock:
            if self._runtime is not None:
                return
            demo = _streamedit(self._settings)
            from streamedit.backends.wan_runtime import WanRuntime

            encoder = self._cached_text_encoder()
            weights = Path(self._settings.weights_dir)
            with nullcontext() if encoder is None else text_encoder_given(encoder):
                runtime = WanRuntime.load(
                    config_path=str(demo / CONFIG),
                    model_root=str(weights),  # the folder holding Wan2.2-TI2V-5B/
                    checkpoint_path=str(weights / "WearAct-480p" / "model.safetensors"),
                    latent_hw=self._settings.latent_hw,
                )
            if self._settings.decoder == "tae":
                from tryon_gpu.backends.tae import install

                install(
                    runtime.pipeline.vae,
                    self._settings.taehv_dir,
                    self._settings.tae_checkpoint,
                    runtime.device,
                )
            # The session's JPEG packing reads these live from the runtime.
            runtime.output_quality = self._settings.output_quality
            runtime.lossless_output = False
            # Autotuning and CUDA-graph capture for one reference image (the garment) happen
            # here, at load, instead of in a shopper's first chunks (as the official server).
            runtime.warmup([1])
            self._runtime = runtime

    def _cached_text_encoder(self) -> Any | None:
        """The cached prompt embeddings; None, so that WearAct's own encoder loads, when the
        cache is not set, not there or short of a prompt (the prompts changed since it was made:
        run modal_app.py::cache_prompts again)."""
        setting = self._settings.prompt_cache
        if not setting or not Path(setting).is_file():
            print(
                f"[tryon_gpu] no prompt cache ({setting!r}): loading the text encoder", flush=True
            )
            return None
        import torch

        embeddings = torch.load(setting, map_location="cpu", weights_only=True)
        missing = missing_prompts(embeddings)
        if missing:
            print(
                f"[tryon_gpu] the prompt cache lacks {len(missing)} prompt(s): "
                "loading the text encoder",
                flush=True,
            )
            return None
        print(f"[tryon_gpu] prompts from {setting}: the text encoder is not loaded", flush=True)
        return cached_text_encoder({prompt: embeddings[prompt] for prompt in cached_prompts()})

    def open(self, garment: Image.Image, category: str) -> WearActStream:
        self.load()
        from streamedit.runtime.settings import StreamingSettings

        lh, lw = (int(v) for v in self._settings.latent_hw.split(","))
        # As the official server builds them (server/app.py); a moving shopper, so no KV freeze.
        settings = StreamingSettings(
            height=lh * 16,
            width=lw * 16,
            num_inference_steps=2,
            seed=42,
            freeze_kv_on_static=False,
            output_codec="mjpeg",
        )
        session = self._runtime.create_v2v_session(
            prompt=prompt_for(category),
            settings=settings,
            ref_images=[garment.convert("RGB")],
        )
        return WearActStream(session)

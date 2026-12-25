"""tryon_gpu on Modal: app `mirra-wearact-live` (ADR 0040 item 3, plan webcam-modal-live.md).

One H100 at most, none while unused: `min_containers=0`, `max_containers=1`, and the container stops
60 s after its last request. The model loads in `@modal.enter`, so a request to a cold app waits for
the load (cold start); `POST /v1/warm` is how ai-service starts one early.

Modal may stop the container that opened a session and send the browser's WebSocket to a new one,
so opened sessions wait in the Dict `mirra-wearact-sessions` (created on first use) for the
container that gets the WebSocket (`tryon_gpu/handover.py`).

    # once; the key is ai-service's SELFHOST_TRYON_KEY:
    modal secret create mirra-wearact TRYON_GPU_SERVICE_KEY=<key>
    # once, and again whenever tryon_gpu/prompts.py changes:
    modal run tryon_gpu/modal_app.py::cache_prompts
    modal deploy tryon_gpu/modal_app.py

The weights, the WearAct code and the prompt cache are in the volume `wearact-data`
(`scripts/modal_wearact.py::prepare` fills it; `cache_prompts` writes PROMPT_CACHE).
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import modal

HERE = Path(__file__).resolve().parent
GPU = os.environ.get("TRYON_GPU_MODAL_GPU", "H100")
# Option B of the plan (CPU + GPU memory snapshot) is off: measured 2026-12-19, two cold starts
# each built a new snapshot instead of restoring one (102 s and 112 s), and after the snapshot the
# model streamed at 2.4 fps instead of 20 (WearAct's CUDA graphs). Kept switchable for a retry.
SNAPSHOT = os.environ.get("TRYON_GPU_MODAL_SNAPSHOT", "0") == "1"
# The T5 embeddings of the prompts: with them a cold start skips the 11 GB text encoder. Chosen
# at deploy like the decoder; `TRYON_GPU_PROMPT_CACHE= modal deploy ...` loads the encoder again.
PROMPT_CACHE = os.environ.get("TRYON_GPU_PROMPT_CACHE", "/data/cache/prompt-embeds.pt")
SESSIONS_DICT = "mirra-wearact-sessions"

app = modal.App("mirra-wearact-live")
volume = modal.Volume.from_name("wearact-data")


class SessionDict:
    """tryon_gpu's SessionStore on a Modal Dict that every container of the app shares. Records
    are plain dicts, so the Dict pickles nothing from tryon_gpu."""

    def __init__(self, name: str = SESSIONS_DICT) -> None:
        self._dict = modal.Dict.from_name(name, create_if_missing=True)

    async def save(self, session_id: str, record: dict[str, Any]) -> None:
        await self._dict.put.aio(session_id, record)

    async def take(self, session_id: str) -> dict[str, Any] | None:
        # One pop on Modal's side: when two containers ask, only one gets the record.
        return await self._dict.pop.aio(session_id, None)


image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libgl1", "libglib2.0-0")
    .pip_install("torch", "torchvision", index_url="https://download.pytorch.org/whl/cu128")
    .pip_install(
        # WearAct's runtime (its requirements.txt, without the demo server's extras)
        "diffusers>=0.32.0",
        "transformers>=4.49.0",
        "accelerate>=1.0.0",
        "safetensors>=0.4.5",
        "einops>=0.8.0",
        "omegaconf>=2.3.0",
        "ftfy>=6.2.0",
        "sentencepiece>=0.2.0",
        "regex",
        "tqdm",
        "numpy",
        "pillow",
        "opencv-python-headless",
        "imageio",
        "av",
        # tryon_gpu
        "fastapi>=0.115",
        "uvicorn>=0.32",
        "pydantic-settings>=2.6",
        "python-multipart",
        "anyio>=4.9",
    )
    .env(
        {
            "TRYON_GPU_BACKEND": "wearact",
            "TRYON_GPU_WEARACT_ROOT": "/data/WearAct",
            "TRYON_GPU_WEIGHTS_DIR": "/data/weights",
            # tae (30 fps) or wan (20 fps), chosen at deploy: TRYON_GPU_DECODER=wan modal deploy ...
            "TRYON_GPU_DECODER": os.environ.get("TRYON_GPU_DECODER", "tae"),
            "TRYON_GPU_PROMPT_CACHE": PROMPT_CACHE,
            "PYTHONPATH": "/pkg",
        }
    )
    .add_local_dir(HERE / "src" / "tryon_gpu", "/pkg/tryon_gpu")
)


@app.cls(
    image=image,
    gpu=GPU,
    volumes={"/data": volume},
    secrets=[modal.Secret.from_name("mirra-wearact")],
    min_containers=0,
    max_containers=1,
    scaledown_window=60,
    timeout=600,  # one request or WebSocket; sessions last at most 60 s
    cpu=4,  # billed as requested, on top of the GPU
    memory=32768,
    enable_memory_snapshot=SNAPSHOT,
    experimental_options={"enable_gpu_snapshot": True} if SNAPSHOT else None,
)
@modal.concurrent(max_inputs=16)  # the WebSocket and ai-service's calls share the container
class WearActLive:
    @modal.enter(snap=SNAPSHOT)
    def load(self) -> None:
        """Load and warm the model; with snapshots this runs once and is restored afterwards."""
        from tryon_gpu.backends import create_backend
        from tryon_gpu.settings import Settings

        started = time.perf_counter()
        self.backend = create_backend(Settings())
        self.backend.load()
        print(
            f"[tryon_gpu] model loaded and warmed in {time.perf_counter() - started:.1f}s",
            flush=True,
        )

    @modal.enter(snap=False)
    def build_app(self) -> None:
        """The API with this container's secret; never part of a snapshot."""
        from tryon_gpu.app import create_app

        self.web = create_app(backend=self.backend, store=SessionDict())
        print("[tryon_gpu] ready", flush=True)

    @modal.asgi_app()
    def serve(self):  # Modal serves this ASGI app
        return self.web


@app.function(image=image, gpu=GPU, volumes={"/data": volume}, timeout=900, cpu=4, memory=32768)
def cache_prompts() -> None:
    """Encode every prompt with WearAct's own text encoder on the serving GPU and keep the result
    in the volume, where WearActLive's next cold start finds it."""
    from tryon_gpu.backends.wearact import write_prompt_cache
    from tryon_gpu.settings import Settings

    started = time.perf_counter()
    written = write_prompt_cache(Settings())
    volume.commit()
    print(
        f"[tryon_gpu] {len(written)} prompts cached at {PROMPT_CACHE} in "
        f"{time.perf_counter() - started:.1f}s",
        flush=True,
    )

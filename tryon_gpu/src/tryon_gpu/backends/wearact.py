"""WearAct-480p through its own streaming runtime (demo/src/streamedit), unmodified (ADR 0040).

`WanRuntime.load` builds the causal Wan2.2-5B pipeline; `create_v2v_session` with the garment as
the reference image gives a `WanV2VStreamingSession`, whose `push_frame` runs VAE encode, DiT and
decode on separate CUDA streams and answers JPEG frames encoded on the GPU. Needs a GPU with room
for the bf16 model (Modal H100 or L40S); verified in phase 2 of webcam-modal-live.md.
"""

from __future__ import annotations

import io
import sys
import threading
from pathlib import Path
from typing import Any

from PIL import Image

from tryon_gpu.backends.base import StreamingTryOn, TryOnStream
from tryon_gpu.prompts import prompt_for
from tryon_gpu.settings import Settings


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
            root = Path(self._settings.wearact_root)
            demo = root / "demo"
            # streamedit adds its vendored wan_src to sys.path itself (wan_runtime.py).
            if str(demo / "src") not in sys.path:
                sys.path.insert(0, str(demo / "src"))
            from streamedit.backends.wan_runtime import WanRuntime

            weights = Path(self._settings.weights_dir)
            runtime = WanRuntime.load(
                config_path=str(demo / "src/streamedit/configs/causal_cd_tokencat_infer.yaml"),
                model_root=str(weights),  # the folder holding Wan2.2-TI2V-5B/
                checkpoint_path=str(weights / "WearAct-480p" / "model.safetensors"),
                latent_hw=self._settings.latent_hw,
            )
            if self._settings.decoder == "tae":
                from tryon_gpu.backends.tae import install

                install(runtime.pipeline.vae, self._settings.taehv_dir,
                        self._settings.tae_checkpoint, runtime.device)
            # The session's JPEG packing reads these live from the runtime.
            runtime.output_quality = self._settings.output_quality
            runtime.lossless_output = False
            # Autotuning and CUDA-graph capture for one reference image (the garment) happen
            # here, at load, instead of in a shopper's first chunks (as the official server).
            runtime.warmup([1])
            self._runtime = runtime

    def open(self, garment: Image.Image, category: str) -> WearActStream:
        self.load()
        from streamedit.runtime.settings import StreamingSettings

        lh, lw = (int(v) for v in self._settings.latent_hw.split(","))
        # As the official server builds them (server/app.py); a moving shopper, so no KV freeze.
        settings = StreamingSettings(
            height=lh * 16, width=lw * 16, num_inference_steps=2, seed=42,
            freeze_kv_on_static=False, output_codec="mjpeg",
        )
        session = self._runtime.create_v2v_session(
            prompt=prompt_for(category), settings=settings, ref_images=[garment.convert("RGB")],
        )
        return WearActStream(session)

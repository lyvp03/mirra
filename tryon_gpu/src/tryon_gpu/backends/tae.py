"""TAEHV's tiny decoder in place of Wan2.2's VAE decoder, for a higher frame rate.

WearAct's streaming runtime turns every chunk into pixels through
`pipeline.vae.decode_to_pixel(latent, first_chunk=...)` and drops the decoder's causal state with
`pipeline.vae.clear_cache()` (streamedit `backends/wan_sp.py`, `WanDiTExecutor.decode` and
`clear_vae_cache`). Both are replaced on the loaded VAE object, so WearAct's files stay unmodified,
and the encoder, which makes the model's inputs, stays Wan's own.

TAEHV decodes the latents the model works in (without Wan's mean and std) and `StreamingTAEHV`
keeps its causal state between calls, as Wan's cached decoder does: one frame for the clip's
first latent, then four per latent, so the session's frame accounting is unchanged.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any


class TaeDecoder:
    """`decode_to_pixel` and `clear_cache` with Wan's signatures and output convention."""

    def __init__(self, vae: Any, streaming: Any, cat: Callable[..., Any]) -> None:
        self._streaming = streaming
        self._clear_wan = vae.clear_cache  # the encoder's cache still lives in Wan's VAE
        self._cat = cat

    def decode_to_pixel(self, latent: Any, first_chunk: bool = False) -> Any:
        """[1, F, C, h, w] latents -> [1, frames, 3, H, W] pixels in [-1, 1], as Wan answers."""
        if first_chunk:
            self._streaming.reset()
        frames: list[Any] = []
        frame = self._streaming.decode(latent.half())
        while frame is not None:
            frames.append(frame)
            frame = self._streaming.decode()
        if not frames:
            raise RuntimeError("TAEHV produced no frame for a latent")
        return self._cat(frames, dim=1).float().mul(2).sub(1).clamp(-1, 1)

    def clear_cache(self) -> None:
        self._clear_wan()
        self._streaming.reset()


def install(vae: Any, taehv_dir: str, checkpoint: str, device: Any) -> TaeDecoder:
    """Load TAEHV (fp16) and make `vae` decode with it; call before the runtime's warmup."""
    import torch

    if taehv_dir not in sys.path:
        sys.path.insert(0, taehv_dir)
    from taehv import TAEHV, StreamingTAEHV

    tae = TAEHV(checkpoint_path=str(Path(taehv_dir) / checkpoint))
    tae = tae.to(device=device, dtype=torch.float16).eval().requires_grad_(False)
    decoder = TaeDecoder(vae, StreamingTAEHV(tae), torch.cat)
    attach(vae, decoder)
    return decoder


def attach(vae: Any, decoder: TaeDecoder) -> None:
    # Instance attributes win over the class's methods; nn.Module keeps plain callables in
    # __dict__, so every later `vae.decode_to_pixel(...)` reaches TAEHV.
    vae.decode_to_pixel = decoder.decode_to_pixel
    vae.clear_cache = decoder.clear_cache

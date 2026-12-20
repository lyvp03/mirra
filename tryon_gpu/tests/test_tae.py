"""TaeDecoder with a stand-in StreamingTAEHV and tensors: the frame accounting and the hooks."""

from __future__ import annotations

import pytest

from tryon_gpu.backends.tae import TaeDecoder, attach
from tryon_gpu.settings import Settings


class FakeTensor:
    """Records the ops; `value` is one number standing for every pixel."""

    def __init__(self, frames: int, value: float = 0.5, ops: tuple[str, ...] = ()) -> None:
        self.frames, self.value, self.ops = frames, value, ops

    def _op(self, name: str, value: float) -> FakeTensor:
        return FakeTensor(self.frames, value, (*self.ops, name))

    def half(self) -> FakeTensor:
        return self._op("half", self.value)

    def float(self) -> FakeTensor:
        return self._op("float", self.value)

    def mul(self, k: float) -> FakeTensor:
        return self._op("mul", self.value * k)

    def sub(self, k: float) -> FakeTensor:
        return self._op("sub", self.value - k)

    def clamp(self, low: float, high: float) -> FakeTensor:
        return self._op("clamp", min(max(self.value, low), high))


def cat(frames: list[FakeTensor], dim: int) -> FakeTensor:
    assert dim == 1  # frames are N1CHW, stacked along time
    return FakeTensor(sum(f.frames for f in frames), frames[0].value)


class FakeStreaming:
    """TAEHV's streaming decode: one frame for the first latent, then four per latent."""

    def __init__(self) -> None:
        self.resets = 0
        self.fed: list[FakeTensor] = []
        self._pending = 0
        self._decoded_latents = 0

    def reset(self) -> None:
        self.resets += 1
        self._decoded_latents = 0
        self._pending = 0

    def decode(self, latent: FakeTensor | None = None) -> FakeTensor | None:
        if latent is not None:
            self.fed.append(latent)
            for _ in range(latent.frames):
                self._pending += 1 if self._decoded_latents == 0 else 4
                self._decoded_latents += 1
        if not self._pending:
            return None
        self._pending -= 1
        return FakeTensor(1, 0.75)


class FakeVae:
    def __init__(self) -> None:
        self.wan_clears = 0

    def clear_cache(self) -> None:
        self.wan_clears += 1

    def decode_to_pixel(self, latent: FakeTensor, first_chunk: bool = False) -> str:
        return "wan"


def test_frames_per_latent_match_wan_and_pixels_are_in_minus_one_to_one() -> None:
    streaming = FakeStreaming()
    decoder = TaeDecoder(FakeVae(), streaming, cat)

    first = decoder.decode_to_pixel(FakeTensor(1), first_chunk=True)
    assert first.frames == 1  # the clip's first latent: one frame, as Wan's DupUp3D drops three
    later = decoder.decode_to_pixel(FakeTensor(1))
    assert later.frames == 4
    assert later.value == pytest.approx(0.5)  # 0.75 in [0, 1] -> 0.5 in [-1, 1]
    assert later.ops[-4:] == ("float", "mul", "sub", "clamp")
    assert all(latent.ops == ("half",) for latent in streaming.fed)  # TAEHV runs in fp16


def test_a_new_clip_resets_the_stream_and_clear_cache_drops_both_caches() -> None:
    vae, streaming = FakeVae(), FakeStreaming()
    decoder = TaeDecoder(vae, streaming, cat)
    decoder.decode_to_pixel(FakeTensor(1), first_chunk=True)
    decoder.decode_to_pixel(FakeTensor(1))
    assert streaming.resets == 1  # only the clip's first latent resets the stream
    assert decoder.decode_to_pixel(FakeTensor(1), first_chunk=True).frames == 1

    decoder.clear_cache()
    assert vae.wan_clears == 1  # the encoder's causal cache is still Wan's
    assert streaming.resets == 3


def test_no_frame_is_an_error_not_an_empty_chunk() -> None:
    class Silent(FakeStreaming):
        def decode(self, latent: FakeTensor | None = None) -> FakeTensor | None:
            return None

    with pytest.raises(RuntimeError, match="no frame"):
        TaeDecoder(FakeVae(), Silent(), cat).decode_to_pixel(FakeTensor(1), first_chunk=True)


def test_attach_replaces_the_methods_on_the_loaded_object() -> None:
    vae = FakeVae()
    decoder = TaeDecoder(vae, FakeStreaming(), cat)
    attach(vae, decoder)
    assert vae.decode_to_pixel(FakeTensor(1), first_chunk=True).frames == 1
    vae.clear_cache()
    assert vae.wan_clears == 1  # Wan's own clear_cache, captured before the swap


def test_the_decoder_setting_defaults_to_tae_and_refuses_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TRYON_GPU_DECODER", raising=False)
    assert Settings(_env_file=None).decoder == "tae"  # type: ignore[call-arg]
    monkeypatch.setenv("TRYON_GPU_DECODER", "wan")
    assert Settings(_env_file=None).decoder == "wan"  # type: ignore[call-arg]
    monkeypatch.setenv("TRYON_GPU_DECODER", "vae")
    with pytest.raises(ValueError):
        Settings(_env_file=None)  # type: ignore[call-arg]

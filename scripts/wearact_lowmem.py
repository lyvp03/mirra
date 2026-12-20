#!/usr/bin/env python3
"""Run WearAct-480p (webcam try-on) on an 8 GB GPU: plan webcam-selfhost-local.md, phase 0 step 4.

The official loader builds the 5B transformer and the 11 GB T5 encoder on the CPU and moves the
whole pipeline to one GPU, which needs about 28 GB. Here:
  1. the prompt is encoded once by T5 on the CPU (weights memory-mapped) and cached on disk;
  2. the transformer is built on the meta device and filled block by block on the GPU, each block
     quantised (torchao) before the next one is loaded, so peak memory is the quantised model;
  3. `--quant bf16-offload` keeps the bf16 weights memory-mapped on the host and moves one block at
     a time to the GPU: slow, full precision, the reference the quantised runs are compared with.

Runs in mirra/bench-gpu (docker/bench-gpu) with the volume wearact_data on /data:
    python /scripts/wearact_lowmem.py run --quant fp8 --height 384 --width 672 --out /data/out/fp8
    python /scripts/wearact_lowmem.py compare /data/out/bf16-offload /data/out/fp8
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import mmap
import struct
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

REPO = Path("/data/WearAct")
WEIGHTS = Path("/data/weights")
BASE = WEIGHTS / "Wan2.2-TI2V-5B"
CKPT = WEIGHTS / "WearAct-480p" / "model.safetensors"
CACHE = Path("/data/cache")
sys.path.insert(0, str(REPO))

from inference.pipeline_wan import (  # noqa: E402
    DEFAULT_CONFIG,
    WanVideoEditPipeline,
    _backend,
    _filter_kwargs,
    _unwrap_checkpoint_state,
)

MIB = 2**20


def log(**fields) -> None:
    print(json.dumps(fields), flush=True)


# ---------------------------------------------------------------- T5, once per prompt

def encode_prompt(prompt: str) -> torch.Tensor:
    """The prompt embedding [1, 512, 4096] in bf16, cached under /data/cache."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"cond_{hashlib.sha1(prompt.encode()).hexdigest()[:16]}.pt"
    if path.exists():
        return torch.load(path)
    _backend(None)  # puts the Wan backbone on sys.path
    from wan.modules.t5 import umt5_xxl
    from wan.modules.tokenizers import HuggingfaceTokenizer

    start = time.perf_counter()
    model = umt5_xxl(dtype=torch.bfloat16, device="meta")
    state = torch.load(BASE / "models_t5_umt5-xxl-enc-bf16.pth", map_location="cpu",
                       mmap=True, weights_only=False)
    model.load_state_dict(state, assign=True)
    model.eval().requires_grad_(False)
    tokenizer = HuggingfaceTokenizer(name=str(BASE / "google" / "umt5-xxl"), seq_len=512)
    ids, mask = tokenizer([prompt])
    torch.set_num_threads(max(1, torch.get_num_threads()))
    length = int(mask.gt(0).sum())
    with torch.inference_mode():
        context = model(ids, mask)
        context[:, length:] = 0.0
    context = context.to(torch.bfloat16).clone().contiguous()
    torch.save(context, path)
    del model, state
    gc.collect()
    log(step="t5", seconds=round(time.perf_counter() - start, 1), tokens=length)
    return context


class CachedTextEncoder(torch.nn.Module):
    """Stands in for WanTextEncoder: answers the cached embedding, on the GPU."""

    def __init__(self, context: torch.Tensor) -> None:
        super().__init__()
        self.context = context

    def forward(self, text_prompts):  # noqa: ARG002 - the prompt was encoded beforehand
        return {"prompt_embeds": self.context.to("cuda", torch.bfloat16)}


# ---------------------------------------------------------------- checkpoint, memory-mapped

class MappedSafetensors:
    """Tensors of a .safetensors file as views on a memory map: no copy until used."""

    DTYPES = {"BF16": torch.bfloat16, "F16": torch.float16, "F32": torch.float32}

    def __init__(self, path: Path) -> None:
        self._file = open(path, "rb")  # noqa: SIM115 - lives as long as the tensors
        self._map = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        header_len = struct.unpack("<Q", self._map[:8])[0]
        header = json.loads(self._map[8:8 + header_len])
        header.pop("__metadata__", None)
        self._base = 8 + header_len
        self.entries = header

    def keys(self):
        return self.entries.keys()

    def get(self, key: str) -> torch.Tensor:
        entry = self.entries[key]
        begin, end = entry["data_offsets"]
        dtype = self.DTYPES[entry["dtype"]]
        buf = memoryview(self._map)[self._base + begin:self._base + end]
        flat = torch.frombuffer(buf, dtype=dtype)  # read-only view; copied when moved
        return flat.view(entry["shape"])


def checkpoint_names(mapped: MappedSafetensors) -> dict[str, str]:
    """Model parameter name -> checkpoint key, normalised as the official _load_weights does."""
    sentinels = {k: torch.empty(0) for k in mapped.keys()}
    by_id = {id(v): k for k, v in sentinels.items()}
    state, _ = _unwrap_checkpoint_state(sentinels)
    names = {}
    for key, value in state.items():
        if key.startswith("module."):
            key = key[len("module."):]
        if key.startswith("model._fsdp_wrapped_module."):
            key = key.replace("model._fsdp_wrapped_module.", "model.", 1)
        elif key.startswith("_fsdp_wrapped_module."):
            key = key[len("_fsdp_wrapped_module."):]
        if not key.startswith("model."):
            key = "model." + key
        names[key[len("model."):]] = by_id[id(value)]
    return names


# ---------------------------------------------------------------- transformer

def build_meta_transformer(backend):
    """WanDiffusionWrapper with its CausalWan22Model on the meta device (no memory)."""
    from wan.wan22.modules.causal_model import CausalWan22Model

    values = dict(DEFAULT_CONFIG)
    args = SimpleNamespace(**values)
    original = CausalWan22Model.from_config

    def on_meta(*a, **k):
        with torch.device("meta"):
            return original(*a, **k)

    CausalWan22Model.from_config = staticmethod(on_meta)
    try:
        kwargs = _filter_kwargs(backend.WanDiffusionWrapper.__init__, {
            "model_name": str(BASE), "architecture_name": "Wan2.2-5B", "is_causal": True,
            "seq_list": args.image_or_video_shape, "local_attn_size": args.local_attn_size,
            "sink_size": args.sink_size, "enable_tokencat": True,
            "tokencat_y_timestep_zero": args.tokencat_y_timestep_zero, "load_weights": False,
            **dict(args.model_kwargs),
        })
        transformer = backend.WanDiffusionWrapper(**kwargs)
    finally:
        CausalWan22Model.from_config = original
    transformer.model.num_frame_per_block = int(args.num_frame_per_block)
    if hasattr(backend, "apply_inference_window_flags"):
        backend.apply_inference_window_flags(transformer.model, args, args.local_attn_size,
                                             args.num_frame_per_block)
    elif hasattr(backend, "apply_causal_window_flags"):
        backend.apply_causal_window_flags(transformer.model, args)
    return transformer, values


def fill(module: torch.nn.Module, prefix: str, mapped: MappedSafetensors,
         names: dict[str, str], device: str) -> int:
    """Allocate `module`'s own tensors on `device` and copy them from the checkpoint (bf16)."""
    module.to_empty(device=device, recurse=True)
    count = 0
    for name, tensor in list(module.named_parameters()) + list(module.named_buffers()):
        full = f"{prefix}{name}"
        if full not in names:
            raise KeyError(f"no checkpoint tensor for {full}")
        with torch.no_grad():
            tensor.copy_(mapped.get(names[full]).to(torch.bfloat16))
        count += 1
    return count


def quant_config(quant: str):
    from torchao.quantization import (
        Float8DynamicActivationFloat8WeightConfig,
        Float8WeightOnlyConfig,
        Int4WeightOnlyConfig,
        Int8WeightOnlyConfig,
        PerRow,
    )

    return {
        "fp8": Float8DynamicActivationFloat8WeightConfig(granularity=PerRow()),
        "fp8-wo": Float8WeightOnlyConfig(),
        "int8": Int8WeightOnlyConfig(),
        # tinygemm kernel: the default packing needs the mslk package, which has no wheel here.
        "int4": Int4WeightOnlyConfig(group_size=128, int4_packing_format="tile_packed_to_4d"),
    }[quant]


FP8_MAX = 448.0  # largest float8_e4m3fn


class Fp8Linear(torch.nn.Module):
    """W8A8 FP8 linear with one scale per weight row and per activation row (torch._scaled_mm).

    The same scheme as torchao's Float8DynamicActivationFloat8WeightConfig(PerRow()), with plain
    tensors, so a block can move between host and GPU (torchao's tensors cannot in torch 2.11
    under inference_mode).
    """

    def __init__(self, linear: torch.nn.Linear) -> None:
        super().__init__()
        w = linear.weight.detach().float()
        scale = w.abs().amax(dim=1, keepdim=True).clamp(min=1e-12) / FP8_MAX
        self.register_buffer("qweight", (w / scale).to(torch.float8_e4m3fn))
        self.register_buffer("wscale", scale.reshape(1, -1).contiguous())
        bias = None if linear.bias is None else linear.bias.detach().to(torch.bfloat16)
        self.register_buffer("bias", bias)
        self.out_features = linear.out_features

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        shape = x.shape
        x2 = x.reshape(-1, shape[-1])
        xscale = x2.abs().amax(dim=1, keepdim=True).float().clamp(min=1e-12) / FP8_MAX
        xq = (x2 / xscale).to(torch.float8_e4m3fn)
        y = torch._scaled_mm(xq, self.qweight.t(), scale_a=xscale, scale_b=self.wscale,
                             bias=self.bias, out_dtype=torch.bfloat16)
        return y.reshape(*shape[:-1], self.out_features)


def to_fp8(module: torch.nn.Module) -> None:
    for name, child in list(module.named_children()):
        if isinstance(child, torch.nn.Linear):
            setattr(module, name, Fp8Linear(child))
        else:
            to_fp8(child)


def attach_host_blocks(model, indices) -> int:
    """Blocks that do not fit stay in pinned host memory; before a block's forward its tensors
    are copied to the GPU, after it the GPU copies are dropped (weights never change, so nothing
    is copied back)."""
    moved = 0
    for index in indices:
        block = model.blocks[index]
        host = {}
        for mod_name, mod in block.named_modules():
            for kind in ("_parameters", "_buffers"):
                for name, tensor in getattr(mod, kind).items():
                    if tensor is not None:
                        host[(mod_name, kind, name)] = tensor.detach().cpu().pin_memory()
                        moved += tensor.numel() * tensor.element_size()
        modules = dict(block.named_modules())

        def place(on_gpu: bool, host=host, modules=modules):
            for (mod_name, kind, name), tensor in host.items():
                value = tensor.to("cuda", non_blocking=True) if on_gpu else tensor
                if kind == "_parameters":
                    value = torch.nn.Parameter(value, requires_grad=False)
                getattr(modules[mod_name], kind)[name] = value

        place(False)
        block.register_forward_pre_hook(lambda m, a, place=place: place(True))
        block.register_forward_hook(lambda m, a, o, place=place: place(False))
    torch.cuda.empty_cache()
    return moved


def load_transformer(quant: str, host_blocks: int = 0):
    backend = _backend(None)
    transformer, values = build_meta_transformer(backend)
    model = transformer.model
    mapped = MappedSafetensors(CKPT)
    names = checkpoint_names(mapped)
    used = 0

    # Everything outside the blocks (embeddings, head) is small: bf16 on the GPU.
    for name, child in model.named_children():
        if name != "blocks":
            used += fill(child, f"{name}.", mapped, names, "cuda")
    for name, param in list(model.named_parameters(recurse=False)):
        model.register_parameter(name, torch.nn.Parameter(
            mapped.get(names[name]).to("cuda", torch.bfloat16), requires_grad=False))
        used += 1

    host_bytes = 0
    if quant == "bf16-offload":
        used += attach_offload(model, mapped, names)
    elif quant == "bf16":  # a GPU with room for the whole model (Modal L40S, H100)
        for index, block in enumerate(model.blocks):
            used += fill(block, f"blocks.{index}.", mapped, names, "cuda")
    elif quant == "fp8r":
        for index, block in enumerate(model.blocks):
            used += fill(block, f"blocks.{index}.", mapped, names, "cuda")
            to_fp8(block)
            torch.cuda.empty_cache()
        host = range(len(model.blocks) - host_blocks, len(model.blocks))
        host_bytes = attach_host_blocks(model, host)
    else:
        from torchao.quantization import quantize_
        config = quant_config(quant)
        for index, block in enumerate(model.blocks):
            used += fill(block, f"blocks.{index}.", mapped, names, "cuda")
            quantize_(block, config)
            torch.cuda.empty_cache()

    if quant != "bf16-offload" and used != len(names):
        raise KeyError(f"loaded {used} of {len(names)} checkpoint tensors")
    if host_bytes:
        log(step="host_blocks", blocks=host_blocks, host_mib=host_bytes // MIB)
    model.freqs = model._build_rope_freqs(model.dim // model.num_heads, 0)
    model.set_rope_time_offset(0)
    model.eval().requires_grad_(False)
    log(step="transformer", quant=quant, tensors=used,
        vram_mib=torch.cuda.memory_allocated() // MIB)
    return transformer, values


def attach_offload(model, mapped, names) -> int:
    """bf16 blocks stay memory-mapped on the host; each is copied to the GPU for its forward."""
    blocks = list(model.blocks)

    def pre(index):
        def hook(block, _args, _kwargs=None):
            fill(block, f"blocks.{index}.", mapped, names, "cuda")
        return hook

    def post(_block, _args, _output):
        _block.to("meta")

    for index, block in enumerate(blocks):
        block.register_forward_pre_hook(pre(index))
        block.register_forward_hook(post)
    return sum(1 for n in names if n.startswith("blocks."))


# ---------------------------------------------------------------- VAE and pipeline

class TaeDecodeVAE(torch.nn.Module):
    """Wan2.2's own VAE encoder (the model's inputs stay exact) with the tiny TAEHV decoder.

    TAEHV decodes the latents the diffusion model works in, without Wan's mean and std, and
    `StreamingTAEHV` keeps its causal state between chunks as Wan's cached decoder does. The
    pipeline clears only the Wan caches, so the TAE state is reset on the first chunk.
    """

    def __init__(self, wan_vae, tae_file: str) -> None:
        super().__init__()
        sys.path.insert(0, "/data/taehv")
        from taehv import TAEHV, StreamingTAEHV

        wan_vae.model.decoder = torch.nn.Module()  # drop the large decoder; clear_cache counts 0
        self.inner = wan_vae
        self.model = wan_vae.model  # stream() reads vae.model for the encoder and its checks
        self.mean, self.std = wan_vae.mean, wan_vae.std
        self.tae = TAEHV(checkpoint_path=f"/data/taehv/{tae_file}").eval().requires_grad_(False)
        self.streaming = StreamingTAEHV(self.tae)

    def clear_cache(self) -> None:
        self.inner.clear_cache()
        self.streaming.reset()

    def encode_to_latent(self, *args, **kwargs):
        return self.inner.encode_to_latent(*args, **kwargs)

    def decode_to_pixel(self, latent: torch.Tensor, first_chunk: bool = False) -> torch.Tensor:
        """[1, F, C, h, w] latents -> [1, frames, 3, H, W] pixels in [-1, 1], as Wan answers."""
        if first_chunk:
            self.streaming.reset()
        frames = []
        frame = self.streaming.decode(latent.to(torch.float16))
        while frame is not None:
            frames.append(frame)
            frame = self.streaming.decode()
        return torch.cat(frames, dim=1).float().mul(2).sub(1).clamp(-1, 1)


def load_vae(backend, which: str):
    vae = backend.WanVAEWrapper(model_name=str(BASE))
    if which == "wan":
        vae = vae.to(torch.bfloat16).to("cuda")
    elif which in ("tae", "tae-super"):
        tae_file = "taew2_2.pth" if which == "tae" else "taew2_2_super.pth"
        vae = TaeDecodeVAE(vae.to(torch.bfloat16), tae_file).to("cuda")
        vae.tae.to(torch.float16)
    else:
        raise SystemExit(f"unknown VAE {which!r}")
    gc.collect()
    log(step="vae", which=which, vram_mib=torch.cuda.memory_allocated() // MIB)
    return vae


def read_video(path: Path, max_frames: int | None) -> np.ndarray:
    import imageio.v3 as iio

    frames = iio.imread(path, plugin="pyav")
    if max_frames:
        frames = frames[:max_frames]
    return np.ascontiguousarray(frames[..., :3])


def run(args) -> None:
    from PIL import Image

    example = REPO / "assets" / "examples" / args.example
    prompt = (example / "prompt.txt").read_text(encoding="utf-8").strip()
    context = encode_prompt(prompt)

    # Windows lets CUDA spill into shared system memory when VRAM is full, which runs but is
    # many times slower. Cap PyTorch at the free VRAM so a run that does not fit fails instead.
    free, total = torch.cuda.mem_get_info()
    torch.cuda.set_per_process_memory_fraction((free - 256 * MIB) / total)
    log(step="cap", free_mib=free // MIB, cap_mib=(free - 256 * MIB) // MIB)
    torch.cuda.reset_peak_memory_stats()
    t0 = time.perf_counter()
    transformer, values = load_transformer(args.quant, args.host_blocks)
    backend = _backend(None)
    vae = load_vae(backend, args.vae)
    pipe = WanVideoEditPipeline(transformer, CachedTextEncoder(context), vae, values)
    log(step="loaded", seconds=round(time.perf_counter() - t0, 1),
        vram_mib=torch.cuda.memory_allocated() // MIB,
        peak_mib=torch.cuda.max_memory_allocated() // MIB)
    if args.load_only:
        return

    video = read_video(example / "input.mp4", args.max_frames)
    reference = Image.open(example / "reference.png").convert("RGB")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # Time per stage: transformer forwards, VAE encode, VAE decode (synchronised, so exact).
    stage = {"dit": 0.0, "encode": 0.0, "decode": 0.0}

    def timed(name, fn):
        def wrapper(*a, **k):
            torch.cuda.synchronize()
            start = time.perf_counter()
            result = fn(*a, **k)
            torch.cuda.synchronize()
            stage[name] += time.perf_counter() - start
            return result
        return wrapper

    pipe.transformer.forward = timed("dit", pipe.transformer.forward)
    pipe.vae.encode_to_latent = timed("encode", pipe.vae.encode_to_latent)
    pipe.vae.decode_to_pixel = timed("decode", pipe.vae.decode_to_pixel)

    frames, chunk_times = [], []
    if args.profile:
        from torch.profiler import ProfilerActivity, profile
        with torch.inference_mode():
            stream = pipe.stream(prompt, video[:13], reference, height=args.height,
                                 width=args.width, seed=args.seed)
            next(stream)  # chunk 0: warm-up
            with profile(activities=[ProfilerActivity.CUDA]) as prof:
                next(stream)
                torch.cuda.synchronize()
        print(prof.key_averages().table(sort_by="cuda_time_total", row_limit=25), flush=True)
        return
    torch.cuda.synchronize()
    last = time.perf_counter()
    with torch.inference_mode():
        for chunk in pipe.stream(prompt, video, reference, height=args.height,
                                 width=args.width, seed=args.seed):
            torch.cuda.synchronize()
            now = time.perf_counter()
            n = chunk.frames.shape[0]
            chunk_times.append((now - last, n))
            frames.append((np.clip(chunk.frames, 0, 1) * 255).round().astype(np.uint8))
            log(step="chunk", index=chunk.chunk_index, frames=n,
                seconds=round(now - last, 3), fps=round(n / (now - last), 2),
                **{k: round(v, 3) for k, v in stage.items()},
                peak_vram_mib=torch.cuda.max_memory_allocated() // MIB)
            stage.update(dit=0.0, encode=0.0, decode=0.0)
            last = now

    result = np.concatenate(frames)
    np.save(out / "frames.npy", result)
    import imageio.v3 as iio
    iio.imwrite(out / "output.mp4", result, fps=24, codec="libx264", quality=9)
    steady = chunk_times[1:] or chunk_times
    summary = {
        "quant": args.quant, "vae": args.vae, "size": list(result.shape[1:3]),
        "frames": int(result.shape[0]),
        "first_chunk_seconds": round(chunk_times[0][0], 2),
        "steady_fps": round(sum(n for _, n in steady) / sum(t for t, _ in steady), 2),
        "peak_vram_mib": torch.cuda.max_memory_allocated() // MIB,
        "gpu": torch.cuda.get_device_name(0),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    log(step="summary", **summary)


def compare(args) -> None:
    """PSNR and SSIM of each run against the reference run, frame by frame."""
    from skimage.metrics import peak_signal_noise_ratio, structural_similarity

    ref = np.load(Path(args.reference) / "frames.npy")
    for other in args.runs:
        frames = np.load(Path(other) / "frames.npy")
        n = min(len(ref), len(frames))
        psnr = [peak_signal_noise_ratio(ref[i], frames[i], data_range=255) for i in range(n)]
        ssim = [structural_similarity(ref[i], frames[i], channel_axis=2, data_range=255)
                for i in range(n)]
        log(run=other, frames=n, psnr=round(float(np.mean(psnr)), 2),
            ssim=round(float(np.mean(ssim)), 4))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--quant", default="fp8",
                   choices=["bf16", "fp8r", "fp8", "fp8-wo", "int8", "int4", "bf16-offload"])
    r.add_argument("--vae", default="wan")
    r.add_argument("--example", default="dance_01")
    r.add_argument("--height", type=int)
    r.add_argument("--width", type=int)
    r.add_argument("--max-frames", type=int, default=61)
    r.add_argument("--seed", type=int, default=42)
    r.add_argument("--load-only", action="store_true")
    r.add_argument("--profile", action="store_true")
    r.add_argument("--host-blocks", type=int, default=0)
    r.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("reference")
    c.add_argument("runs", nargs="+")
    args = parser.parse_args()
    run(args) if args.command == "run" else compare(args)


if __name__ == "__main__":
    main()

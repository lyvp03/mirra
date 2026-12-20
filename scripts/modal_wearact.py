"""WearAct-480p (webcam try-on) on Modal's GPUs: plan webcam-selfhost-local.md, option E.

Runs the same runner as on the RTX 4060 (scripts/wearact_lowmem.py) on a rented GPU, so the
numbers compare. The weights, the WearAct code and TAEHV live in the Modal volume
`wearact-data`, mounted on /data exactly as the local Docker volume is.

    pip install modal && python -m modal setup          # once: account and token
    modal run scripts/modal_wearact.py::prepare         # once: download about 23 GB into the volume
    modal run scripts/modal_wearact.py --gpu L40S --quant bf16
    modal run scripts/modal_wearact.py --gpu H100 --quant fp8r --height 480 --width 832

Each run prints the runner's JSON lines and saves output.mp4 under ./out/modal/.
Billing is per second while a container runs; the Starter plan's monthly credit covers tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent

app = modal.App("mirra-wearact")
volume = modal.Volume.from_name("wearact-data", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0")
    .pip_install("torch", "torchvision", index_url="https://download.pytorch.org/whl/cu128")
    .pip_install(
        "diffusers>=0.32.0", "transformers>=4.49.0", "accelerate>=1.0.0", "safetensors>=0.4.5",
        "einops>=0.8.0", "omegaconf>=2.3.0", "ftfy>=6.2.0", "sentencepiece>=0.2.0", "regex",
        "tqdm", "numpy", "pillow", "opencv-python-headless", "imageio", "imageio-ffmpeg", "av",
        "huggingface_hub[hf_xet]", "torchao", "scikit-image",
    )
    .add_local_file(HERE / "wearact_lowmem.py", "/scripts/wearact_lowmem.py")
)


@app.function(image=image, volumes={"/data": volume}, timeout=3600, cpu=4, memory=8192)
def prepare() -> None:
    """Clone WearAct and TAEHV and download the weights into the volume (skips what exists)."""
    import subprocess

    from huggingface_hub import snapshot_download

    for name, url in (
        ("WearAct", "https://github.com/TaobaoTmall-AlgorithmProducts/WearAct.git"),
        ("taehv", "https://github.com/madebyollin/taehv.git"),
    ):
        if not Path(f"/data/{name}").exists():
            subprocess.run(["git", "clone", "-q", "--depth", "1", url, f"/data/{name}"], check=True)
    snapshot_download(
        "Wan-AI/Wan2.2-TI2V-5B", local_dir="/data/weights/Wan2.2-TI2V-5B",
        allow_patterns=["config.json", "Wan2.2_VAE.pth", "models_t5_umt5-xxl-enc-bf16.pth",
                        "google/umt5-xxl/*"],
    )
    snapshot_download("TaobaoTmall-AlgorithmProducts/WearAct-480p",
                      local_dir="/data/weights/WearAct-480p")
    volume.commit()
    print("prepared", flush=True)


@app.function(image=image, volumes={"/data": volume}, gpu="L40S", timeout=1800,
              cpu=8, memory=49152)
def bench(args: list[str], tag: str) -> dict:
    """Run the runner once on the GPU; answer its summary, its log and the output video."""
    import subprocess

    out = f"/data/out/modal-{tag}"
    proc = subprocess.run(
        ["python", "-u", "/scripts/wearact_lowmem.py", "run", *args, "--out", out],
        capture_output=True, text=True,
    )
    lines = [line for line in proc.stdout.splitlines() if line.startswith("{")]
    if proc.returncode != 0:
        return {"error": proc.stderr[-3000:], "log": lines}
    volume.commit()  # the T5 cache and the outputs stay for later runs
    return {
        "log": lines,
        "summary": json.loads(Path(out, "summary.json").read_text()),
        "video": Path(out, "output.mp4").read_bytes(),
    }


@app.local_entrypoint()
def main(gpu: str = "L40S", quant: str = "bf16", vae: str = "tae", height: int = 0,
         width: int = 0, max_frames: int = 61, example: str = "dance_01") -> None:
    args = ["--quant", quant, "--vae", vae, "--max-frames", str(max_frames), "--example", example]
    if height and width:
        args += ["--height", str(height), "--width", str(width)]
    tag = f"{gpu}-{quant}-{vae}-{height or 'auto'}x{width or 'auto'}".lower()
    result = bench.with_options(gpu=gpu).remote(args, tag)
    for line in result.get("log", []):
        print(line)
    if "error" in result:
        print(result["error"])
        raise SystemExit(1)
    target = Path("out/modal") / f"{tag}.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(result["video"])
    print(json.dumps(result["summary"]), f"-> {target}")

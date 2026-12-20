# GPU image to run WearAct-480p (webcam try-on) on this machine: plan webcam-selfhost-local.md,
# phase 0 step 4. Not part of the app. Build: docker build -t mirra/bench-gpu docker/bench-gpu
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ffmpeg libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cu128

# WearAct's requirements.txt, plus torchao for FP8 / INT4 weights. The repo and the weights are
# mounted from the volume wearact_data.
RUN pip install --no-cache-dir \
    "diffusers>=0.32.0" "transformers>=4.49.0" "accelerate>=1.0.0" "safetensors>=0.4.5" \
    "einops>=0.8.0" "omegaconf>=2.3.0" "ftfy>=6.2.0" "sentencepiece>=0.2.0" regex tqdm numpy pillow \
    opencv-python-headless imageio imageio-ffmpeg decord av "huggingface_hub[hf_xet]" requests \
    fastapi uvicorn websockets openai uvloop torchao

WORKDIR /data/WearAct

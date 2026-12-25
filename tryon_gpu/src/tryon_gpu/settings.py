from __future__ import annotations

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment `TRYON_GPU_*`. The service key is ai-service's SELFHOST_TRYON_KEY."""

    model_config = SettingsConfigDict(env_prefix="TRYON_GPU_", env_file=".env", extra="ignore")

    service_key: SecretStr = SecretStr("")
    backend: str = "fake"  # fake | wearact

    max_seconds_limit: int = 60  # largest max_seconds a session may ask for
    connect_timeout_seconds: float = 30.0  # an opened session without a WebSocket is dropped
    idle_seconds: float = 5.0  # a WebSocket without input frames this long is closed
    token_grace_seconds: int = 120  # token lifetime beyond max_seconds
    max_garment_bytes: int = 10 * 1024 * 1024
    max_frame_bytes: int = 2 * 1024 * 1024

    # wearact backend (paths as in the Modal volume and the local Docker volume)
    wearact_root: str = "/data/WearAct"
    weights_dir: str = "/data/weights"
    latent_hw: str = "30,52"  # 480 x 832, landscape: a laptop webcam
    output_quality: int = 70
    # tae: TAEHV's tiny decoder (backends/tae.py), 30 fps on an H100 measured 2026-12-20;
    # wan: Wan2.2's own VAE decoder, 20 fps and slightly sharper
    decoder: Literal["wan", "tae"] = "tae"
    taehv_dir: str = "/data/taehv"
    tae_checkpoint: str = "taew2_2.pth"
    # The T5 embeddings of every prompt (backends/wearact.py, write_prompt_cache). When the file
    # holds them all, the 11 GB text encoder is not loaded; empty, missing or short of a prompt,
    # it is, as before.
    prompt_cache: str = ""

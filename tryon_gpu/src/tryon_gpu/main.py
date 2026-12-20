"""ASGI entry: `uvicorn tryon_gpu.main:app` (settings from TRYON_GPU_* env)."""

from tryon_gpu.app import create_app

app = create_app()

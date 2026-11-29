"""PersonDetector on MediaPipe Pose Landmarker (B3 2-3).

The model file is not part of the repository: `python scripts/fetch_models.py` downloads it.
MediaPipe is imported on first use, so services that never check photos do not load it.
"""

from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import Any

from ai_service.core.errors import AppError
from ai_service.domain.images import PersonBox

MAX_PEOPLE = 3  # enough to know there is more than one
VISIBILITY = 0.5
# Pose landmark indices: shoulders, hips, ankles (plan 2.1).
FULL_BODY = (11, 12, 23, 24, 27, 28)


def to_box(landmarks: list[Any]) -> PersonBox:
    """One detected pose (normalised landmarks with `visibility`) as a PersonBox."""
    xs = [min(max(p.x, 0.0), 1.0) for p in landmarks]
    ys = [min(max(p.y, 0.0), 1.0) for p in landmarks]
    full_body = all(
        landmarks[i].visibility > VISIBILITY
        and 0.0 <= landmarks[i].x <= 1.0
        and 0.0 <= landmarks[i].y <= 1.0
        for i in FULL_BODY
    )
    return PersonBox(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), full_body)


class MediaPipePersonDetector:
    def __init__(self, model_path: Path) -> None:
        self._model_path = model_path
        self._landmarker: Any = None
        self._lock = threading.Lock()  # the landmarker is not thread safe

    def detect(self, image: bytes) -> list[PersonBox]:
        import mediapipe as mp
        import numpy as np
        from PIL import Image

        with Image.open(io.BytesIO(image)) as opened:
            pixels = np.asarray(opened.convert("RGB"))
        with self._lock:
            landmarker = self._load(mp)
            result = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels))
        return [to_box(pose) for pose in result.pose_landmarks]

    def _load(self, mp: Any) -> Any:
        if self._landmarker is None:
            if not self._model_path.is_file():
                raise AppError(
                    "FEATURE_DISABLED",
                    f"No pose model at {self._model_path}: run scripts/fetch_models.py",
                )
            vision = mp.tasks.vision
            options = vision.PoseLandmarkerOptions(
                # The bytes, not the path: MediaPipe cannot open non-ASCII paths on Windows.
                base_options=mp.tasks.BaseOptions(model_asset_buffer=self._model_path.read_bytes()),
                running_mode=vision.RunningMode.IMAGE,
                num_poses=MAX_PEOPLE,
            )
            self._landmarker = vision.PoseLandmarker.create_from_options(options)
        return self._landmarker

"""Download the on-device models ai_service needs (not committed to the repository).

Usage: python scripts/fetch_models.py
The MediaPipe pose model checks that an uploaded photo shows one whole person (UC12.2).
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MODELS = {
    "pose_landmarker_lite.task": (
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
        "pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
    ),
}


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # Windows consoles: non-ASCII paths
    target_dir = REPO / "ai_service" / ".models"
    target_dir.mkdir(parents=True, exist_ok=True)
    for name, url in MODELS.items():
        target = target_dir / name
        if not target.is_file():
            print(f"downloading {url}")
            partial = target.with_suffix(".part")
            urllib.request.urlretrieve(url, partial)
            partial.replace(target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        print(f"{target}  sha256={digest}")


if __name__ == "__main__":
    main()

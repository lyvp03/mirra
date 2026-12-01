"""Process-wide logging setup (plain text; traces go through core.telemetry)."""

from __future__ import annotations

import logging

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(level: str = "INFO") -> None:
    # basicConfig is a no-op when handlers already exist (uvicorn, pytest), so it never fights them.
    logging.basicConfig(level=level.upper(), format=FORMAT)
    logging.getLogger("core_api").setLevel(level.upper())

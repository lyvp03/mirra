"""WebcamSweepJob (B6 4-3): every minute, close the sessions nobody ended."""

from __future__ import annotations

import logging

from ai_service.services.webcam import WebcamService

logger = logging.getLogger(__name__)


class WebcamSweepJob:
    def __init__(self, service: WebcamService) -> None:
        self._service = service

    async def run(self) -> None:
        if expired := await self._service.sweep_stale():
            logger.info("Webcam sweep: %d abandoned sessions closed", expired)

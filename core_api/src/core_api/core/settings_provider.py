"""SettingsProvider (B6 2): the business settings of B5 7-2. The database implementation
arrives with the `settings` table (roadmap C2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class SettingsProvider(ABC):
    @abstractmethod
    async def get(self, key: str) -> Any: ...

    @abstractmethod
    async def all(self) -> dict[str, Any]:
        """Every setting (`GET /internal/v1/settings`)."""

    @abstractmethod
    async def public(self) -> dict[str, Any]:
        """The settings the web may read (`GET /settings/public`)."""

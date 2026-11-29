"""SettingsProvider (B6 2): runtime settings owned by core (B5 7-2).

ai_service reads them through core (`adapters.core_settings`); every caller passes the value to use
when core has none, which today is the environment setting.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any


class SettingsProvider(ABC):
    @abstractmethod
    async def get(self, key: str, default: Any = None) -> Any: ...


class StaticSettings(SettingsProvider):
    """Fixed values: tests, and services started without core."""

    def __init__(self, values: Mapping[str, Any] | None = None) -> None:
        self.values = dict(values or {})

    async def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)

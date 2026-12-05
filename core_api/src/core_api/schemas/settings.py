"""Settings DTOs (B6 3-4; UC27)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class SettingOut(BaseModel):
    key: str
    value: Any
    public: bool  # the web reads it from /settings/public
    changed: bool  # False when the value was already this one: nothing was written

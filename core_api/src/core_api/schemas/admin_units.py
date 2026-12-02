"""Provinces and wards for the address form (B5 3-1; plan C4 section 2). No coordinates."""

from __future__ import annotations

from pydantic import BaseModel


class AdminUnitOut(BaseModel):
    code: str
    name: str


class AdminUnitList(BaseModel):
    items: list[AdminUnitOut]

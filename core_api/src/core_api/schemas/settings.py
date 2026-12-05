"""Settings and size-chart DTOs (B6 3-4; UC27; plan C9 D20, D21, D23)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from core_api.schemas.common import UtcDateTime


class SettingOut(BaseModel):
    key: str
    value: Any
    public: bool  # the web reads it from /settings/public
    changed: bool  # False when the value was already this one: nothing was written


# --------------------------------------------------------------------------- the editor (C9)


class SettingPut(BaseModel):
    """`PUT /admin/settings/{key}`. `terms_version` goes with a raised `photo.retention_days`
    (D20): both are written in one unit of work."""

    model_config = ConfigDict(extra="forbid")

    value: Any
    terms_version: Any = None


class SettingActor(BaseModel):
    id: UUID
    full_name: str


class SettingItem(BaseModel):
    key: str
    group: str  # the prefix of the key
    value: Any
    default: Any
    public: bool
    schema_: dict[str, Any] = Field(alias="schema")  # JSON Schema of the value (D21)
    updated_at: UtcDateTime | None  # the latest history row; None before any
    updated_by: SettingActor | None  # None: the seed or core-worker

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class SettingList(BaseModel):
    items: list[SettingItem]


class SettingHistoryOut(BaseModel):
    value: Any
    previous: Any  # the value before; None for the first row
    created_at: UtcDateTime
    actor: SettingActor | None


class SettingHistoryPage(BaseModel):
    items: list[SettingHistoryOut]
    page: int
    page_size: int
    total: int


# --------------------------------------------------------------------------- size charts (D23)


_Text = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00]*$"),
]
_Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]*$"),
]


class Measurements(BaseModel):
    """As the seed writes it: the measures shown, then one row per size with `size` and a text
    per measure (ranges such as "82-85"); other columns such as `weight_kg` may follow."""

    model_config = ConfigDict(extra="forbid")

    measures: Annotated[list[_Text], Field(min_length=1, max_length=20)]
    rows: Annotated[list[dict[_Text, _Text]], Field(min_length=1, max_length=30)]

    @model_validator(mode="after")
    def _sizes(self) -> Measurements:
        if len(set(self.measures)) != len(self.measures):
            raise ValueError("measures repeat")
        sizes = [row.get("size") for row in self.rows]
        if None in sizes:
            raise ValueError("every row has a size")
        if len(set(sizes)) != len(sizes):
            raise ValueError("a size appears once")
        if any(len(row) > 21 for row in self.rows):
            raise ValueError("at most 20 columns besides size")
        return self


class SizeChartPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _Name
    measurements: Measurements


class SizeChartDetail(BaseModel):
    id: UUID
    name: str
    measurements: dict[str, Any]

"""core.provinces and core.wards (B4 4.3): official codes are the keys, loaded by the seed."""

from __future__ import annotations

from sqlalchemy import Double, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from core_api.models.base import Base


class Province(Base):
    __tablename__ = "provinces"

    code: Mapped[str] = mapped_column(String(5), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Ward(Base):
    __tablename__ = "wards"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    province_code: Mapped[str] = mapped_column(String(5), ForeignKey("core.provinces.code"))
    name: Mapped[str] = mapped_column(String(100))
    lat: Mapped[float] = mapped_column(Double)  # centre, for the shipping distance (BR11)
    lng: Mapped[float] = mapped_column(Double)

"""Bounds of query parameters shared by routes: values the database cannot hold are refused
here, as validation errors, instead of failing inside a query."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import Query

MAX_PAGE = 1_000_000
FIRST_DAY = date(2000, 1, 1)
LAST_DAY = date(2999, 12, 31)

PageNumber = Annotated[int, Query(ge=1, le=MAX_PAGE)]  # B5 1-3
FromDay = Annotated[date, Query(alias="from", ge=FIRST_DAY, le=LAST_DAY)]
ToDay = Annotated[date, Query(alias="to", ge=FIRST_DAY, le=LAST_DAY)]
OptionalFromDay = Annotated[date | None, Query(alias="from", ge=FIRST_DAY, le=LAST_DAY)]
OptionalToDay = Annotated[date | None, Query(alias="to", ge=FIRST_DAY, le=LAST_DAY)]

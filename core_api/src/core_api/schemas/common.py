"""Formats shared by several answers (B5 1-2)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from pydantic import PlainSerializer

# ISO 8601 in UTC with a Z; the web shows Vietnam time.
UtcDateTime = Annotated[
    datetime,
    PlainSerializer(
        lambda value: value.astimezone(UTC).isoformat().replace("+00:00", "Z"), return_type=str
    ),
]

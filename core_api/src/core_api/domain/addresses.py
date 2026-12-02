"""AddressBook (UC04.2, UC04.3; plan C4 rule 1): at most 5 addresses, and exactly one default
while the book is not empty."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from uuid import UUID

MAX_ADDRESSES = 5  # UC04.2


class DefaultChange(StrEnum):
    NONE = "NONE"
    MAKE_DEFAULT = "MAKE_DEFAULT"
    REFUSED = "REFUSED"  # unsetting the default would leave none


class AddressBook:
    def can_add(self, count: int) -> bool:
        return count < MAX_ADDRESSES

    def default_on_add(self, count: int, wanted: bool) -> bool:
        """The first address becomes the default; a later one when asked."""
        return count == 0 or wanted

    def default_change(self, is_default: bool, wanted: bool | None) -> DefaultChange:
        if wanted is None or wanted == is_default:
            return DefaultChange.NONE
        return DefaultChange.MAKE_DEFAULT if wanted else DefaultChange.REFUSED

    def next_default(self, remaining: Iterable[tuple[UUID, datetime]]) -> UUID | None:
        """After the default is deleted, the newest remaining address takes over."""
        newest = max(remaining, key=lambda item: (item[1], item[0]), default=None)
        return None if newest is None else newest[0]

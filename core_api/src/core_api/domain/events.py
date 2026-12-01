"""The events core publishes (B5 6-2). They carry ids only: whoever reads one fetches the
latest data, so their order does not matter."""

from __future__ import annotations

from enum import StrEnum

CATALOG_STREAM = "mirra:events:catalog"
SETTINGS_STREAM = "mirra:events:settings"

PRODUCT_CHANGED = "product.changed"  # product_id, change
FAQ_CHANGED = "faq.changed"  # faq_id, change
SETTINGS_UPDATED = "settings.updated"  # key


class Change(StrEnum):
    CREATED = "CREATED"
    UPDATED = "UPDATED"
    VISIBILITY = "VISIBILITY"  # products
    DELETED = "DELETED"


class FaqKind(StrEnum):
    FAQ = "FAQ"
    POLICY = "POLICY"

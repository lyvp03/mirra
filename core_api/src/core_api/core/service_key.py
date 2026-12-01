"""The key the AI service shows core (B5 2-5): `X-Service-Key`, compared in constant time."""

from __future__ import annotations

import secrets

HEADER = "x-service-key"


def is_service_key(received: str | None, expected: str) -> bool:
    """False when no key is configured: then nobody is the AI service."""
    if not expected or received is None:
        return False
    # Bytes: headers arrive as Latin-1 text, and the comparison takes only ASCII text.
    return secrets.compare_digest(received.encode("latin-1", "replace"), expected.encode())

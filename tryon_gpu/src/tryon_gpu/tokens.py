"""Per-session stream tokens: `<session id>.<expiry unix seconds>.<HMAC-SHA256>`.

ai-service hands the token to the browser, which presents it on the WebSocket; the service key
itself never reaches the browser. The HMAC key is derived from the service key, so one secret
configures both.
"""

from __future__ import annotations

import base64
import hashlib
import hmac


class InvalidToken(Exception):
    pass


def derive_secret(service_key: str) -> bytes:
    return hashlib.sha256(b"tryon-gpu stream token\0" + service_key.encode()).digest()


def _sign(secret: bytes, payload: str) -> str:
    digest = hmac.new(secret, payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def issue(secret: bytes, session_id: str, expires_at: int) -> str:
    payload = f"{session_id}.{expires_at}"
    return f"{payload}.{_sign(secret, payload)}"


def verify(secret: bytes, token: str, now: float) -> str:
    """The session id of a valid, unexpired token; InvalidToken otherwise."""
    parts = token.split(".")
    if len(parts) != 3 or not parts[1].isdigit():
        raise InvalidToken("malformed")
    session_id, expires_at, signature = parts
    if not hmac.compare_digest(signature, _sign(secret, f"{session_id}.{expires_at}")):
        raise InvalidToken("bad signature")
    if now >= int(expires_at):
        raise InvalidToken("expired")
    return session_id

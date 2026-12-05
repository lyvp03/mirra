"""Which cores the contract tests ask: the fake always, the real one when it is configured."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

URL_VAR = "CONTRACT_CORE_URL"  # e.g. http://127.0.0.1:8010, without /api/v1
KEY_VAR = "CONTRACT_SERVICE_KEY"  # core's INTERNAL_SERVICE_KEY
# Password of the fixture users on the real core (scripts/contract_core.py adds them); the cart
# cases sign in with it.
PASSWORD_VAR = "CONTRACT_USER_PASSWORD"
# Set by scripts/contract_core.py when it starts ai_service beside core (roadmap C9): the real-only
# cases that need ai's internal API (CON-26) and core's event stream (CON-25) read them.
AI_URL_VAR = "CONTRACT_AI_URL"  # e.g. http://127.0.0.1:8011
REDIS_VAR = "CONTRACT_REDIS_URL"  # the Redis database core and ai share in that run


def contract_targets(env: Mapping[str, str]) -> list[str]:
    configured = [name for name in (URL_VAR, KEY_VAR) if env.get(name)]
    if len(configured) == 1:
        missing = KEY_VAR if configured == [URL_VAR] else URL_VAR
        raise pytest.UsageError(f"{configured[0]} is set but {missing} is not")
    return ["fake", "real"] if configured else ["fake"]

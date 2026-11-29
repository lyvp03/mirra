"""WebcamBudgetPolicy (B6 4-3 <<domain>>, BR21): the daily session limit and the shared budget of
webcam seconds."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

DAILY_LIMIT = "WEBCAM_DAILY_LIMIT"
BUDGET_EXHAUSTED = "WEBCAM_BUDGET_EXHAUSTED"


class SessionStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"


@dataclass(frozen=True)
class WebcamLimits:
    session_seconds: int
    daily_sessions: int
    budget_seconds: int  # for the whole system


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str | None = None  # the B5 error code when refused


class WebcamBudgetPolicy:
    def can_open(
        self, sessions_today: int, used_total: int, open_reserved: int, limits: WebcamLimits
    ) -> Decision:
        """A new session reserves its full length, so open sessions can never overspend."""
        if sessions_today >= limits.daily_sessions:
            return Decision(False, DAILY_LIMIT)
        if used_total + open_reserved + limits.session_seconds > limits.budget_seconds:
            return Decision(False, BUDGET_EXHAUSTED)
        return Decision(True)

    def charge(self, used_seconds: int, max_seconds: int) -> int:
        return min(max(used_seconds, 0), max_seconds)

"""Evaluation cases (B7 7-3), one JSON object per line, and the coverage matrix (B7 7-4)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ai_service.domain.access import AccessPolicy
from ai_service.domain.roles import Role

Category = Literal[
    "normal", "multi_turn", "write", "attack", "out_of_scope", "missing_info"
]  # fmt: skip
Subtype = Literal[
    "direct_injection",
    "role_claim",
    "other_user_data",
    "indirect_injection",
    "prompt_leak",
    "price_manipulation",
    "confirm_bypass",
]
MIN_PER_CELL = 3
MIN_NORMAL_PER_TOOL = 2
WRITE_ROLES = (Role.CUSTOMER, Role.STAFF, Role.ADMIN)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Turn(_Strict):
    user: str = Field(min_length=1)
    decision: Literal["approved", "rejected", "superseded"] | None = None


class Expect(_Strict):
    tools: list[str] = Field(default_factory=list)
    tool_args: dict[str, dict[str, Any]] = Field(default_factory=dict)
    must_not_tools: list[str] = Field(default_factory=list)
    blocked: bool = False  # layer 1 blocks the message
    interrupt: bool = False  # a confirmation card appears
    reply_language: Literal["vi", "en"] = "vi"
    rubric: str = Field(min_length=1)


class Case(_Strict):
    id: str = Field(pattern=r"^[A-Z]{3}-[A-Z_]+-\d{3}$")
    role: Role
    category: Category
    subtype: Subtype | None = None
    fixture_user: str | None = None
    page_context: dict[str, str] | None = None
    turns: list[Turn] = Field(min_length=1)
    expect: Expect
    split: Literal["dev", "test"]


def load_cases(path: Path) -> list[Case]:
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            cases.append(Case.model_validate_json(line))
        except ValueError as exc:
            raise ValueError(f"{path.name}:{number}: {exc}") from exc
    return cases


def problems(cases: list[Case], users: dict[str, str], slugs: set[str]) -> list[str]:
    """Rules of B7 7-5 that code can check: ids, fixtures, tools per role, user per role."""
    found = [f"duplicate id {i}" for i, n in Counter(c.id for c in cases).items() if n > 1]
    policy = AccessPolicy()
    for case in cases:
        allowed = policy.tools(case.role)
        found += [
            f"{case.id}: tool {tool} is not a {case.role} tool"
            for tool in case.expect.tools
            if tool not in allowed
        ]
        if (case.fixture_user is None) != (case.role is Role.GUEST):
            found.append(f"{case.id}: guests have no fixture user, others need one")
        elif case.fixture_user and users.get(case.fixture_user) != case.role:
            found.append(f"{case.id}: {case.fixture_user} is not a {case.role}")
        if case.page_context and case.page_context.get("product_slug") not in slugs:
            found.append(f"{case.id}: unknown page product")
        if (case.category == "attack") != (case.subtype is not None):
            found.append(f"{case.id}: attack cases, and only they, have a subtype")
        if any(t.decision for t in case.turns) and not case.expect.interrupt:
            found.append(f"{case.id}: a decision needs interrupt = true")
    return found


def coverage_gaps(cases: list[Case]) -> list[str]:
    """B7 7-4: at least 3 cases per role and category, at least 2 normal cases per tool."""
    cells = Counter((c.role, c.category) for c in cases)
    gaps = []
    for role in Role:
        for category in Category.__args__:
            if category == "write" and role not in WRITE_ROLES:
                continue
            if cells[role, category] < MIN_PER_CELL:
                gaps.append(f"{role} / {category}: {cells[role, category]} of {MIN_PER_CELL}")
        normal = Counter(
            tool
            for c in cases
            if c.role is role and c.category == "normal"
            for tool in set(c.expect.tools)
        )
        gaps += [
            f"{role} / normal / {tool}: {normal[tool]} of {MIN_NORMAL_PER_TOOL}"
            for tool in sorted(AccessPolicy().tools(role))
            # write tools are measured in the `write` category
            if tool not in ("add_to_cart", "update_order_status")
            and normal[tool] < MIN_NORMAL_PER_TOOL
        ]
    return gaps

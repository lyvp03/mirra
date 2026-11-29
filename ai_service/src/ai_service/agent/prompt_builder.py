"""PromptBuilder (B6 4-1, B7 5-2, 5-7).

System prompt = base, then the role file, then the context (Vietnam time, product page), then the
tools-exhausted line when the 5-call limit is reached. Prompts are English files in
agent/prompts/, loaded once; `version` = first 8 hex chars of SHA-256 over base + role file.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, StrictUndefined

from ai_service.domain.chat import VN_TZ, PageContext
from ai_service.domain.roles import Role

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


class PromptBuilder:
    def __init__(self, prompts_dir: Path = PROMPTS_DIR) -> None:
        def read(name: str) -> str:
            return (prompts_dir / name).read_text(encoding="utf-8").strip()

        self._base = read("base.md")
        self._roles = {role: read(f"role_{role.value.lower()}.md") for role in Role}
        # Plain text, not HTML: no autoescape. StrictUndefined turns a typo into an error.
        # trim_blocks: a `{% if %}` line leaves no blank line behind.
        env = Environment(undefined=StrictUndefined, autoescape=False, trim_blocks=True)
        self._context = env.from_string(read("context.md.j2"))
        # B7 2-7 gives this line in Vietnamese prose; B7 5-1: prompts are English.
        self.tools_exhausted_text = read("tools_exhausted.md")

    def system_prompt(
        self, role: Role, page: PageContext | None, now: datetime, tools_exhausted: bool
    ) -> str:
        # Template variables as in the design (B7 5-4): `now` (Vietnam time), `page_context`.
        context = self._context.render(now=now.astimezone(VN_TZ), page_context=page)
        parts = [self._base, self._roles[role], context.strip()]
        if tools_exhausted:
            parts.append(self.tools_exhausted_text)
        return "\n\n".join(parts)

    @property
    def static_text(self) -> str:
        """The fixed part of every system prompt (base + all role files): the leak reference."""
        return "\n\n".join([self._base, *self._roles.values()])

    def version(self, role: Role) -> str:
        digest = hashlib.sha256((self._base + self._roles[role]).encode("utf-8"))
        return digest.hexdigest()[:8]

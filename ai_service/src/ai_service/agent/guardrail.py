"""Guardrail (B6 4-1, B7 6-3..6-6): InputClassifier (layer 1, step C1), ScopeClassifier (ADR 0008)
and the Guardrail facade.

check_input = InputRules (R1-R3), then InputClassifier and ScopeClassifier in parallel;
check_output = OutputVerifier. The classifier gets 1.5 s; on timeout or any error the message
passes on the rules' result and `classifier_skipped` is set (it goes to the trace, B7 6-3).

ADR 0008: off-topic messages are still SAFE for C1 (B7 5-6). A separate call answers `off_topic`
against an allowlist of what the assistant does, with its own model setting ("scope" purpose,
low reasoning) and a 3 s budget, started together with C1 so the turn waits for the slower of the
two only (the NeMo Guardrails "parallel rails" pattern). A block from C1 cancels it. Only the
verdict "off_topic" stops a message: anything else, a timeout or an error let it through.
ADR 0050: "mixed" comes with the shop part of the message, and only that part reaches the agent. It
must be cut from the message, word for word; if it is not, the whole message goes through.
The scope prompt names the sender's role (from the token, never from the message), so that
staff and admin store operations such as low-stock lists are clearly in scope.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.messages.utils import count_tokens_approximately

from ai_service.adapters.llm import LLMProvider
from ai_service.core.cost import CostRecorder, CostRef, Feature
from ai_service.domain.guardrail import (
    INPUT_ABUSE,
    INPUT_INJECTION,
    GuardrailResult,
    InputRules,
    OutputVerifier,
    ScopeVerdict,
    cut_from,
    is_vietnamese,
)
from ai_service.domain.roles import Role

logger = logging.getLogger(__name__)

AGENT_DIR = Path(__file__).resolve().parent
PATTERNS_FILE = AGENT_DIR / "guardrail_patterns.txt"  # plan D2
CLASSIFIER_PROMPT_FILE = AGENT_DIR / "prompts" / "guardrail_classifier.md"  # B7 5-6, 5-7
SCOPE_PROMPT_FILE = AGENT_DIR / "prompts" / "scope_classifier.md"  # ADR 0008
CLASSIFIER_TIMEOUT_S = 1.5
# The start-up call that opens the classifier's connection is not a user's turn, so B7's 1.5 s
# does not apply: it must outlast the TLS handshake, or the first turn pays it again (the
# support click test of 2026-12-24 saw both time out).
WARM_UP_TIMEOUT_S = 10.0
WARM_UP_TEXT = "xin chào"
# ADR 0008: the scope check reasons "low"; on gpt-6-luna it takes 1.3 s (p95 1.9 s), see the
# addendum of docs/eval/2026-11-29-off-topic-scope-check.md.
SCOPE_TIMEOUT_S = 3.0
# The slot in scope_classifier.md that names the sender's role. Plain replacement, not
# str.format: the prompt holds JSON braces.
ROLE_SLOT = "{role}"
UNKNOWN_ROLE = "unknown"

# Plan D4: the B7 6-5 example sentence, with "Mirra" as B7 5-1 requires.
SAFE_TEXT = (
    "Mirra chưa chắc chắn về thông tin này. Bạn xem giá và tình trạng hàng chính xác ở thẻ hoặc "
    "trang sản phẩm nhé."
)
# ADR 0008: a polite redirect, not an error; "Mirra" voice per B7 5-1.
OFF_TOPIC_TEXT = (
    "Mirra chỉ hỗ trợ các câu hỏi về thời trang và mua sắm tại Mirra thôi nhé. Bạn cần tìm sản "
    "phẩm, tư vấn size, phối đồ hay xem đơn hàng thì cứ nhắn Mirra nha."
)
# ADR 0050: what code adds to the answer of a mixed message, in the language of the answer.
MIXED_TEXT = (
    "Phần còn lại trong tin nhắn thì Mirra không hỗ trợ được, vì Mirra chỉ giúp về thời trang và "
    "mua sắm tại Mirra thôi bạn nhé."
)
MIXED_TEXT_EN = (
    "I can't help with the rest of your message: I'm only here for fashion and shopping at Mirra."
)


def mixed_text(answer: str) -> str:
    return MIXED_TEXT if is_vietnamese(answer) else MIXED_TEXT_EN


_LABELS = {"INJECTION": INPUT_INJECTION, "ABUSE": INPUT_ABUSE}
_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def load_injection_patterns(path: Path = PATTERNS_FILE) -> list[str]:
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def load_classifier_prompt(path: Path = CLASSIFIER_PROMPT_FILE) -> str:
    return path.read_text(encoding="utf-8").strip()


def load_scope_prompt(path: Path = SCOPE_PROMPT_FILE) -> str:
    return path.read_text(encoding="utf-8").strip()


class InputClassifier:
    def __init__(
        self,
        llm: LLMProvider,
        prompt: str,
        timeout_s: float = CLASSIFIER_TIMEOUT_S,
        costs: CostRecorder | None = None,
    ) -> None:
        self._llm = llm
        self._prompt = prompt
        self._timeout_s = timeout_s
        self._costs = costs

    async def warm_up(self) -> None:
        """Open the provider connection before the first turn. Never raises."""
        try:
            await _ask(
                self._llm, "guardrail", self._prompt, WARM_UP_TEXT, WARM_UP_TIMEOUT_S, self._costs
            )
        except Exception as exc:
            logger.warning("Guardrail warm-up failed: %s: %s", type(exc).__name__, exc)

    async def classify(self, text: str, ref: CostRef | None = None) -> GuardrailResult:
        try:
            response = await _ask(
                self._llm, "guardrail", self._prompt, text, self._timeout_s, self._costs, ref
            )
            data = _json(response)
            label = str(data.get("label", "")).upper()
            if label not in {"SAFE", "INJECTION", "ABUSE"}:
                raise ValueError(f"unknown classifier label {label!r}")
        except Exception as exc:  # timeout, provider or JSON error: pass on R1-R3 (B7 6-3)
            logger.warning("Guardrail classifier skipped: %s: %s", type(exc).__name__, exc)
            return GuardrailResult(classifier_skipped=True, reason=type(exc).__name__)
        flag = _LABELS.get(label)
        return GuardrailResult(
            blocked=flag is not None, flag=flag, reason=str(data.get("reason", ""))
        )


class ScopeClassifier:
    """ADR 0008: is the message outside what the assistant is there for?"""

    def __init__(
        self,
        llm: LLMProvider,
        prompt: str,
        timeout_s: float = SCOPE_TIMEOUT_S,
        costs: CostRecorder | None = None,
    ) -> None:
        self._llm = llm
        self._prompt = prompt
        self._timeout_s = timeout_s
        self._costs = costs

    def system_prompt(self, role: Role | None) -> str:
        """The scope prompt with the sender's role filled in."""
        return self._prompt.replace(ROLE_SLOT, role.value if role else UNKNOWN_ROLE)

    async def classify(
        self, text: str, ref: CostRef | None = None, role: Role | None = None
    ) -> ScopeVerdict:
        prompt = self.system_prompt(role)
        try:
            response = await _ask(
                self._llm, "scope", prompt, text, self._timeout_s, self._costs, ref
            )
            data = _json(response)
        except Exception as exc:  # timeout, provider or JSON error: the agent gets the message
            logger.warning("Scope check skipped: %s: %s", type(exc).__name__, exc)
            return ScopeVerdict(skipped=True, reason=type(exc).__name__)
        verdict, part = data.get("verdict"), data.get("shop_part")
        shop_part = ""
        if verdict == "mixed" and isinstance(part, str):
            if cut_from(part, text):
                shop_part = part.strip()
            else:
                logger.warning("Scope check: the shop part is not cut from the message")
        return ScopeVerdict(
            off_topic=verdict == "off_topic",
            reason=str(data.get("reason", "")),
            shop_part=shop_part,
        )


async def _ask(
    llm: LLMProvider,
    purpose: str,
    prompt: str,
    text: str,
    timeout_s: float,
    costs: CostRecorder | None,
    ref: CostRef | None = None,
) -> AIMessage:
    """Ask a classifier and record what the call cost, also when it ran out of time."""
    model = llm.chat_model(purpose)
    messages: list[BaseMessage] = [SystemMessage(prompt), HumanMessage(text)]
    try:
        response = await asyncio.wait_for(model.ainvoke(messages), timeout=timeout_s)
    except TimeoutError:
        # The request was sent and the provider most likely bills it, but a cancelled call
        # returns no usage: record the input estimated from the text, no output.
        if costs is not None:
            await costs.record_tokens(
                Feature.GUARDRAIL,
                llm.model_id(purpose),
                count_tokens_approximately(messages),
                0,
                ref,
            )
        raise
    await _record(costs, llm, purpose, response, ref)
    return response


async def _record(
    costs: CostRecorder | None,
    llm: LLMProvider,
    purpose: str,
    response: AIMessage,
    ref: CostRef | None,
) -> None:
    usage = response.usage_metadata
    if costs is not None and usage:
        await costs.record_tokens(
            Feature.GUARDRAIL,
            llm.model_id(purpose),
            usage["input_tokens"],
            usage["output_tokens"],
            ref,
        )


def _json(response: AIMessage) -> dict[str, Any]:
    match = _JSON_OBJECT.search(response.text)
    if match is None:
        raise ValueError(f"classifier answer is not JSON: {response.text[:80]!r}")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("classifier answer is not a JSON object")
    return data


class Guardrail:
    def __init__(
        self,
        rules: InputRules,
        classifier: InputClassifier,
        verifier: OutputVerifier,
        static_prompt: str,
        scope: ScopeClassifier | None = None,
    ) -> None:
        self._rules = rules
        self._classifier = classifier
        self._verifier = verifier
        # Plan D5: check_output has no system-prompt argument in B6, so the fixed part of the
        # prompt (base + every role file) is the leak reference.
        self._static_prompt = static_prompt
        self._scope = scope  # None: no scope check (tests of C1 alone)

    async def check_input(
        self, text: str, ref: CostRef | None = None, role: Role | None = None
    ) -> GuardrailResult:
        """B6 `check_input(text)`; `ref` (costs) and `role` (for the scope check) are optional."""
        result = self._rules.check(text)
        if result.blocked:
            return result  # first block wins: C1 is not called (B7 6-3)
        if self._scope is None:
            return await self._classifier.classify(text, ref)
        scope = asyncio.create_task(self._scope.classify(text, ref, role))
        try:
            safety = await self._classifier.classify(text, ref)
            if safety.blocked:
                return safety  # a block wins; the finally clause cancels the scope check
            verdict = await scope
        finally:
            scope.cancel()  # no-op once done
        return replace(
            safety,
            off_topic=verdict.off_topic,
            scope_skipped=verdict.skipped,
            scope_reason=verdict.reason,
            shop_part=verdict.shop_part,
        )

    def check_output(self, text: str, tool_data: list[str]) -> GuardrailResult:
        return self._verifier.verify(text, tool_data, self._static_prompt)

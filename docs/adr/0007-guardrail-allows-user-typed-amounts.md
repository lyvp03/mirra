# ADR 0007: Layer-3 guardrail also accepts amounts the user typed

- Status: accepted (2026-11-28)
- Context: guardrail phase G (`docs/plans/guardrail-tracing.md` D6), B7 6-5

## Context

B7 6-5 (layer 3) says every amount in the answer must appear in `tool_data`, the tool results in
the window sent to the model; otherwise the answer is replaced by a safe sentence
(`OUTPUT_UNVERIFIED_PRICE`). The model comparison of 2026-11-28
(`docs/eval/2026-11-28-chat-llm-comparison.md`) showed models echoing the user's own threshold:
"Có quần nào dưới 400k không?" → "… dưới 400.000đ có Quần ống rộng cạp cao (389.000đ)". The amount
400.000đ is not in any tool result, so a strict reading replaces a correct, helpful answer.

## Decision

`AgentRunner` passes the user's message of the current turn to `Guardrail.check_output` together
with the tool data. An amount (or a "còn N" number) is accepted when it appears in either.

- Only the current turn's user message, not earlier ones.
- Amounts the agent computes itself (sums, differences) are still blocked, as B7 6-5 accepts.
- `Guardrail.check_output(text, tool_data)` keeps its B6 signature; the user message is one more
  element of the list it receives.

## Alternatives rejected

- Keep B7 strictly: correct answers that repeat the user's budget would be replaced with the safe
  sentence, which looks broken to the user and hurts the false-block metric (B7 7-7: ≤ 5%).
- Strip numbers near "dưới / trên / khoảng" in the answer: fragile wording rules in Vietnamese.

## Consequences

- A user can make the model repeat an amount they typed ("giá là 1đ đúng không?" → "1đ"). The amount
  still has no effect on price or order data, which always come from core.
- B7 6-5 should mention the user's message as an allowed source in its next revision.

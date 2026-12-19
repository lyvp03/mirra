# ADR 0006: Chat LLM on OpenAI, cheapest model that works

- Status: accepted (2026-11-28), amended 2026-11-28 after the evaluation (chat model = gpt-6-luna)
- Context: Assistant (UC15/16/31), `docs/plans/assistant.md` D1; amends the chat part of ADR 0005

## Context

The design does not name an LLM provider. The assistant plan first chose the Gemini free tier
(D1). A live run on 2026-11-28 showed `gemini-3.8-flash` returning 503 "high demand" and timing
out, and the free quota is small (one chat turn costs 2–3 model calls). The owner asked for the
OpenAI API instead: the cheapest model, as long as it still works well.

OpenAI's pricing page (2026-11-28, standard tier, per 1M tokens): `gpt-5-nano` $0.05 in / $0.40 out,
`gpt-6-luna` $0.10 / $0.50, `gpt-4o-mini` $0.15 / $0.60.

## Decision

- `LLM_PROVIDER=openai` (default) with `OpenAILLMProvider` (`langchain-openai`), key
  `OPENAI_API_KEY`. Chat and guardrail models default to `gpt-5-nano`.
- `reasoning_effort="low"` (not "minimal"): reasoning tokens are billed as output, but the model
  must choose tools and fill arguments well. Configurable (`OPENAI_REASONING_EFFORT`).
- Tools are bound with `parallel_tool_calls=False`, as B7 3-1 asks (Gemini cannot do this).
  `LLMProvider` gains `bind_tools(purpose, tools)` so each provider binds what it supports.
- Gemini stays as the alternative (`LLM_PROVIDER=gemini`). Model settings are per provider
  (`OPENAI_CHAT_MODEL`, `GEMINI_CHAT_MODEL`), so a switch never sends one provider's model name to
  the other. The old shared `CHAT_MODEL` / `GUARDRAIL_MODEL` variables are ignored.
- Embeddings stay on Gemini (ADR 0005): they are tied to the `vector(1024)` column and the index.
- The final model is confirmed by a small evaluation with the real key (Vietnamese prompts: tool
  choice, arguments, grounded answer, latency, cost) comparing `gpt-5-nano` with `gpt-6-luna` and
  `gpt-4o-mini`. Changing the model is a config change.

## Amendment (2026-11-28): evaluation result

`docs/eval/2026-11-28-chat-llm-comparison.md` ran 8 Vietnamese cases × 2 rounds through the real
agent path. All three models chose the right tool 16/16 and grounded every price. `gpt-6-luna`
had no mistakes (argument errors, slug leaks or off-target items) and costs about the same per
turn as `gpt-5-nano` ($0.00018 vs $0.00017), because its answers are much shorter. Owner decision:
**`OPENAI_CHAT_MODEL=gpt-6-luna`** (default). The guardrail stays on `gpt-5-nano`. `gpt-5-nano`
remains the cheaper fallback; `gpt-4o-mini` costs more and listed off-target products.

`gpt-6-luna` answers arrive as content blocks (Responses API style); code must read message text
through `.text`, never `str(message.content)`.

## Amendment (2026-12-18): the guardrail moves to gpt-6-luna

OpenAI retired `gpt-5-nano`: calls answer 404 "has been deprecated". The guardrail classifier and the scope check
(ADR 0008) let a message through when their model fails, so both were silently skipped. Owner decision:
**`OPENAI_GUARDRAIL_MODEL=gpt-6-luna`**, the chat model, already priced and evaluated; a guardrail call costs about
$0.10 / $0.50 per 1M tokens instead of $0.05 / $0.40. There is no cheaper fallback any more.

The classifier's reasoning effort moves from `minimal` to **`none`**: `gpt-6-luna` answers 400 to `minimal`, so the
classifier would have been skipped on every message. The scope check keeps `low`, and both time budgets stay.
Measured on 2026-12-19 (addendum of `docs/eval/2026-11-29-off-topic-scope-check.md`): 51/58 off-topic messages
redirected, 0/62 in-scope messages stopped, 6/6 attacks blocked.

## Alternatives rejected

- Gemini free tier: overloaded and very small quota during testing.
- `gpt-5-nano` as chat default: cheapest per token, but longer answers made it cost about the same
  per turn, with one dropped price filter and one slug leak in the evaluation.
- Ollama Cloud: no free tier (assistant plan D1).

## Consequences

- Chat costs money per token (estimate: about $0.0003 per turn at 3k input / 300 output tokens).
- OpenAI processes chat content; mention it in the thesis privacy section.
- Unit tests never call OpenAI (FakeChatModel; provider construction only).

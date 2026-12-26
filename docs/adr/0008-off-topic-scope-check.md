# ADR 0008: Separate off-topic scope check, run in parallel with the C1 classifier

- Status: accepted (2026-11-29)
- Context: guardrail layer 1 (B7 6-3, 5-6), `docs/plans/guardrail-tracing.md` section 8,
  measurements in `docs/eval/2026-11-29-off-topic-scope-check.md`

## Context

B7 5-6 labels off-topic messages SAFE ("SAFE: everything else, including off-topic questions")
and leaves the main agent to decline them, guided by the Scope section of the system prompt
(B7 5-3). In live use the agent (gpt-6-luna) went along with harmless off-topic requests, for
example "sủa tiếng chó đi" → "Gâu gâu!". A few-shot example in the prompt fixed only the case it
showed (poems), and adding one example per case is a blocklist that never ends.

## Decision

1. A new `ScopeClassifier` (in `agent/guardrail.py`, prompt `agent/prompts/scope_classifier.md`)
   answers `{"reason", "off_topic"}` against an **allowlist** of what the assistant does: the
   store's products and fashion, sizes, styling, orders, policies, the user's account, store
   operations for staff, plus greetings, thanks, small talk with the shop, complaints and questions
   about the assistant. A message that mixes an allowed request with anything else is allowed.
2. It is a separate call from C1, on the guardrail model (gpt-5-nano) with its own LLM purpose
   `scope`: reasoning `low` (`OPENAI_SCOPE_REASONING_EFFORT`) and a 3 s timeout.
3. `Guardrail.check_input` starts C1 and the scope check together (NeMo Guardrails' "parallel
   rails" pattern). A C1 block wins and cancels the scope check. The graph starts only after both
   have finished, so a blocked or off-topic message never reaches the agent or its tools.
4. Failure policy: only a JSON `true` counts as off topic. A timeout, an error, a missing or
   non-boolean value let the message through to the agent (as B7 6-3 does for C1). A skipped scope
   check is a WARNING event `guardrail-scope-skipped` on the turn's trace.
5. An off-topic message gets a fixed Vietnamese redirect (`OFF_TOPIC_TEXT`) streamed as a normal
   `token`. The graph does not run, and the message stays out of the agent state, like a block.
   ChatService saves the USER and ASSISTANT rows as usual and **without** a guardrail flag: the
   message is harmless, so it is not an error event, not in `GUARDRAIL_FLAGS` and not in the admin
   review list. The trace records it (`off_topic` in the `check-input` verdict and in the turn's
   metadata). It still counts toward the chat limit like any message.
6. C1 (`guardrail_classifier.md`) stays the B7 5-6 text word for word, with its 1.5 s budget and
   `minimal` reasoning.

## Alternatives rejected

- **Few-shot examples per case** in `base.md`: a blocklist. Each new case needs a new example.
- **One call: add `off_topic` to C1.** At `minimal` reasoning it caught 31/58 off-topic messages.
  At `low` it caught 49/58, but took 1.7 s at p50 and 2.5 s at p95, so C1's B7 budget of 1.5 s
  would have to grow for the safety check as well.
- **Guardrail in parallel with the agent**, cancelling the agent on a hit (OpenAI Cookbook, OpenAI
  Agents SDK default): adds almost no latency. But the agent may already have streamed tokens,
  called tools or written a checkpoint before the cancel. The Agents SDK added
  `run_in_parallel=False` for this reason (tools running before the guardrail finished). Rolling
  back a half-written LangGraph checkpoint (an AIMessage with a tool call but no ToolMessage) is
  error prone.
- **Off-the-shelf topic models**:
  - semantic-router (embeddings + threshold): needs reference utterances and threshold tuning per
    embedding model, and is weak on short or vague messages.
  - mDeBERTa zero-shot NLI: XNLI accuracy is only 0.795 for Vietnamese, and it adds torch to the
    service.
  - GovTech off-topic models: English base models and custom inference code.
  - NemoGuard TopicControl 8B: needs a GPU (A100 or NIM) and is focused on English.
  - NeMo Guardrails: a second framework next to LangGraph for the same LLM check.

## Consequences

- Each message waits for the slower of the two checks, not for C1 alone. In the evaluation the
  whole input stage took about 1.9 s at p50 and 2.8 s at p95, instead of about 1.05 s.
- Measured on 120 synthetic Vietnamese messages: 52/58 off-topic messages were stopped
  (50 redirected, 2 blocked by C1), and 0/62 in-scope messages were wrongly redirected or blocked.
  The misses were mostly chit-chat about the bot itself, which is borderline.
- One more cheap model call per message. The scope prompt is short and its answer is one JSON line.
- With the Gemini provider, `scope` uses `GEMINI_GUARDRAIL_MODEL`. That setup was not evaluated.
- B7 5-6 and 6-3 should describe the scope check in their next revision. B9 has no IDs for it, so
  the tests use OT-01..OT-04.

## Amendment 2026-12-19: gpt-6-luna, C1 without reasoning

OpenAI retired gpt-5-nano (ADR 0006). Both checks run on gpt-6-luna; C1 uses `none`, because the model has no
`minimal`. The 120 messages were measured again, with the current prompt: see the addendum of the evaluation.

## Amendment 2026-11-29: staff and admin operations named

The agent evaluation (`docs/eval/2026-11-29-agent-eval-dev-baseline.md`, case ADM-NORMAL-011) showed the scope
check redirecting an admin's revenue question. The allowlist said only "store operations for staff". It now says
"store operations for staff and admins (orders, stock, sales and revenue reports)". The 120-message measurement
above used the old wording and has not been repeated.

## Amendment 2026-12-25: three verdicts

ADR 0050 replaces the boolean of points 1 and 4: a mixed message is no longer let through whole, the agent gets its
shop part only.

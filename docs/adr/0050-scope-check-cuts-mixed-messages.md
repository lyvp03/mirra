# ADR 0050: the scope check has three verdicts and cuts mixed messages

- Status: **accepted** (owner, 2026-12-25: "ok sửa gate thành ba mức đi").
- Context: ADR 0008 (its decision points 1 and 4 change), ADR 0049, B7 6-3.

## Context

The scope check answered `off_topic` true or false for a whole message and let mixed messages through, so declining
the other half was left to a rule in `base.md` (ADR 0049). By hand, 1 of 7 answers still did what the rule forbids.

## Decision

1. `scope_classifier.md` answers `verdict`: `in_scope`, `mixed` or `off_topic`, and for `mixed` a `shop_part`: the
   words of the message that belong to the shop request.
2. `mixed`: the agent gets `shop_part` instead of the message, so it never sees the rest. Code ends the answer with a
   fixed sentence (`MIXED_TEXT`, or `MIXED_TEXT_EN` after an English answer), after the output check, whose
   replacement would remove it. The part left out and the sentence stay out of the agent's state; `chat_messages`
   keeps the customer's message as written, without a flag, as for off-topic messages.
3. `shop_part` is used only if it is cut from the message: no word that is not there, and something left out.
   Otherwise the whole message goes to the agent, as on a timeout or an error. ADR 0049's rule covers that case.
4. Background to a shop request (a trip, the weather there, a job, a mood) is `in_scope`, and so is a doubt.
5. The trace: `check-input` shows `shop_part`, the turn's metadata `mixed: true`.

## Measured

gpt-6-luna, reasoning `low`, 200 calls, 6 in parallel, one run from a home connection.

| Messages | Result |
| --- | --- |
| 20 mixed, twice (`docs/eval/data/2026-12-25-mixed-messages-vi.json`) | 40/40 mixed, shop part complete, nothing else in it |
| 20 in scope with background, twice (same file) | 40/40 in scope |
| 62 in scope of 2026-11-29 | 61 in scope; #63 is mixed, rightly: advice "in a robot's voice" |
| 58 off topic of 2026-11-29 | 51 off topic, 1 mixed, 6 in scope (small talk about the bot, borderline) |

Latency p50 1.27 s, p95 1.66 s, max 2.63 s, against 1.31 s and 1.89 s in the addendum of 2026-12-19.
The new messages were written along with the prompt, so they show that it works, not how often it fails.

## Consequences

- The check is still a model: a mixed message taken for in scope, or a check over 3 s, reaches the agent whole.
- A bad cut can lose a detail the customer gave; the trace shows the part that was kept.

# ADR 0013: the admin conversation list has no tool count

- Status: accepted (owner, 2026-11-29)
- Affects: B2 `UC28` (`conversations(cost, toolCount, guardrailFlags)`)

## Context
B2 shows a tool count in the conversation list. No table stores it: B4 `chat_messages` has no such column, and B7
2.2 says the number of tool calls is deliberately not stored. The LangGraph checkpoint holds the tool messages,
but the cleanup job deletes old checkpoints.

## Decision
`GET /ai/v1/admin/conversations` returns cost, message count and guardrail flags, without a tool count. The tools
a turn called are shown on the detail page, from the Langfuse spans.

## Consequences
No schema change. When Langfuse cannot be reached, tool calls other than write actions are not visible.

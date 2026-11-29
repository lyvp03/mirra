# Plan: confirmation of write actions, UC16 (roadmap M2, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B7 `2-6`, `3-2..3-5`, `4-6`; B6 `4-1`, `5-3`;
B5 `5-2`, `6-1`, `7-1`; B4 `pending-actions` (table exists since migration 0003).

## 1. Files
Create `agent/tools/writes.py` (`AddToCartTool`, `UpdateOrderStatusTool`), `services/turn.py` (one saved
assistant turn, shared by both services), `services/action.py` (`ActionService`), `api/actions.py`.
Modify `agent/graph.py` (`confirm`, `run_write`), `agent/runner.py` (`resume`, pending actions),
`agent/tools/base.py` (`preflight`, `summary`), `repositories/conversation.py` (`PendingActionRepository`),
`services/chat.py` (supersede), `api/sse.py`, `main.py`, the dev test page.

## 2. Behaviour (from the design)
- 4 nodes. A write tool call with valid arguments goes to `confirm`; the `tools` node refuses to run write tools.
- `confirm` only computes: `action_id = uuid5(conversation_id, tool_call_id)` and a fixed-template summary.
- The runner stores `PendingAction` (insert once) and emits `action.pending`, the last event of that stream.
- Confirm / reject: owner only, `ACTION_EXPIRED`, `ACTION_ALREADY_DECIDED`; the tool runs with the token of the
  confirm request; write tools never retry.
- A new message expires the open action, sends `action.result` EXPIRED first, resumes the graph with
  `superseded` (no model call), then runs the new turn.

## 3. Points the design leaves open
1. **BR13 before the card.** B7 4-6 wants a missing `phone_checked` to be reported before a card exists, but only
   core knows whether an order is a guest COD order. `AgentTool.preflight` reads the order while routing; if it
   fails, the call goes to `tools` and the model gets the error. Routing is not re-run on resume.
2. **Summary** may read core (product name). A failed read falls back to the slug; it never blocks the resume.
3. **Dangling tool calls** (crash or disconnect between a tool call and its result): the history sent to the model
   gets a placeholder `ToolMessage`, so the conversation keeps working. State is not rewritten.
4. **`action.result` of a confirmed write that failed** keeps status `CONFIRMED`; the summary says it was not done.
5. **Output check on a turn that ends in a card:** text before the call is checked and replaced on screen; the graph
   state is not rewritten while it waits at the interrupt.
6. `AgentRunner.resume` takes an optional `trace_id` (B6 has three parameters).
7. A resumed turn has no new user text: ADR 0007 uses the last user message in state.

## 4. Tests
B9 G2, G3, H1–H4. CF-01 write call never runs without a decision (tools node guard); CF-02 invalid arguments
create no card; CF-03 extra tool calls get a `ToolMessage` on every branch; CF-04 resume creates no second row;
CF-05 expired → `ACTION_EXPIRED`; CF-06 double confirm → `ACTION_ALREADY_DECIDED`; CF-07 someone else's action →
`NOT_FOUND`; CF-08 confirm uses the new token; CF-09 dangling calls are closed; CF-10 tool unit tests
(`add_to_cart` adds to the existing quantity, core errors reach the model; status actions map to core routes).

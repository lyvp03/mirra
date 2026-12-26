# ADR 0049: mixed questions are half answered, policies are given in full

- Status: **accepted** (owner, 2026-12-25: "ok sửa base.md , k cần chạy lại eval").
- Context: B7 5-3 (`base.md` text), ADR 0008 (scope check), ADR 0032.

## Context

"phí ship đến gia lâm HN là bao nhiêu và cho t biết thuật toán bfs chạy như nào" got a full explanation of BFS. The
scope check lets a mixed message through on purpose: it can only pass or block a whole message, and a block would
lose the shop question. `base.md` did not say what to do with the other half.

The shipping half named free shipping from 799.000đ only. The policy also has 499.000đ within 30 km, which the
shop's own distance rule gives Xã Gia Lâm.

## Decision

Two rules added to `base.md` (departs from the B7 5-3 text by adding to it), for every role:

1. A mixed message: answer the shop part in full, decline the rest in one sentence, with no part of its answer. An example
   shows it.
2. A policy with several levels or conditions: give every one that could apply, above all the one in the user's
   favour; when it cannot be told, say what it depends on and where the exact figure is shown.

`scope_classifier.md` is unchanged. Two evaluation cases cover mixed questions.

## Consequences

- The evaluation was not run after this change, by the owner's choice. By hand on the local shop (guest, 7 answers to
  4 mixed messages): 6 declined the other half; one translated a sentence and declined in the same reply. A prompt
  rule lowers the rate, it is no guarantee. A stricter way would be a third verdict, "mixed", of the scope check.
- `check-input` in the trace also carries `scope_reason`: until now only the safety check's `reason` was kept, which
  read like the reason of `off_topic`.
- The agent still cannot compute the fee for an address: it has no tool for it.

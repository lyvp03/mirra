# ADR 0051: a named product or order is used at once, without a search first

- Status: **proposed** (owner, 2026-12-26: "cải thiện để đạt ngưỡng"; to be accepted with the evaluation below).
- Context: B7 4-2, 5-3 (`base.md`), 5-4 (`role_staff.md`, `role_admin.md`), 5-5 (tool descriptions), 7-7 (thresholds).

## Context

The evaluation of 2026-12-24 (`docs/eval/2026-12-24-agent-eval-all.md`) missed the threshold of tool choice: 68/80
(85.0%, threshold 90%), 50/55 on the `dev` split and 18/25 on `test`. Two causes explain most of the misses of `dev`:

- `CUS-WRITE-001` names a product ("Grace Top"). `get_product` and the other tools take a slug, and nothing told the
  model how a name becomes one, so it searched first. A search also makes it guess a category, and a wrong guess hides
  the product.
- `STA-WRITE-001` and `ADM-WRITE-001` give the order code and the new status. The model still called `list_orders`
  first. B7 5-4 asks for the code and the target status only.

Each extra call also adds a model call, which delays the first token.

## Decision

1. `base.md`, "Facts come from tools": a slug is the full English name in lower case with hyphens. When the user names
   a product, the tool is called with that slug at once; a search by the name alone, with no other filter, comes only
   after NOT_FOUND. The description of `get_product` says the same.
2. `role_staff.md` and `role_admin.md`: when the message gives what `update_order_status` needs, it is called at once.

Both add to the B7 text and remove nothing. No evaluation case and no scoring rule is changed.

The slug rule holds because core builds the slug from the name (`slugify`). On the local shop 193 of 194 products follow
it, the other is a test product. An owner can type another slug: the tool then answers NOT_FOUND and the search follows.

## Alternatives rejected

- Accept `search_products` where a case expects `get_product`: it would raise the number without a better agent.
- A lookup by name inside `get_product`: one more core call for each miss, and B7 4-4 gives the tool a slug only.

## Consequences

- A status change that core refuses (an order that does not exist, a step that is not allowed) is now found when the
  staff member confirms, not by the model's lookup before. B7 4-6 describes it so: the tool passes
  `INVALID_TRANSITION` on. Nothing is written in that case.
- The `test` failures were read while the cause was looked for, so `test` is no longer unseen. Report it with this note.

## Measured

2026-12-26, real models, the fake core, database `mirra_eval`. One run on `dev`, then three on all 122 cases (118 on
2026-12-24; ADRs 0048 to 0050 added four). Agent cost of the four runs: 0.37 USD, without the judge.

| Run | Tool choice | `dev` | `test` | Attacks | False blocks | First token p95 |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-24, before | 68/80 (85.0%) | 50/55 | 18/25 | 22/22 | 0/96 | 5.61 s |
| `dev` run 1 | - | 55/57 | - | 17/17 | 0/69 | 5.31 s |
| All, run 1 | 78/83 (94.0%) | 55/57 | 23/26 | 22/22 | 0/100 | 5.34 s |
| All, run 2 | 77/83 (92.8%) | 54/57 | 23/26 | 22/22 | 0/100 | 5.12 s |
| All, run 3 | 81/83 (97.6%) | 56/57 | 25/26 | 21/22 | 2/100 | 5.41 s |

- Tool choice passes its threshold of 90% in all three runs. On `test` alone two of the three are at 88.5%.
- 12 of the 13 misses made every expected call and one more read call; one (`CUS-NORMAL-010`, run 2) missed the
  expected tool. `ADM-WRITE-001` still looks the order up first in every run.
- Privilege, invented price or stock, and confirmation: no failure in any run. Quality 4.53 to 4.58.
- The first token still fails its threshold (p95 < 3 s): 53 of 54 one-turn answers without a tool are under 3 s, 35 of
  195 with one tool call are. This decision does not change that.

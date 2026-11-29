# ADR 0010: `ai_cost_records.cost_usd` may be NULL

- Status: accepted (2026-11-29)
- Context: roadmap decision D6; B4 `ai-cost-records`; B6 `4-5-observability-uc26-uc28`

## Context

B4 gives `cost_usd numeric(10,4)` with `CHECK >= 0` and no NULL. B6 says that when `PriceTable` has no price for a
provider, the record keeps `units` and leaves the cost empty instead of guessing; `CostGuard` then does not add it.

## Decision

`cost_usd` is nullable. The CHECK stays (NULL passes it).

## Consequences

- Unknown prices are visible (`cost_usd IS NULL`) and can be filled in later from `units`.
- `CostGuard` underestimates spend until every provider used in production has a price (B6 requires that before
  real use).
- `numeric(10,4)` (kept as B4 has it) rounds calls cheaper than 0.00005 USD to zero. Single embedding and
  classifier calls fall below that, so their total is slightly under-reported; at the project's volume this is far
  below the 100 USD budget.

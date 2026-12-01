# ADR 0017: FAQs as the database designs them, a public list, and the internal answers

- Status: accepted (owner, 2026-12-01)
- Affects: B1 `UC21.1`; B5 `3-3`, `4-2`; B8 S25

## Context

- `UC21.1` asks for a title and body in Vietnamese and English and a group (returns, shipping, payment, size,
  other). The `faqs` table of B4 has neither, and the seed data is Vietnamese only, with topics of its own.
- Screen S25 shows the FAQs and policies, but B5 has no public endpoint for them.
- B5 `4-2` names the internal routes without their answers. The list of `/internal/v1/variants` there lacks the id
  of the variant, which `ai_service` needs to match answers to requests, and states no limit. There is no openapi
  file in the repository.

## Decision

1. `faqs` follows B4: Vietnamese content, a kind (FAQ or POLICY) and no group.
2. `GET /api/v1/faqs?kind=` is public and answers `{items: [{id, kind, question, answer, updated_at}]}` with the
   active entries only.
3. The internal routes answer in the shapes `ai_service`'s fake core returns today (plan C3 section 2). In
   particular `/internal/v1/variants` includes `variant_id`, takes at most 30 ids, answers them in request order and
   leaves out unknown ones.

## Alternatives rejected

- Adding English columns and a group (`UC21.1`): the content would have to be translated, B4 and `ai_service`
  changed, and nothing else in the design uses them.
- A static FAQ page: edits by staff would have no effect on the shop.

## Consequences

The openapi file written in C11 lists the public route and these shapes. A new field in an internal answer changes
`ai_service` in the same piece of work (`core_api/CLAUDE.md`).

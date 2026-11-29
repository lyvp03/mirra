# ADR 0004: core lists index-document IDs, and the index-documents body is defined

- Status: accepted (2026-11-28)
- Context: Knowledge component, semantic search index (`docs/plans/knowledge.md` sections 5, 6, D2)

## Context

The ai-worker keeps `ai.search_documents` in sync with core through events on `mirra:events:catalog`
(B5 `6-2-redis-streams`). B5 covers lost events (Redis down right after a commit) with a `reindex`
command that rebuilds every SearchDocument, and B6 (`4-4-knowledge-semantic-search-uc18`) gives
`SearchIndexService.reindex_all() int`.

The design does not cover two things:

1. Core has no endpoint that lists which products and FAQs exist. `reindex_all` cannot find a document
   whose `CREATED` event was lost.
2. B5 `4-2` names `GET /internal/v1/index-documents/{source_type}/{id}` ("404 = deleted") but does not
   define its response body or the case of `source_type`.

## Decision

Add one internal endpoint to core's contract (caller: ai-worker, auth `X-Service-Key` as in B5 2-5):

```
GET /internal/v1/index-documents/{source_type}        source_type = PRODUCT | FAQ
200 {"ids": ["<uuid>", ...]}                          every product / FAQ that exists, visible or not
```

Define the body of the existing endpoint. `source_type` is upper case in the path, the same as the
B4 CHECK (`PRODUCT`, `FAQ`). The lower-case `product` in B7 4-5 is prose.

```
GET /internal/v1/index-documents/PRODUCT/{id}
200 {"source_type": "PRODUCT", "id": "<uuid>", "visible": true, "name": "...", "name_vi": "..." | null,
     "category": "...", "material": "..." | null, "description": "...", "colors": ["...", ...]}

GET /internal/v1/index-documents/FAQ/{id}
200 {"source_type": "FAQ", "id": "<uuid>", "visible": true, "kind": "FAQ" | "POLICY",
     "question": "...", "answer": "..."}

404 = the product or FAQ was deleted
```

Core returns plain fields. ai builds `search_documents.content` from them, because ai owns the text it
embeds.

## Alternatives rejected

- List products with the public `GET /products` (PUBLISHED only), and for FAQs only re-sync the rows
  already indexed. Rejected because a lost FAQ `CREATED` event could never be recovered, and paging
  through a public, cached endpoint mixes guest traffic with internal maintenance.
- Have core build the `content` string. Rejected because changing the embedding text (for example
  after the embedding benchmark) would then need a core release.

## Consequences

- `FakeCoreApiClient.internal()` serves both endpoints from the fixtures until core-api exists.
- core-api implements both endpoints when it is built. B5 4-2 should list the new endpoint in its next
  revision.
- `reindex_all` removes indexed documents whose ID is no longer listed.

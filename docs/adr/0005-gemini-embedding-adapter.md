# ADR 0005: Gemini embedding adapter at 1024 dimensions

- Status: accepted (2026-11-28), amended 2026-11-28 (embedding task, see "Amendment")
- Context: Knowledge component, semantic search index (`docs/plans/knowledge.md` D1, D4)

## Context

B6 (`4-4-knowledge-semantic-search-uc18`) defines the `EmbeddingProvider` abstraction. The design
leaves the concrete model and the vector size `d` to an embedding benchmark, and that benchmark has
no candidates listed yet. The knowledge plan fixed `d = 1024` (D1) and originally shipped only a fake
provider (D4).

During implementation the owner chose to add a real provider now: Google `gemini-embedding-001`,
with the key in `GEMINI_API_KEY`. The owner kept the index at 1024 dimensions.

## Decision

- Add `GeminiEmbeddingProvider` (`ai_service/adapters/gemini_embedding.py`). It implements
  `EmbeddingProvider` and calls the REST endpoint `models/gemini-embedding-001:batchEmbedContents`
  over `httpx`. It does not use the Google SDK, so there is one dependency less and tests can use
  `httpx.MockTransport`.
- Request `outputDimensionality = Settings.embedding_dimensions` (1024). The model is trained with
  Matryoshka representation learning, so a truncated output is a valid embedding.
- L2-normalise every vector in the adapter. Only the full 3072-dimension output comes normalised.
- Send the key in the `x-goog-api-key` header, never in the query string.
- Batches hold at most 100 texts per call. No retries inside the adapter. Failures raise
  `EmbeddingError`, the stream message stays pending and is retried (B5 6-2).
- Settings: `GEMINI_API_KEY`, `EMBEDDING_MODEL` (default `gemini-embedding-001`) and
  `EMBEDDING_DIMENSIONS` (default 1024, equal to the `vector(1024)` column).
- Unit tests never call the real API. They use a mocked transport, or `FakeEmbeddingProvider`.

## Amendment (2026-11-28): `embed` takes a task

Decided by the owner. This amends B6 and the ADR 0002 addendum, which said every part of `embed`
except `async` matched B6.

```python
class EmbeddingTask(StrEnum):
    DOCUMENT = "document"   # text stored in ai.search_documents
    QUERY = "query"         # search text

class EmbeddingProvider(ABC):
    dimensions: int
    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]: ...
```

- `task` is keyword-only and required, with no default. A query embedded as a document still
  returns a valid vector, so the mistake would only show up as worse ranking. Making the caller
  choose rules that out.
- `SearchIndexService.sync` and `reindex_all` embed with `DOCUMENT`. `search` embeds with `QUERY`.
- Gemini sends `taskType`: `DOCUMENT -> RETRIEVAL_DOCUMENT` and `QUERY -> RETRIEVAL_QUERY`, on
  every request of every batch. An unknown task raises `ValueError` before any HTTP call.
- `FakeEmbeddingProvider` records the task in `calls` but ignores it for the vector. Its lexical
  vectors must stay comparable across documents and queries.
- Class, method and endpoint names are unchanged.
- Tests: KN-27 (adapter `taskType`, all batches, unknown task) and KN-28 (service uses `DOCUMENT` for
  sync and `QUERY` for search).

## Alternatives rejected

- 768 dimensions (Google's recommended smaller size). The owner kept the plan's 1024, which also fits
  other multilingual candidates natively. Changing later means one migration (column + HNSW index)
  plus `reindex_all`.
- The `google-genai` SDK. It is heavier, and the REST call is three fields.
- An optional `task` that defaults to `DOCUMENT`. A forgotten argument on the query path would fail
  silently.
- Two provider instances, one per task. That hides the choice in the wiring, and a single
  `EmbeddingProvider` dependency could no longer serve both `sync` and `search`.

## Consequences

- Documents and queries now use different task types. A full `reindex_all` is needed if any
  documents were indexed before this change; none exist yet.
- B6 should show the `task` parameter in its next revision.
- The worker CLI that wires `GeminiEmbeddingProvider` into `SearchIndexService` and
  `IndexSyncConsumer` is still to be built. It must build the consumer's Redis client with
  `core.redis.create_consumer_redis(settings, block_ms=...)`, whose socket timeout is block time
  + 5 s. `StreamConsumer` refuses a client whose socket timeout is not longer than `block_ms`.
  redis-py's own default is 5 s, which equals the default 5000 ms block, so idle reads would fail.
- `ai_service/CLAUDE.md` says 768 and `vector(768)`. This ADR records 1024, so that file needs updating.

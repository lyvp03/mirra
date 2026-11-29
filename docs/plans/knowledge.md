# Plan: Knowledge — semantic search index (rev 1, approved 2026-11-28)

Approved with every proposal in section 9: D1 = 1024, D2 = new list endpoint (ADR 0004),
D3 as written, D4 = fake only, D5 = cost recording out of scope, D6 = async (ADR 0002 addendum).
Changed during coding (2026-11-28), see section 11: D4 now includes a Gemini adapter (ADR 0005); no asyncpg codec.

Component "Knowledge" of ai_service (B3 `4-3-inside-ai-service`, B6 `4-4-knowledge-semantic-search-uc18`):
keep `ai.search_documents` in sync with core (products, FAQs) and answer vector searches.
Consumers that come later: tools `search_products`, `faq_policy` (UC15, B7 4-4/4-5) and `OutfitService` (UC31).
"knowledge" is a component name only; B3 has no `knowledge` package, so the code goes into the normal layers.


## 1. Scope

In:
- Table `ai.search_documents` (migration 0002) and its SQLAlchemy model.
- `EmbeddingProvider` interface + a deterministic fake for tests.
- `SearchDocumentRepository`, `SearchIndexService` (`sync`, `reindex_all`, `search`).
- Shared base classes from B6 2 that this needs: `UnitOfWork`/`SqlAlchemyUnitOfWork`, `StreamConsumer`.
- `IndexSyncConsumer` (ai-worker) on stream `mirra:events:catalog`, group `ai-index`.
- `FakeCoreApiClient.internal()` for the index-documents endpoints; FAQ fixture.

Out (with reason):
- `ProductDraftService` / `POST /product-drafts` (UC18): same B6 component, unrelated to search; own plan.
- Tools `search_products`, `faq_policy`: need the agent (`CoreBackedTool`, `ToolResult`), UC15 plan. This plan
  fixes the `search()` contract they will call.
- `CostRecorder` + `ai.ai_cost_records`: see D5.
- Real embedding provider and the worker CLI entry point (`python -m ai_service.workers`): see D4.
- Real HTTP `CoreApiClient`: core-api does not exist yet.

## 2. Files

Create:
```
ai_service/migrations/versions/0002_create_search_documents.py
ai_service/src/ai_service/core/uow.py              UnitOfWork (ABC), SqlAlchemyUnitOfWork          (B6 2)
ai_service/src/ai_service/core/streams.py          StreamConsumer (ABC, Template Method)            (B6 2)
ai_service/src/ai_service/domain/__init__.py
ai_service/src/ai_service/domain/search.py         SourceType, SearchHit, SearchFilters, build_content()
ai_service/src/ai_service/models/search_document.py SearchDocument (ORM), EMBEDDING_DIMENSIONS
ai_service/src/ai_service/adapters/embedding.py    EmbeddingProvider (ABC)
ai_service/src/ai_service/repositories/__init__.py
ai_service/src/ai_service/repositories/search_document.py  SearchDocumentRepository
ai_service/src/ai_service/services/__init__.py
ai_service/src/ai_service/services/search_index.py SearchIndexService
ai_service/src/ai_service/workers/__init__.py
ai_service/src/ai_service/workers/index_sync.py    IndexSyncConsumer
ai_service/src/ai_service/eval/fake_embedding.py   FakeEmbeddingProvider
ai_service/data/seed/faqs.json                     provisional FAQ fixture (~6 rows, VI)
tests: unit/test_search_content.py, unit/test_fake_embedding.py, unit/test_index_sync_consumer.py,
       integration/test_search_documents.py, integration/test_search_index_service.py,
       integration/test_stream_consumer.py
```
Modify:
- ~~`core/db.py`: register the pgvector codec~~ dropped, see section 11.
- `core/config.py`: `embedding_dimensions: int = 1024`.
- `eval/fake_core_api.py`: implement `internal()` (see 6); `data/seed/catalog.json`: add `name_vi`, `material`,
  `description`, `visible` per product (still provisional; replaced by the ADR 0003 seed later).
- `pyproject.toml`: dependency `pgvector` (latest, pinned by `uv lock`); import-linter changes (section 8).
- `docs/adr/0002-core-api-client-async.md`: one line, `EmbeddingProvider.embed` is async for the same reason (D6).

## 3. Table `ai.search_documents` (B4 `search-documents`, `8-1-index`)

| Column | Type | Constraint |
| --- | --- | --- |
| `source_type` | `varchar(10)` NOT NULL | PK part; `CHECK (source_type IN ('PRODUCT','FAQ'))` |
| `source_id` | `uuid` NOT NULL | PK part; logical ref to `core.products` / `core.faqs`, **no FK** (other schema) |
| `content` | `text` NOT NULL | text that is embedded and returned to the agent |
| `embedding` | `vector(1024)` NOT NULL | dimension = D1 |
| `visible` | `boolean` NOT NULL | product PUBLISHED / FAQ active |
| `updated_at` | `timestamptz` NOT NULL DEFAULT `now()` | time of last sync; set to `now()` on every upsert |

- Composite PK `pk_search_documents (source_type, source_id)`; no `id`, no `created_at` (B4 says so explicitly).
- Index `ix_search_documents_embedding USING hnsw (embedding vector_cosine_ops)` (defaults m=16, ef_construction=64).
- No price or stock (B4): the agent always gets fresh price/stock from core.
- Migration hardcodes `1024` (migrations are frozen; they never import app constants). An integration test checks
  the column dimension equals `models.search_document.EMBEDDING_DIMENSIONS`.
- Downgrade: `DROP TABLE ai.search_documents`.

## 4. Classes and signatures (B6 4-4, B6 2)

```python
# domain/search.py  (no sqlalchemy/fastapi imports)
class SourceType(StrEnum): PRODUCT = "PRODUCT"; FAQ = "FAQ"
@dataclass(frozen=True) class SearchHit: source_type: SourceType; source_id: UUID; content: str; score: float  # cosine similarity, 1 = same
@dataclass(frozen=True) class SearchFilters: source_type: SourceType = SourceType.PRODUCT     # D3
def build_content(source_type: SourceType, doc: dict[str, Any]) -> str                        # see 6

# adapters/embedding.py
class EmbeddingProvider(ABC):
    dimensions: int
    async def embed(self, texts: list[str]) -> list[list[float]]          # one vector per text, same order

# repositories/search_document.py   (does not commit; takes the session)
class SearchDocumentRepository:
    def __init__(self, session: AsyncSession)
    async def upsert(self, doc: SearchDocument) -> None                    # INSERT .. ON CONFLICT (pk) DO UPDATE
    async def remove(self, source_type: SourceType, id: UUID) -> None      # no-op if absent
    async def nearest(self, vector: list[float], k: int, source_type: SourceType) -> list[SearchHit]
    async def ids(self, source_type: SourceType) -> set[UUID]              # for reindex_all cleanup (addition)

# services/search_index.py
class SearchIndexService:
    def __init__(self, core: CoreApiClient, embedder: EmbeddingProvider,
                 uow_factory: Callable[[], UnitOfWork], dimensions: int)  # ValueError if embedder.dimensions != dimensions
    async def sync(self, source_type: SourceType, id: UUID) -> None
    async def reindex_all(self) -> int                                     # number of documents written
    async def search(self, query: str, filters: SearchFilters, k: int) -> list[SearchHit]

# core/uow.py  (B6 2)
class UnitOfWork(ABC):
    session: AsyncSession
    def after_commit(self, callback: Callable[[], Awaitable[None]]) -> None
    async def commit(self) -> None; async def rollback(self) -> None
    async def advisory_lock(self, key: int) -> None                        # pg_advisory_xact_lock
class SqlAlchemyUnitOfWork(UnitOfWork): async context manager; exit without commit = rollback;
    after_commit callbacks run only after a successful commit, in order.

# core/streams.py  (B6 2, Template Method)
class StreamConsumer(ABC):
    stream: str; group: str
    def __init__(self, redis: Redis, consumer: str, *, block_ms=5000, count=10,
                 claim_idle_ms=300_000, max_deliveries=5, dead_stream="mirra:dead")
    async def run(self) -> None              # loop until stop(); see 5
    def stop(self) -> None                   # addition: graceful shutdown, also used by tests
    @abstractmethod async def handle(self, type: str, data: dict[str, Any]) -> None
    async def on_dead_letter(self, message_id: str, error: Exception) -> None   # XADD mirra:dead + log

# workers/index_sync.py
class IndexSyncConsumer(StreamConsumer):
    stream = "mirra:events:catalog"; group = "ai-index"
    def __init__(self, redis, consumer: str, service: SearchIndexService, **kw)
    async def handle(self, type, data): product.changed -> sync(PRODUCT, UUID(data["product_id"]));
        faq.changed -> sync(FAQ, UUID(data["faq_id"])); other types -> log debug, return (acked)
```
- `core/db.py`: on connect, `dbapi_connection.run_async(pgvector.asyncpg.register_vector)` (asyncpg has no codec
  for `vector` otherwise).
- `SearchDocumentRepository` does not extend B6 `Repository~T~`: that base is keyed by a single `id: UUID`, this table
  has a composite key. `Repository~T~` is added with the first aggregate repository.

## 5. Flows

`sync(source_type, id)` — idempotent, order-independent (events carry only IDs, B5 6-2):
1. `async with uow_factory() as uow:` → `advisory_lock(hash of (source_type, id))`, so two workers cannot write the same document from stale reads.
2. `core.internal(f"/internal/v1/index-documents/{source_type}/{id}", {})`.
   `AppError("NOT_FOUND")` (core 404 = deleted) → `repo.remove(...)`.
3. Otherwise `content = build_content(...)`, `vector = (await embedder.embed([content]))[0]`, `repo.upsert(...)` with
   `visible` from core and `updated_at = now()`.
4. `uow.commit()`. Any other exception propagates → the message is not acked → retried (5).

`reindex_all()` (lost events after a Redis outage, B5 6-2): list IDs per source type from core (D2), `sync` each,
then `remove` documents whose ID core no longer lists. Returns the count synced.

`search(query, filters, k)`:
- `query.strip() == ""` → `[]` without calling the embedder (B7: no query means the tool skips the vector step).
- `1 <= k <= 50`, else `ValueError` (B7 uses k=30 for products, 3 for FAQ).
- Embed the query, then `repo.nearest(vector, k, filters.source_type)`. SQL:
  `SET LOCAL hnsw.iterative_scan = strict_order;` then
  `SELECT source_type, source_id, content, 1 - (embedding <=> :v) AS score FROM ai.search_documents
   WHERE source_type = :t AND visible ORDER BY embedding <=> :v LIMIT :k`.
  `iterative_scan` (pgvector ≥ 0.8; image has 0.8.7) stops the `WHERE` filter from returning fewer than k rows.

`StreamConsumer.run()` (values from B5 6-2; consumer name/BLOCK/COUNT are not in the design, mine):
1. `XGROUP CREATE <stream> <group> 0 MKSTREAM` (ignore BUSYGROUP). Start at 0: re-reading old events is harmless.
2. Loop: `XAUTOCLAIM min-idle=claim_idle_ms` (every 30 s); for reclaimed messages read delivery count with
   `XPENDING`; count > `max_deliveries` → `on_dead_letter` + `XACK`; else process.
3. `XREADGROUP GROUP g c COUNT count BLOCK block_ms STREAMS s >` → process each.
4. Process: parse `type` + JSON `data`. Unparseable → dead letter immediately (never retryable).
   `handle()` ok → `XACK`. Exception → log with traceback, no ack (redelivered by step 2).
- Dead letter fields: `stream, group, message_id, type, data, error`.

## 6. Contracts this plan fixes (not in the design; provisional until core-api exists)

`GET /internal/v1/index-documents/{source_type}/{id}` (B5 4-2 names it, not its body). `source_type` is `PRODUCT|FAQ`
in the path too (D3). Response:
```json
{"source_type":"PRODUCT","id":"…","visible":true,"name":"Lily Mini Dress","name_vi":"Đầm mini Lily",
 "category":"dam","material":"cotton","description":"…","colors":["Đen","Trắng"]}
{"source_type":"FAQ","id":"…","visible":true,"kind":"POLICY","question":"…","answer":"…"}
```
404 = deleted. ai builds `content` (it owns the embedding text), core returns plain fields:
- PRODUCT: lines `"{name} / {name_vi}"` (or `name` alone when `name_vi` is null), `"Danh mục: {category}"`,
  `"Chất liệu: {material}"` (omitted if null), `"Màu: {c1, c2}"`, then `description`.
- FAQ: `"[{kind}] {question}\n{answer}"`.
List endpoint for `reindex_all`: see D2.

`FakeCoreApiClient.internal(path, params)` serves both from `catalog.json` + `faqs.json`; unknown id → `AppError("NOT_FOUND")`,
any other path → `NotImplementedError` (same style as `request`).

`FakeEmbeddingProvider(dimensions=1024)` (eval, test-only): normalise (lowercase, NFD strip accents, `đ`→`d`), split
into word tokens, feature hashing (sha256 → index and sign), add one constant bias dimension (never a zero vector:
pgvector cosine of a zero vector is NaN), L2-normalise. Deterministic and lexical, so texts that share words score higher.

## 7. Tests (B9 has one search case, G1, which belongs to the UC15 plan; IDs below are this plan's)

| ID | Level | Case |
| --- | --- | --- |
| KN-01 | unit | `build_content` PRODUCT: all fields; `name_vi` null and `material` null omitted |
| KN-02 | unit | `build_content` FAQ format |
| KN-03 | unit | fake embedder: deterministic, unit length, right dimension, accent-insensitive ("đầm" = "dam"), non-zero for "!!!" |
| KN-04 | unit | `IndexSyncConsumer.handle`: product.changed / faq.changed call `sync` with the right args; unknown type ignored; bad UUID raises |
| KN-05 | unit | `SearchIndexService` init rejects dimension mismatch |
| KN-06 | integ | migration: table, PK, CHECK, HNSW index exist; column dimension = `EMBEDDING_DIMENSIONS`; upgrade→downgrade→upgrade |
| KN-07 | integ | CHECK rejects `source_type='OTHER'` |
| KN-08 | integ | repo `upsert` twice → one row, content/visible/updated_at updated |
| KN-09 | integ | repo `nearest`: cosine order, only `visible`, only the given source type, at most k |
| KN-10 | integ | `sync` new product → row with built content and `visible=true` |
| KN-11 | integ | `sync` when core says 404 → row removed; removing a missing row is a no-op |
| KN-12 | integ | `sync` same id twice → one row, same result (idempotent) |
| KN-13 | integ | `sync` with visible=false → row kept, excluded from `search` |
| KN-14 | integ | `search("")` → `[]`, embedder not called; `k=0`/`k=51` → `ValueError` |
| KN-15 | integ | `search` ranks a product sharing the query words first (fake embedder) |
| KN-16 | integ | `reindex_all` indexes all fixture products + FAQs, removes a stale row, returns the count |
| KN-17 | integ | `sync` error (embedder raises) → nothing written (rollback) |
| KN-18 | integ (redis) | consumer: handled message is acked; failing message stays pending |
| KN-19 | integ (redis) | message failing > 5 deliveries goes to `mirra:dead` with the error and is acked (short `claim_idle_ms`) |
| KN-20 | integ (redis) | unparseable message → dead letter at once |
| KN-21 | integ | `SqlAlchemyUnitOfWork`: `after_commit` runs only after commit; exit without commit rolls back |

Redis tests use `TEST_REDIS_URL` and a unique stream name per test.

## 8. Quality gates
- import-linter: layers become `["api | workers", "(services)", "(repositories)", "models"]` (independent siblings;
  syntax to verify against import-linter docs, fallback: two contracts). New forbidden contract:
  `ai_service.domain` must not import `ai_service.adapters`, `ai_service.api`, `fastapi`, `sqlalchemy` (planned in skeleton 7.2).
  Add `ai_service.workers`, `ai_service.services`, `ai_service.repositories`, `ai_service.domain` to the "never imports eval" contract.
- ruff (C901 ≤ 10), `ruff format --check`, pytest unit + integration, as in CI.

## 9. Decisions needed (your call)
- **D1 Embedding dimension.** The design leaves `d` to a benchmark that has no candidates listed. Proposal: `1024` now.
  It fits most multilingual candidates natively or via a `dimensions` parameter (bge-m3, multilingual-e5-large,
  Cohere multilingual v3, Voyage, OpenAI text-embedding-3, Gemini embedding). If the benchmark picks another size:
  one migration that changes the column and the index, then `reindex_all` (~200 products, cheap).
- **D2 Listing IDs for `reindex_all`.** B5 has no list endpoint. Proposal: add `GET /internal/v1/index-documents/{source_type}`
  → `{"ids": [...]}` to core's contract (new ADR 0004). Alternative: list via public `GET /products` (PUBLISHED only)
  and only re-sync existing rows for FAQs (cannot recover a lost FAQ CREATED event).
- **D3 Small gaps filled.** `source_type` is upper case everywhere (B4 CHECK wins over B7's lowercase prose);
  `SearchFilters` carries only `source_type` (category/price/stock are filtered by core); `nearest` always filters `visible`.
- **D4 Real embedding provider.** (Superseded: Gemini adapter added, ADR 0005.) Proposal: none in this plan. Tests use the fake; the real adapter and the worker CLI
  (`consume`, `reindex`) come with the benchmark, because runtime code cannot import `eval` and core does not exist yet.
- **D5 Cost recording.** B6 wants `CostRecorder.record(...)` after each embedding call, but `ai_cost_records` has FKs to
  tables that do not exist yet, and B4 (`cost_usd` NOT NULL) conflicts with B6 ("leave cost empty if no price").
  Proposal: leave cost out of this plan; add the call when CostRecorder is built (observability plan), with an ADR
  for `cost_usd NULL`.
- **D6 `EmbeddingProvider.embed` is async** (B6 draws it sync). Same reason as ADR 0002; recorded there.

## 10. Order of work
1. Migration + model + repository tests (KN-06..09) → red → code.
2. Domain + fake embedder unit tests (KN-01..03) → red → code.
3. UoW + service tests (KN-05, KN-10..17, KN-21) → red → code.
4. StreamConsumer + IndexSyncConsumer (KN-04, KN-18..20) → red → code.
5. ruff, lint-imports, full pytest; paste output. No commit until you ask.

## 11. Changes made while coding (2026-11-28)
- **Gemini adapter added** (owner's call, D1 kept at 1024): `adapters/gemini_embedding.py`
  `GeminiEmbeddingProvider(api_key, *, dimensions, model, base_url, timeout, transport)`, plus
  `EmbeddingError` in `adapters/embedding.py`, and settings `gemini_api_key` and `embedding_model`.
  Tests KN-22 (request shape, L2 normalisation, order), KN-23 (batches of 100), KN-24 (empty input),
  KN-25 (HTTP, network and malformed-response errors become EmbeddingError without the key),
  KN-26 (empty key rejected). See ADR 0005. The worker CLI is still out of scope.
- **No asyncpg vector codec.** pgvector 0.5.1's SQLAlchemy `VECTOR` binds and parses text. Registering
  `pgvector.asyncpg.register_vector` on top breaks every bind ("expected list or ndarray"), checked
  against the real DB. `core/db.py` is unchanged, and a regression test round-trips a vector.
- **KN-14 is a unit test.** It never reaches the database.
- **Dead letters keep the cause.** The consumer remembers the last handler error per pending message
  (in memory, at most 1000 entries), and the `error` field reads
  "delivered more than 5 times; last error: ...".
- **`reindex_all` re-syncs stale IDs** instead of deleting them blindly. Core answers 404, so they are
  removed, while a document created after the listing is kept.
- **Claim interval** = min(30 s, `claim_idle_ms`), so short idle times in tests still get reclaimed.
- **import-linter** uses `include_external_packages = true` (needed to forbid fastapi/sqlalchemy in
  `domain`). The layers contract `"api | workers"` was checked to catch planted violations.
- **`embed(texts, *, task: EmbeddingTask)`** (owner's call; ADR 0005 amendment): `DOCUMENT` for
  sync and `QUERY` for search. Gemini sends `taskType`. Tests KN-27 and KN-28.
- **Consumer Redis timeout**: `core.redis.create_consumer_redis(settings, *, block_ms)` sets a socket
  timeout of block + 5 s. `StreamConsumer.__init__` raises `ValueError` if the client's timeout is
  not longer than `block_ms`. Tests KN-29 (factory), KN-30 (guard) and KN-31 (real Redis: a short
  timeout breaks an idle BLOCK, while the factory client survives two idle BLOCKs).

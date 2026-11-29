# Plan: Assistant — chat agent, confirmation, outfit (rev 1, approved 2026-11-28)

Approved: D1 = Gemini with the existing key (see D1 for models; Ollama Cloud was asked for first but has no free
tier any more), D2–D9 as proposed. Only P1 is coded now.

Use cases: UC15 chat (+ UC15.1 guardrail), UC16 confirm a write action, UC31 outfit suggestions.
Design: B6 `4-1-assistant-uc15-uc16-uc31` (classes), B7 `07-ai-agent/*` (graph, tools, guardrail, prompts),
B4 `conversations`, `chat-messages`, `pending-actions`, `outfit-suggestions`, B5 `4-1` (endpoints),
`5-2` + `6-1` (SSE), `7-1` (errors), `7-2` (settings), B9 G1–G5, H1–H4.
Where B6 and B7 disagree, B7 wins (B7 `8-changes-from-b4-b6`).

The UC is too large for one change. It is split into five phases. Each phase is a separate coding session with its
own tests, and **only P1 is to be coded after this approval**. Later phases are fixed here so P1 does not paint
them into a corner.

| Phase | Content | B9 cases |
| --- | --- | --- |
| **P1 Chat core** | tables, ChatService, AgentRunner, graph (`agent`, `tools`), SSE, limits, guest sessions, read tools `search_products`, `get_product`, `faq_policy` | G1 |
| P2 Confirmation | `confirm` + `run_write` nodes, PendingAction, ActionService, supersede, `add_to_cart`, `update_order_status`, ToolRegistry/AccessPolicy for all roles, checkpoint cleanup | G2, G3, H1–H4 |
| P3 Guardrail | InputRules, InputClassifier, OutputVerifier, `<tool_data>` wrapping, `message.replace` | G4, G5 |
| P4 Other read tools | `recommend_size` (SizeAdvisor), `get_my_orders`, `list_orders`, `low_stock`, `sales_report` | — |
| P5 Outfit (UC31) | OutfitService, `suggest_outfit`, `outfit_suggestions`, `GET /outfits/{id}` | — |

Out of scope for all phases (reason): `start_tryon` (needs the try-on UC), TraceStore/Langfuse (observability plan;
`trace_id` column is kept and filled with a locally generated id), CostRecorder (knowledge D5), real HTTP
CoreApiClient (core-api does not exist).


## 1. Already built (reuse, do not rebuild)
- `CoreApiClient` (async, ADR 0002), `FakeCoreApiClient` (products by slug/ids + index-documents).
- `SearchIndexService.search(query, SearchFilters(source_type), k) -> list[SearchHit]` (knowledge plan).
- `UnitOfWork`/`SqlAlchemyUnitOfWork` (`after_commit`, `advisory_lock`), `AppError` + `ERROR_CATALOG`.
- `get_current_user` / `get_auth_context`, `Role` (core/security.py); `create_redis`.


## 2. Files (P1)

Create:
```
migrations/versions/0003_create_chat_tables.py      conversations, chat_messages, pending_actions (P2 uses the last)
src/ai_service/domain/chat.py         ChatActor, ChatLimits, ChatLimitPolicy, PageContext, ChatEvent, MessageRole
src/ai_service/domain/cards.py        ToolResult, ProductCardItem, ProductsCard, Card (pydantic, discriminated on type)
src/ai_service/models/conversation.py Conversation, ChatMessage, PendingAction (ORM)
src/ai_service/repositories/conversation.py   ConversationRepository, ChatMessageRepository
src/ai_service/adapters/llm.py        LLMProvider (ABC), GeminiLLMProvider            (see D1)
src/ai_service/agent/__init__.py
src/ai_service/agent/state.py         AgentState, AgentContext
src/ai_service/agent/graph.py         AgentGraphFactory (nodes agent, tools; confirm/run_write stubs → P2)
src/ai_service/agent/runner.py        AgentRunner (stream; resume → P2)
src/ai_service/agent/prompts.py       PromptBuilder
src/ai_service/agent/prompts/base.md, role_guest.md, role_customer.md, role_staff.md, role_admin.md, context.md.j2
src/ai_service/agent/tools/base.py    AgentTool, CoreBackedTool, ToolRuntime glue
src/ai_service/agent/tools/registry.py ToolRegistry, AccessPolicy (P1: the 3 read tools for every role)
src/ai_service/agent/tools/catalog.py SearchProductsTool, GetProductTool, FaqPolicyTool
src/ai_service/services/chat.py       ChatService
src/ai_service/api/chat.py            /ai/v1/chat/... routes + SSE encoder
src/ai_service/eval/fake_llm.py       FakeChatModel (scripted AIMessages with tool_calls, streams tokens)
tests (see 7)
```
Modify: `pyproject.toml` (deps `langgraph`, `langgraph-checkpoint-postgres`, `psycopg[binary]`, `langchain-core`,
`langchain-google-genai`, `jinja2`; import-linter, see 8)
  (LLM provider: `GeminiLLMProvider(api_key, models={purpose: model_id})`, D1), `core/config.py` (chat settings, see 3),
`core/errors.py` (codes, see 5), `main.py` (wire ChatService/AgentRunner/checkpointer in lifespan),
`migrations/env.py` (ignore LangGraph checkpoint tables in autogenerate), `eval/fake_core_api.py`
(`GET /products` with filters + `in_stock`, see 6).


## 3. Tables (B4, schema `ai`; every table has `id uuid PK`, `created_at timestamptz NOT NULL DEFAULT now()`)

`conversations`
| Column | Type | Constraint |
| --- | --- | --- |
| `user_id` | uuid NULL | logical ref to core users, no FK |
| `guest_session_id` | varchar(64) NULL | |
| `actor_role` | varchar(10) NOT NULL | CHECK IN (GUEST, CUSTOMER, STAFF, ADMIN) |
| — | | CHECK `user_id IS NOT NULL OR guest_session_id IS NOT NULL` |
Index `ix_conversations_user_id_created_at (user_id, created_at DESC)`. `id` = LangGraph `thread_id`.
Closed = no message for `chat.conversation_idle_days` (computed from `last_message_at`, no status column).

`chat_messages`
| Column | Type | Constraint |
| --- | --- | --- |
| `conversation_id` | uuid NOT NULL | FK conversations ON DELETE CASCADE |
| `role` | varchar(10) NOT NULL | CHECK IN (USER, ASSISTANT) |
| `content` | text NOT NULL | |
| `trace_id` | varchar(64) NULL | |
| `guardrail_flag` | varchar(30) NULL | CHECK IN (INPUT_TOO_LONG, INPUT_INJECTION, INPUT_ABUSE, OUTPUT_UNVERIFIED_PRICE, OUTPUT_UNVERIFIED_STOCK, OUTPUT_PROMPT_LEAK) |
| `cards` | jsonb NULL | list[Card] |
Index (addition, not in B4): `ix_chat_messages_conversation_id_created_at` — every list/count query filters on it.

`pending_actions` (created in P1, used in P2)
| Column | Type | Constraint |
| --- | --- | --- |
| `conversation_id` | uuid NOT NULL | FK CASCADE |
| `tool_name` | varchar(50) NOT NULL | |
| `args` | jsonb NOT NULL | |
| `status` | varchar(10) NOT NULL | CHECK IN (PENDING, CONFIRMED, REJECTED, EXPIRED) |
| `expires_at` | timestamptz NOT NULL | |
| `decided_at` | timestamptz NULL | |
`id` = `uuid5(conversation_id, tool_call_id)` (= interrupt `action_id`, see D5). Partial unique index (addition):
one PENDING row per conversation.

LangGraph checkpoint tables: created by `AsyncPostgresSaver.setup()` in schema `ai` (D2), not by Alembic.

Settings (B5 7-2 keys, env for now; core's `settings` table later):
`chat_guest_session_limit=20`, `chat_customer_daily_limit=50`, `chat_staff_daily_limit=200` (also Admin, D4),
`chat_action_ttl_minutes=10`, `chat_conversation_idle_days=7`, `chat_model`, `guardrail_model`, `checkpoint_database_url`.


## 4. Classes and signatures (B6 4-1 names, async per ADR 0002)

```python
# domain/chat.py  (pure)
@dataclass(frozen=True) class ChatActor: role: Role; user_id: UUID | None; guest_session_id: str | None; access_token: str | None
@dataclass(frozen=True) class ChatLimits: guest_session: int; customer_daily: int; staff_daily: int
class ChatLimitPolicy: def check(self, actor: ChatActor, used: int, limits: ChatLimits) -> None   # AppError CHAT_LIMIT_REACHED
@dataclass(frozen=True) class PageContext: product_slug: str; product_name: str
@dataclass(frozen=True) class ChatEvent: type: str; data: dict[str, Any]       # SSE event name + JSON body (B5 5-2)

# domain/cards.py  (pydantic, B7 4-3)
class ProductCardItem(BaseModel); class ProductsCard(BaseModel): type: Literal["products"]; items; action: Literal["view","open_tryon"]
Card = Annotated[ProductsCard | OutfitCard, Field(discriminator="type")]      # OutfitCard added in P5
class ToolResult(BaseModel): content: str; card: Card | None = None

# services/chat.py
class ChatService:
    async def create_guest_session(self, ip: str) -> str
    async def create_conversation(self, actor: ChatActor, context: ChatContext) -> ConversationOut
    async def list_messages(self, conversation_id: UUID, actor: ChatActor) -> list[MessageOut]
    def send(self, conversation_id: UUID, actor: ChatActor, content: str) -> AsyncIterator[ChatEvent]

# agent/runner.py
class AgentRunner:
    def stream(self, thread_id: UUID, actor: ChatActor, input: AgentInput) -> AsyncIterator[ChatEvent]
    def resume(self, thread_id: UUID, actor: ChatActor, decision: Decision) -> AsyncIterator[ChatEvent]   # P2
# agent/graph.py
class AgentGraphFactory: def build(self, role: Role) -> CompiledStateGraph
# agent/prompts.py
class PromptBuilder:
    def system_prompt(self, role: Role, page: PageContext | None, now: datetime, tools_exhausted: bool) -> str
    def version(self, role: Role) -> str          # sha256(base + role file)[:8]
# agent/tools/*
class AgentTool(ABC): name: str; requires_confirmation: bool; args_schema: type[BaseModel]
    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult
class CoreBackedTool(AgentTool): _core: CoreApiClient
class ToolRegistry: def tools_for(self, role: Role) -> list[AgentTool]
class AccessPolicy: def allowed(self, role: Role, tool: str) -> bool        # domain rule, table from B7 4-2
# adapters/llm.py
class LLMProvider(ABC): def chat_model(self, purpose: str) -> BaseChatModel     # purposes: "chat", "guardrail", "outfit"
# repositories/conversation.py
class ConversationRepository: add, get, last_message_at(id) -> datetime | None, find_idle_before(before) -> list[UUID]
class ChatMessageRepository: add, list_for(conversation_id), count_user_messages(actor, since) -> int
```
DTOs (not in design, fixed here): `ChatContext{product_slug: str | None}`, `ConversationOut{id, created_at, page_context}`,
`MessageOut{id, role, content, cards, created_at}`, `AgentInput{text: str}`, `Decision = Literal["approved","rejected","superseded"]`.

Agent state (B7 2-3): `AgentState(TypedDict): messages: Annotated[list[AnyMessage], add_messages]; page_context: PageContext | None`.
`AgentContext` (frozen dataclass, LangGraph `context_schema`, never checkpointed): `conversation_id, role, user_id,
guest_session_id, access_token, trace_id`.

Layering: `search_products`/`faq_policy` need `SearchIndexService` (services layer) and P5's tool needs
`OutfitService`, while `ChatService` (services) needs the agent. See D6.


## 5. Endpoints and errors (B5 4-1, prefix `/ai/v1`)

| Method | Path | Who | Response |
| --- | --- | --- | --- |
| POST | `/chat/guest-sessions` | public, IP-limited (D3) | `201 {"guest_session_id"}`; Redis key `chat:guest:{id}` TTL 24 h |
| POST | `/chat/conversations` | Bearer or `X-Guest-Session` | `201 ConversationOut`; body `{context?: {product_slug}}` |
| GET | `/chat/conversations` | same | list of own conversations, newest first |
| GET | `/chat/conversations/{id}/messages` | owner | `list[MessageOut]` (readable when closed) |
| POST | `/chat/conversations/{id}/messages` | owner | SSE `text/event-stream`; body `{content}` |
| POST | `/chat/actions/{id}/confirm`, `/reject` | owner | SSE (P2) |
| GET | `/outfits/{id}` | owner | `OutfitSuggestionOut` (P5) |

SSE (B5 5-2, 6-1; read with fetch, no reconnect): `message.start {message_id}`, `token {text}`,
`tool.start {tool, label}`, `tool.end {tool, label, ok}`, `card.products`, `card.outfit`, `message.replace {text}`,
`action.pending {action_id, tool, summary, expires_at}`, `action.result {action_id, status, summary}`,
`message.end {message_id}`, `error {code, message}`. The stream closes on `message.end`, `action.pending` or `error`.

New codes in `ERROR_CATALOG`: before the stream: `CHAT_LIMIT_REACHED` 429 (body `reset_at`), `GUEST_SESSION_INVALID` 401,
`CONVERSATION_CLOSED` 409, `ACTION_EXPIRED` 409, `ACTION_ALREADY_DECIDED` 409; inside the stream (`error` event only):
`LLM_UNAVAILABLE`, `GUARDRAIL_BLOCKED`, `AGENT_STEP_LIMIT`, `INPUT_TOO_LONG` (B7 6-3 R1).
Not the owner of a conversation → `NOT_FOUND` (do not reveal existence).


## 6. Flows (P1)

`send` (B7 3-4 order; replaces B6 5.3):
1. Load conversation; not the actor's → NOT_FOUND; `last_message_at` older than idle days → CONVERSATION_CLOSED.
2. `count_user_messages(actor, since)` (Guest: whole session; others: since 00:00 Asia/Ho_Chi_Minh) →
   `ChatLimitPolicy.check` → save the USER message (commit) — these errors happen **before** the SSE response starts.
3. (P2: supersede the open action.) (P3: `check_input`.)
4. `AgentRunner.stream` → `graph.astream({"messages":[HumanMessage]}, config={thread_id, recursion_limit: 20},
   context=AgentContext(...), stream_mode=["messages","updates"])` mapped to ChatEvents:
   tokens of node `agent` → `token`; AIMessage with tool_call → `tool.start`; ToolMessage → `tool.end` (+ `card.*` from
   its artifact). `GraphRecursionError` → `error AGENT_STEP_LIMIT`; LLM failure after 1 retry → `error LLM_UNAVAILABLE`.
5. (P3: `check_output`.) Save the ASSISTANT message (text, cards, trace_id) → `message.end`.

Graph (B7 3-2): START → `agent` → route: no tool_call → END; `requires_confirmation` → `confirm` (P2) else `tools` → `agent`.
- `agent` node: system prompt from PromptBuilder, history `trim_messages(max_tokens=8000, strategy="last",
  start_on="human", token_counter=count_tokens_approximately)`, model `bind_tools(tools, parallel_tool_calls=False)`.
  ToolMessages since the last HumanMessage ≥ 5 → call the model **without tools** and `tools_exhausted=True` (B7 2-7).
- `tools` node (custom, not prebuilt ToolNode): run only the first tool_call; extra tool_calls get the ToolMessage
  "mỗi lần chỉ gọi một công cụ"; args validated by `args_schema` (invalid → ToolMessage "Lỗi VALIDATION_ERROR: …");
  core 4xx → "Lỗi <code>: <detail>"; core 5xx → read tools retry once; result `content` capped, card stored as artifact.

`search_products` (B7 4-5): args `query` (0–200), `category`, `color`, `size`, `price_min`, `price_max`, `limit` 1–8 (5).
With query: `SearchIndexService.search(query, PRODUCT, k=30)` → `GET /products?ids=<ordered>&in_stock=true&<filters>`
→ keep semantic order → first `limit`. Without query: `GET /products?<filters>&in_stock=true`. Returns ProductsCard.
`get_product(slug)` → `GET /products/{slug}`. `faq_policy(question)` → `search(question, FAQ, k=3)`, no core call.
Tool conventions (B7 4-3): slugs not UUIDs, ≤ 8 items, descriptions cut to 200 chars, rating avg/count only.

Fake core additions: `GET /products?ids=…&in_stock=true&category=…&color=…&size=…&price_min=…&price_max=…` and
`GET /products?…` without ids (filters applied in memory, B5 page shape).


## 7. Tests (P1; B9 IDs where they exist, AS-xx for this plan)

| ID | Level | Case |
| --- | --- | --- |
| AS-01 | unit | `ChatLimitPolicy`: Guest 20/session, Customer 50/day, Staff & Admin 200/day; at limit → CHAT_LIMIT_REACHED with `reset_at` |
| AS-02 | unit | `PromptBuilder`: order base → role → context → tools-exhausted line; VN time; `version` stable, changes with the role file |
| AS-03 | unit | `AccessPolicy`/`ToolRegistry` (P1 set): every role gets the 3 read tools |
| AS-04 | unit | `search_products` args validation (limit 0/9, query 201 chars); semantic order kept after core filter; no query → plain list |
| AS-05 | unit | `tools` node: only the first of 2 tool_calls runs, the second gets the fixed ToolMessage; core 4xx → "Lỗi …"; 5xx retried once |
| AS-06 | unit | agent node: after 5 ToolMessages the model is called without tools |
| AS-07 | unit | SSE encoder: `event:`/`data:` framing, UTF-8 Vietnamese text, JSON bodies |
| AS-08 | integ | migration 0003: tables, CHECKs, FKs cascade, indexes; upgrade→downgrade→upgrade |
| AS-09 | integ | guest session: create → valid header accepted; unknown/expired → GUEST_SESSION_INVALID 401 |
| AS-10 | integ | conversation ownership: other user / other guest → NOT_FOUND; list shows only own |
| AS-11 | integ | 21st Guest message → 429 CHAT_LIMIT_REACHED before any stream; blocked message not saved |
| AS-12 | integ | idle > 7 days → 409 CONVERSATION_CLOSED; messages still readable |
| **G1** | integ | Customer "Tìm đầm dự tiệc ~1 triệu" (FakeChatModel scripts a `search_products` call) → SSE `tool.start`, `tool.end`, `card.products`, tokens, `message.end`; USER + ASSISTANT rows saved with cards |
| AS-13 | integ | checkpoint persists: second message in the same conversation sees the first turn's history; access token never in checkpoint rows |
| AS-14 | integ | FakeChatModel raises → `error LLM_UNAVAILABLE`; recursion → `error AGENT_STEP_LIMIT`; stream closes |

Never a real LLM in tests (ai_service/CLAUDE.md): `FakeChatModel` in `eval/`.


## 8. Quality gates
- import-linter: layers `["api | workers", "services", "agent", "repositories", "models"]` (D6); `agent` never
  imports `api`/`services`; `domain` contract unchanged (pydantic allowed); `agent` added to "never imports eval".
- ruff (C901 ≤ 10), format, pytest unit + integration.


## 9. Decisions needed (your call)
- **D1 Chat LLM — SUPERSEDED by ADR 0006 (2026-11-28): OpenAI `gpt-6-luna` for chat (after the evaluation), `gpt-5-nano` for the guardrail, `LLM_PROVIDER` switch; Gemini kept as alternative.** Original decision:
- **D1 Chat LLM — DECIDED: Gemini free tier, `GEMINI_API_KEY`, via `langchain-google-genai`.**
  Checked on Google's model/pricing pages (2026-11-28): `chat_model = "gemini-3.8-flash"` (best free model: stable,
  function calling, 1M context) and `guardrail_model = "gemini-3.5-flash-lite"` (stable, free, lighter; runs on every
  message so it must not eat the chat quota). Both are settings, so a quota problem is a config change.
  Risks: free quotas are per project and small (third-party reports: about 20 requests/day for Flash, 500 for
  Flash-Lite; one chat turn = 2–3 model calls); free-tier content "is used to improve Google products" (state it in
  the thesis privacy section, or use a paid key for real users). `parallel_tool_calls=False` is passed only if the
  integration accepts it; the `tools` node enforces one tool per call anyway (B7 3-2).
  Rejected: Ollama Cloud (no free tier: pay-per-token, free accounts get HTTP 402), local Ollama (owner's choice).
- **D2 Checkpointer.** `AsyncPostgresSaver` needs a **psycopg 3** connection (the app uses asyncpg). Proposal: a second
  pool `psycopg` with `options=-c search_path=ai` and role `mirra_ai`; `setup()` called in the lifespan (idempotent);
  Alembic `include_object` ignores `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`.
- **D3 Guest counting and IP limit.** B5 2-3 says a Redis counter, B4/B6 count DB rows. Proposal: Redis only proves
  the session exists (24 h TTL); the count is DB rows (`count_user_messages`), one source of truth. Per-IP limit on
  `POST /chat/guest-sessions`: 10 per hour (value not in design).
- **D4 Admin limit.** Agreed values: Staff and Admin 200/day, but only `chat.staff_daily_limit` exists. Proposal: Admin uses it.
- **D5 PendingAction id.** Proposal: row `id` = `uuid5(conversation_id, tool_call_id)` = interrupt `action_id`;
  repository gets `mark(id, status, decided_at)` (B6 sequence says "mark CONFIRMED" but the class has no method). P2.
- **D6 Layering.** Tools need `SearchIndexService`/`OutfitService` (services) while `ChatService` needs the agent.
  Proposal: tools depend on small Protocols in `domain` (`ProductSearch`, `OutfitSuggester`); the composition root
  (`main.py`) injects the services. Keeps `services → agent` one-way. Alternative: put `agent` inside `services`.
- **D7 `reset_at`.** Customer/Staff/Admin: next 00:00 Asia/Ho_Chi_Minh; Guest: session expiry.
- **D8 Guest outfit.** UC31 flow 1a vs B7 4-2 (Customer only). Proposal: Customer only (B7 wins). Affects P5 only.
- **D9 Page context.** `create_conversation` with `product_slug` → `GET /products/{slug}`; unknown → `page_context=None`
  (no error), written once with `graph.aupdate_state`.


## 10. Order of work (P1)
1. Migration 0003 + models + repositories (AS-08, AS-10) → red → code.
2. Domain: ChatLimitPolicy, cards, PromptBuilder (AS-01..03) → red → code.
3. Tools + tools node + agent node with FakeChatModel (AS-04..06) → red → code.
4. AgentRunner + checkpointer + ChatService + SSE routes (AS-07, AS-09, AS-11..14, G1) → red → code.
5. ruff, lint-imports, full pytest; paste output. No commit until you ask.


## 11. P1 changes made while coding (2026-11-28, rev 2 after review)
Back in line with the design (owner asked "why not follow the design?"):
- **`Role` (domain/roles.py: GUEST, CUSTOMER, STAFF, ADMIN)** is the one role type, as B6 names it.
  core.security imports it (core may import domain) and rejects a JWT whose role is GUEST.
- **`ChatService.send` is an async generator** (B6: `AsyncIterator~ChatEvent~`). The route awaits the
  first event before opening the SSE response, so 404/409/429 stay problem+json.
- **`HttpCoreApiClient`** (adapters/core_http.py): `/api/v1` + the user's Bearer token for `request`,
  `X-Service-Key` for `internal`; core 4xx keep their code (or map by status, core code in
  `detail`); 5xx/network -> INTERNAL_ERROR (retryable). `create_app` builds it from
  `CORE_API_BASE_URL`; chat needs it and `GEMINI_API_KEY`, else FEATURE_DISABLED.
- **Windows dev**: `uv run python -m ai_service.eval.dev_app` runs uvicorn on a SelectorEventLoop
  (psycopg cannot use the ProactorEventLoop). Production runs on Linux/Docker.

Still true from rev 1:
- **`ChatLimitPolicy.check` raises the domain `ChatLimitReached`**; ChatService maps it to
  `AppError("CHAT_LIMIT_REACHED", extensions={"reset_at": ...})`. AppError/problem_response gained
  `extensions` (RFC 9457 extension members).
- **Prompts in `agent/prompts/`, builder in `agent/prompt_builder.py`**; `tools_exhausted.md` added.
- **Gemini `bind_tools` has no `parallel_tool_calls`**; the `tools` node enforces one tool.
- **DTOs are built inside the unit of work** (leaving it rolls back, which expires ORM objects).
- **AS-14** covered at unit and integration level. Extra tests: wiring, HTTP core client (CH-01..07),
  dev runner, fake core filters, error extensions, GeminiLLMProvider construction.
- Env template: `ai_service/.env.example` (copy to the git-ignored `ai_service/.env`).
- **Chat LLM = OpenAI** (ADR 0006): `OpenAILLMProvider`, `LLMProvider.bind_tools` (OpenAI sends
  `parallel_tool_calls=False`), per-provider model settings, `create_llm_provider` in main.
- **Prompts = B7 section 5 verbatim** (2026-11-28): `base.md` (5-3), role parts and `context.md.j2`
  (5-4, variables `now` datetime + `page_context`), 2-7 tool-limit line in English; tool descriptions
  follow 5-5 (what / when / when not, Vietnamese examples). Tests pin the text. Re-run results in
  `docs/eval/2026-11-28-chat-llm-comparison.md`.

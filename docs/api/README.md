# Generated API documents (ADR 0031)

| File | Service | Prefixes |
| --- | --- | --- |
| `core-api.openapi.json` | core_api | `/api/v1` (web), `/internal/v1` (ai_service), `/health` |
| `ai-service.openapi.json` | ai_service | `/ai/v1` (web), `/internal/v1` (core and worker), `/health` |

Both are OpenAPI 3.1, generated from the routers and Pydantic models; dev-only routes (`/dev/`) are left out.
B5 in `docs/design/` remains the design of names, error codes, events and rules.

Regenerate after a route change:

```sh
cd core_api   && uv run python ../scripts/export_openapi.py core
cd ai_service && uv run python ../scripts/export_openapi.py ai
```

To read them, open either file in https://editor.swagger.io (File → Import file), or run a service with
`ENV=dev` and visit `/api/v1/docs` (core) or `/ai/v1/docs` (ai).

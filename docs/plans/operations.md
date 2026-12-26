# Plan: operations and non-functional work (roadmap M13, rev 1, 2026-11-29)

Design: B5 `1-5`, `6-4`; B3 `5-2`; B9; guardrail plan T2.

## 1. OpenTelemetry
`core/telemetry.py`: spans go to Jaeger over OTLP gRPC (port 4317) when `OTEL_EXPORTER_OTLP_ENDPOINT` is set;
`OTEL_SERVICE_NAME` defaults to `ai-service` / `ai-worker`. FastAPI's own telemetry makes the request spans;
httpx, Redis and SQLAlchemy are instrumented. `traceparent` goes into stream events and the consumer continues
it. Traces start only at a request or a stream message, so worker polling creates none. No global tracer
provider: Langfuse gets its own, so chat text never reaches Jaeger. Query values, emails and phone numbers are
redacted from every span before export (`core/span_privacy.py`, both services). Tests OT-01..OT-04.

## 2. Rate limit (B5 1-5)
Per client IP on `/ai/v1`, fixed one-minute window in Redis, `RATE_LIMIT_PER_MINUTE` (default 120, 0 = off),
429 `RATE_LIMITED` with `Retry-After`. Open when Redis fails. Behind Caddy the IP comes from the proxy headers
(`FORWARDED_ALLOW_IPS`). Tests RL-01..RL-03.

## 3. Containers (B3 5-2)
`ai_service/Dockerfile` (one image, `mirra/ai`); compose profile `app` adds `ai-migrate`, `ai-service`,
`ai-worker`. `docker compose up -d` still starts only the infrastructure, now with Jaeger. Networks `edge` and
`backend` belong to the production file, written with Caddy and core.

## 4. Quality
Coverage at least 70 % for `domain` and `services`; schemathesis against the app's OpenAPI document (the B5
OpenAPI file is not in the repository); k6 chat scenario (about 10 virtual users); `README.md`.

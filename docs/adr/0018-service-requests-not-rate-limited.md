# ADR 0018: requests of the AI service are not counted against the public rate limit

- Status: accepted (owner, 2026-12-01)
- Affects: B5 `1-5`

## Context

B5 `1-5` limits each client address to 300 requests a minute on `/api/v1`. The agent's tools call the public API
from one address, `ai_service`, on behalf of every visitor who chats (B5 `2-4`), and one outfit proposal costs
several calls. A handful of visitors would share one visitor's allowance.

## Decision

A request that carries the correct `X-Service-Key` is not counted. The key grants nothing else on public routes:
who the request acts for is still decided by the user's access token alone, and a wrong key changes nothing.

## Alternatives rejected

- A higher limit for the service's address: addresses of containers are not stable and say nothing about who calls.
- Counting per user token: guests have none, and it would count the same work twice.

## Consequences

The key now also protects capacity, so it stays secret to the two services (B3 `5-4`). The chat limits of
`ai_service` (B5 `1-5`) remain the bound on what one visitor can cause.

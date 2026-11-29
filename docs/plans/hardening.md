# Plan: close the weak points found after M13 (rev 1, 2026-11-29)

Owner's decisions (2026-11-29): leave the chat latency as it is; keep `cost_usd numeric(10,4)` (B4); add a
sensitive-photo check with OpenAI moderation (ADR 0014). The other items need no change to the design.

| # | Item | Change | Check |
| --- | --- | --- | --- |
| 1 | Layer 3 accepts any number found in tool results (B7 6-5 allows prices, fees, totals) | Text typed by merchants or customers (description, material, receiver name) is quoted `«…»` in tool results; the verifier takes no number from it | HG-01 |
| 2 | Text the model writes before a tool call is not checked | Check every message of the run; replace the bubble and the state | HG-02 |
| 3 | No embedding price, so embeddings never count | Default price for `gemini-embedding-001` (USD 0.15 per million tokens) | HG-03 |
| 4 | Seed FAQ states a flat 30.000đ shipping fee, against B5 7-2 | The fixture builder rewrites those sentences (roadmap D8: B5 wins); the zip is untouched | HG-04 |
| 5 | Sensitive photos are accepted | `ContentModerator` adapter, called before a photo is saved | SM-01..SM-04, one live call |
| 6 | Compose has no `edge`/`backend` networks and no reverse proxy | Networks as in B3 5-2; Caddy for `/ai` in the `app` profile | SSE arrives unbuffered through Caddy |
| 7 | The 10-user load scenario never ran | Run it once on the developer machine | k6 thresholds |

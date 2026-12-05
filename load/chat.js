// B9 load: the assistant's chat over SSE, about 10 VUs. The scenario lives with the service it
// exercises (ai_service/load/chat.js, documented in ai_service/README.md); this file runs it
// from here so that every B9 scenario starts under load/. Every turn calls the real chat model,
// so a run costs money: try it with 1 VU and 1 iteration first.
//
//   k6 run -e BASE_URL=https://staging.example -e VUS=1 -e ITERATIONS=1 load/chat.js
//   k6 run -e BASE_URL=https://staging.example load/chat.js     # 10 VUs for 2 minutes
//
// k6 reads the whole answer, so it measures the turn and the first byte, not the first token:
// the first-token time (NFR03, p95 < 3 s) comes from scripts/ttft_probe.py.
export { default, options } from '../ai_service/load/chat.js';

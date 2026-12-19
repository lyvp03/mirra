# web

The Mirra web shop (Next.js, React, TypeScript, Node 24). Design: `docs/design/` (B3 2-4 and
08-ui-design); plans in `docs/plans/`.

```bash
# from web/
pnpm install
pnpm dev            # http://localhost:3000

pnpm lint
pnpm typecheck
pnpm test           # unit and component tests (Vitest)
pnpm build && pnpm e2e   # browser tests (Playwright); once: pnpm exec playwright install chromium
```

The browser tests need no API: `e2e/stub-core.mjs` stands in for core-api during server
rendering (port `E2E_PORT` + 100, or `E2E_STUB_PORT`), and the browser's own calls are mocked.

The APIs run separately: `core_api` on port 8000, `ai_service` on 8001 (see their README files).

- Texts live in `messages/vi.json` and `messages/en.json`; both need every key.
- Design tokens are in `src/app/globals.css`. Components come from shadcn/ui where it helps
  (`components.json`).
- TypeScript 6 and ESLint 9 on purpose: the lint plugins do not support newer versions yet.

## Styles look old after a merge

Turbopack can keep the stylesheet of the sources before the merge (new Tailwind utilities do nothing, for
example buttons lose their height). Stop the server, delete `.next/cache` (build) or `.next/dev/cache` (dev)
and start again.

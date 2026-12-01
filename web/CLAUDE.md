# web

- Next.js App Router; read `node_modules/next/dist/docs/` before using an unfamiliar API.
- Routes follow B3 2-4: `app/(auth)`, `app/(shop)`, `app/(admin)/admin`.
- No text in components: every string is a message in both `messages/*.json`.
- Calls go through `lib/api` (`coreApi`, `aiApi`); errors are shown by their `code`.
- Use the tokens of `globals.css`; corners are square except badges and the AI chat (B8).
- The browser is never trusted: the APIs check every permission again.

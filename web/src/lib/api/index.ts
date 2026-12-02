import { createSession } from "@/lib/auth/session";

import { createApiClient, type ApiClient } from "./client";

export type { ApiClient } from "./client";
export { ApiError, errorMessage } from "./errors";

// In production web and both APIs share one domain (B5 1-1). In development they are separate
// ports. Server rendering needs absolute addresses inside the Docker network.
const isDev = process.env.NODE_ENV === "development";
const isServer = typeof window === "undefined";

function baseUrl(browser: string | undefined, server: string | undefined, port: number,
  prefix: string): string {
  const local = `http://localhost:${port}${prefix}`;
  if (isServer) return server ?? local;
  return browser ?? (isDev ? local : prefix);
}

const core = createApiClient(
  baseUrl(process.env.NEXT_PUBLIC_CORE_API_URL, process.env.CORE_API_INTERNAL_URL, 8000,
    "/api/v1"),
);

const ai = createApiClient(
  baseUrl(process.env.NEXT_PUBLIC_AI_API_URL, process.env.AI_API_INTERNAL_URL, 8001, "/ai/v1"),
);

/** The session of this browser tab. */
export const session = createSession(core);

// Both clients carry the access token and refresh it the same way (B3 2-4). Server rendering
// reads public data only (B5 2-1) and never has a session.
function withSession(client: ApiClient): ApiClient {
  return isServer ? client : session.authorize(client);
}

export const coreApi = withSession(core);
export const aiApi = withSession(ai);
/** ai-service for a guest: never with an access token, even right after a sign-in (S24). */
export const guestAiApi: ApiClient = ai;
